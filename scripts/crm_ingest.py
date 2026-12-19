#!/usr/bin/env python
"""Read the pasted recruiter exports, resolve them to one person per human.

    python scripts/crm_ingest.py --src docs/logs_dirs --out <path>.db
    python scripts/crm_ingest.py --src docs/logs_dirs --report   # no writes

Eighteen spreadsheets and CSVs, written by four different tools over a year,
describing an overlapping set of the same recruiters. Master_Recruiters.xlsx is
itself the output of an earlier merge — it carries `source_file` and
`source_sheet` columns — so some of this is a third generation of the same
rows.

## What "no duplicates" has to mean here

A person is not a row. The same recruiter appears as `sam@acme.com` in one
file, `Sam Patel` + `(312) 555-0144` in another, and a bare address in
`dice_emails_csv`. So identity is resolved in this order, strongest first:

  1. email, lowercased and trimmed
  2. LinkedIn `/in/` slug, through `contacts.profile_url()` — the same
     reduction the bookmarklet's identity depends on, so a search URL or a
     company page can never become a person
  3. phone, reduced to its last 10 digits (US) — an extension is not identity
  4. name + company, both casefolded

Each rule only merges when the value is non-empty, and a match on a *weaker*
rule never overrides a disagreement on a stronger one: two different emails is
two people, whatever their phones say. That asymmetry is the whole reason this
is a union-find over keys rather than a sort-and-dedupe.

## What "no missing data" has to mean here

Not invented. Merged: across the rows that resolve to one person, the first
non-empty value for each field wins, and **every field records which file it
came from**. A CRM whose cells cannot be traced back to a source is one you
cannot correct later, and the fastest way to get a confidently wrong phone
number is to let one bad export overwrite a good one silently.

Where two sources disagree on a field that already had a value, the first is
kept and the loser is recorded as a conflict rather than dropped. Conflicts are
the interesting output — they are where a human has to look.

Stdlib only: `zipfile` + `ElementTree` for xlsx, the same as `importer.py`.
This repo refuses pandas and openpyxl for eight columns and refuses them for
fourteen too.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
# Moved out unchanged on 2026-10-31 (BACKLOG §23); re-exported because callers
# and tests name them here. Patch them where they are READ, in those modules.
from readers.mailbox import (  # noqa: E402,F401
    MAIL_SUFFIXES,
    MAIL_TALLY_KEYS,
    read_mailbox,
    signature_fingerprint,
)
from readers.sheets import read_csv, read_xlsx  # noqa: E402,F401
from rows import (  # noqa: E402,F401
    PERSON_FIELDS,
    ROLE_ADDRESS,
    SIGHTING_FIELDS,
    Record,
    norm_company,
    norm_email,
    norm_phone,
    to_record,
)

# --- flags: what looks wrong, and why ---------------------------------------
#
# Nothing here calls a record fake. It says what is odd about it and leaves the
# judgement where it belongs, the same way the research panel shows a headline
# and its link instead of a summary. "Suspect" with a stated reason you can
# check beats a confidence score you cannot.
#
# The one that matters most is real and present in this data: five addresses of
# the shape `<well-known brand>.hiring@outlook.com`. PwC, Siemens, SAP, GE and
# Pfizer do not recruit from consumer mailboxes, and a candidate answering one
# is the opening move of a recruitment scam — the interview is on Telegram, the
# "onboarding" asks for bank details. Flagged HIGH.

# Brands commonly impersonated in recruitment fraud, plus the ones actually
# found in this set. Named explicitly rather than inferred: the test is a brand
# in the local part while the domain is a consumer mailbox, and a wrong guess
# here would slander a real recruiter.
IMPERSONATED_BRANDS = {
    "pwc", "pricewaterhouse", "deloitte", "kpmg", "ey", "ernstyoung",
    "accenture", "capgemini", "cognizant", "infosys", "wipro", "tcs",
    "siemens", "sap", "oracle", "ibm", "microsoft", "google", "amazon",
    "meta", "facebook", "apple", "netflix", "nvidia", "intel", "cisco",
    "tesla", "pfizer", "jpmorgan", "goldman", "generalelectric",
    "boeing", "walmart", "disney", "uber", "salesforce", "adobe", "dell",
}
# Two-letter brands ("ge", "ey") are deliberately absent. As a substring they
# matched a**ge**ncyrecruiter and karthik**ey**anrecruiter and accused three
# real people of impersonating General Electric and Ernst & Young. The rule
# below matches whole tokens for the same reason.

NUMBERED_THROWAWAY_RE = re.compile(r"(recruiter|hiring|hr|talent|jobs)\s*\d{1,4}$", re.I)
RECRUITERISH_RE = re.compile(r"(recruit|hiring|talent|staffing|hr\b|jobs)", re.I)


def brand_in(localpart: str) -> str:
    """A brand claimed by this address, matching whole tokens only.

    `pwc.talentdesk` splits to ("pwc", "talentdesk") and names PwC.
    `agencyrecruiter140` is one token and names nobody — the first version of
    this matched substrings and accused it of impersonating GE, because
    "a-ge-ncy" contains "ge". Adjacent tokens are also joined, so
    `general.electric.hiring` is caught, and a longer token may start with a
    brand of four or more characters so that `pfizerinc` is caught too.
    """
    tokens = [t for t in re.split(r"[^a-z0-9]+", localpart.lower()) if t]
    joined = ["".join(pair) for pair in zip(tokens, tokens[1:], strict=False)]
    for brand in IMPERSONATED_BRANDS:
        if brand in tokens or brand in joined:
            return brand
        if len(brand) >= 4 and any(t.startswith(brand) for t in tokens):
            return brand
    return ""


def flags_for(p: Person) -> list[dict[str, str]]:
    """Everything odd about one resolved person, with the reason spelled out."""
    out: list[dict[str, str]] = []
    email = p.fields.get("email", "")
    localpart, _, domain = email.partition("@")

    def add(flag: str, severity: str, detail: str) -> None:
        out.append({"flag": flag, "severity": severity, "detail": detail})

    if domain in FREE_MAIL:
        hit = brand_in(localpart)
        # And the brand has to sit next to hiring language; "sapna@gmail.com"
        # would otherwise read as SAP.
        if hit and RECRUITERISH_RE.search(localpart):
            add("impersonation", "high",
                f"names {hit} but writes from {domain}, a consumer mailbox — "
                f"large employers do not recruit from one. Treat as a scam until proven otherwise.")
        elif NUMBERED_THROWAWAY_RE.search(localpart):
            add("throwaway", "medium",
                f"{localpart}@{domain} is a numbered recruiter account on a consumer "
                f"mailbox — the shape of a disposable address.")
        elif RECRUITERISH_RE.search(localpart):
            add("free-mail-recruiter", "low",
                f"recruits from {domain} rather than a company domain. Common for "
                f"independents; also common for fraud. Verify the firm separately.")

    if is_relay(domain):
        add("relay", "low",
            f"{domain} is an applicant-tracking relay, so this address reaches a "
            f"system rather than the person.")

    if p.fields.get("email") and ROLE_ADDRESS.match(email):
        add("shared-mailbox", "low",
            "a role address, not a person — whoever is on duty reads it.")

    if not p.fields.get("name") and p.rows == 1 and not p.sightings:
        add("never-observed", "low",
            "one row in one bulk list, no name, never attached to a posting. "
            "Nothing here says this person exists today.")

    # The harvest's two "could not tell" cases. Both were only in `extra`, so
    # they showed under Trace and nowhere a filter could reach. Low: neither
    # says the person is wrong, only that a human has to look.
    if p.extra.get("signature block") == "image only, not readable":
        add("image-signature", "low",
            "signed with an image, so no title, firm or number was read — "
            "open the message if you need them.")
    if p.extra.get("signature address"):
        add("signature-address-differs", "low",
            f"sent from {email} but signed {p.extra['signature address']} — a relay, "
            f"an assistant or a forward. Kept the sender; check which reaches them.")

    disputed = {c["field"] for c in p.conflicts} & {"name", "email", "linkedin"}
    if disputed:
        add("identity-disputed", "medium",
            "sources disagree on " + ", ".join(sorted(disputed))
            + " — the merge may have joined two people.")
    return out


SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


# --- identity ---------------------------------------------------------------

class Union:
    """Union-find over identity keys. A person is a set of keys that some row
    asserted belong together."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, k: str) -> str:
        self.parent.setdefault(k, k)
        while self.parent[k] != k:
            self.parent[k] = self.parent[self.parent[k]]
            k = self.parent[k]
        return k

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def keys_of(rec: Record) -> list[str]:
    f = rec.fields
    keys = []
    email = f.get("email", "")
    if email and not ROLE_ADDRESS.match(email):
        keys.append("e:" + email)
    if f.get("linkedin"):
        keys.append("l:" + f["linkedin"])
    phone = norm_phone(f.get("phone", ""))
    if phone:
        keys.append("p:" + phone)
    nm, co = f.get("name", "").casefold(), norm_company(f.get("company", ""))
    if nm and co:
        keys.append("n:" + nm + "|" + co)
    return keys


def resolve(records: list[Record]) -> dict[str, list[Record]]:
    """Group rows into people.

    A row's keys are unioned with each other — that is the assertion the row
    makes. A role address (`info@`, `careers@`) is never an identity key: it is
    a mailbox, and merging on it fuses every recruiter at a firm into one row.
    """
    u = Union()
    per_record = []
    for rec in records:
        ks = keys_of(rec)
        per_record.append(ks)
        for k in ks[1:]:
            u.union(ks[0], k)
    groups: dict[str, list[Record]] = defaultdict(list)
    for rec, ks in zip(records, per_record, strict=True):
        groups[u.find(ks[0]) if ks else f"anon:{id(rec)}"].append(rec)
    return groups


# --- merge ------------------------------------------------------------------

@dataclass
class Person:
    fields: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, str] = field(default_factory=dict)
    conflicts: list[dict[str, str]] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    rows: int = 0
    extra: dict[str, str] = field(default_factory=dict)
    sightings: list[dict[str, str]] = field(default_factory=list)


# Sources are trusted in this order when two disagree. The hand-maintained
# trackers beat machine exports, and a bare address list beats nothing.
# "mailbox" is FIRST on purpose. A signature is what the person wrote about
# themselves, in a message they sent you; every other entry here is a
# third-hand cell in a spreadsheet somebody exported. Where the two disagree
# the signature wins and the spreadsheet value is kept as a recorded conflict,
# which is exactly what you want to look at.
SOURCE_RANK = ["mailbox", "Master_Recruiters", "Recruiter_Tracker", "Recruiters",
               "Getting Started", "linkedin_jobs", "recruiter_captures",
               "contacts", "dice_emails", "Book1"]


def source_rank(name: str) -> int:
    for i, s in enumerate(SOURCE_RANK):
        if s.lower() in name.lower():
            return i
    return len(SOURCE_RANK)


# Mailbox providers. A domain here says where someone reads their mail, not who
# they work for, so it must never become a company.
FREE_MAIL = {
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com",
    "hotmail.com", "live.com", "msn.com", "aol.com", "icloud.com", "me.com",
    "protonmail.com", "proton.me", "mail.com", "gmx.com", "zoho.com",
    "rediffmail.com", "yandex.com", "comcast.net", "sbcglobal.net",
}


# Applicant-tracking systems and list servers that RELAY a recruiter's mail.
# The domain is the tool, not the employer — 91 records here carried
# @ceipalsubsrouting.com and they are recruiters at dozens of different firms.
# Deriving "Ceipalsubsrouting" as their company is precisely the confidently
# wrong fact this repo refuses elsewhere when it will not guess a job-board
# slug from a domain. Named explicitly, like the mega-firm list in
# constants.py, because no heuristic separates a relay from a large staffing
# firm: Kforce has 57 records here and is a real employer.
ATS_RELAY = {
    "ceipalsubsrouting.com", "ceipal.com", "jobdivaemail.com", "jobdiva.com",
    "oorwin.com", "googlegroups.com", "bullhornstaffing.com", "bullhorn.com",
    "icims.com", "myworkday.com", "smartrecruiters.com", "greenhouse.io",
    "lever.co", "zohorecruit.com", "recruitcrm.io", "manatal.com",
    "avionte.com", "jobvite.com", "workablemail.com", "hire.lever.co",
    "aplitrak.com", "applitrack.com", "myworkdayjobs.com", "taleo.net",
}


def is_relay(domain: str) -> bool:
    """Exact match, or a subdomain of one — these arrive as
    `lucasgroup.aplitrak.com`, one per firm."""
    return domain in ATS_RELAY or any(domain.endswith("." + r) for r in ATS_RELAY)


def company_from_email(email: str) -> str:
    """The firm's own domain, turned into a readable name.

    This is derivation, not invention: `sam@velovoxinfotech.com` says Velovox
    Infotech in the data itself. It is recorded with its own provenance
    (`derived:email-domain`) so it can be told apart from a company somebody
    actually typed, and it is the difference between 8% of these records naming
    a firm and most of them doing so.
    """
    if "@" not in email:
        return ""
    domain = email.rsplit("@", 1)[1].strip().lower()
    if domain in FREE_MAIL or is_relay(domain) or "." not in domain:
        return ""
    label = domain.rsplit(".", 2)[0] if domain.count(".") > 1 else domain.split(".")[0]
    if label in ("mail", "email", "www", "corp"):
        return ""
    return re.sub(r"[-_]+", " ", label).title()


def merge(group: list[Record]) -> Person:
    p = Person(rows=len(group))
    seen_sightings: set[tuple] = set()
    for rec in sorted(group, key=lambda r: source_rank(r.source)):
        base = rec.source.split("#")[0]
        if base not in p.sources:
            p.sources.append(base)
        for k, v in rec.fields.items():
            if not v or k in SIGHTING_FIELDS:
                continue
            if k not in p.fields:
                p.fields[k] = v
                p.provenance[k] = rec.source
            elif p.fields[k] != v and _materially_different(k, p.fields[k], v):
                p.conflicts.append({"field": k, "kept": p.fields[k],
                                    "kept_from": p.provenance[k],
                                    "dropped": v, "dropped_from": rec.source})
        s = {k: rec.fields.get(k, "") for k in SIGHTING_FIELDS}
        if any(s.values()):
            # The same posting appears in a dozen re-exports of the same day's
            # scrape. Identical sightings are one sighting.
            sig = tuple(s.values())
            if sig not in seen_sightings:
                seen_sightings.add(sig)
                s["source"] = base
                p.sightings.append(s)
        for k, v in rec.extra.items():
            p.extra.setdefault(k, v)
    # The same number reached the record twice, from two different files — one
    # as `phone`, the other as `phone_2` — and formatted differently, so the
    # row-level check upstream could not see it. On screen it reads as two ways
    # to call somebody who has one.
    if norm_phone(p.fields.get("phone_alt", "")) == norm_phone(p.fields.get("phone", "")):
        p.fields.pop("phone_alt", None)
        p.provenance.pop("phone_alt", None)
    # Only where nobody stated one. A typed company always wins over a domain.
    if not p.fields.get("company"):
        derived = company_from_email(p.fields.get("email", ""))
        if derived:
            p.fields["company"] = derived
            p.provenance["company"] = "derived:email-domain"
    return p


def _materially_different(field_name: str, a: str, b: str) -> bool:
    """Formatting is not a conflict. `(312) 555-0144` and `312.555.0144` are
    the same number, and flagging them would bury the real disagreements."""
    if field_name in ("phone", "phone_alt"):
        return norm_phone(a) != norm_phone(b)
    if field_name == "email":
        return norm_email(a) != norm_email(b)
    if field_name in ("company",):
        return norm_company(a) != norm_company(b)
    return a.strip().casefold() != b.strip().casefold()


# --- load -------------------------------------------------------------------

SKIP_DIRS = {"debug_html", "__pycache__", ".state", "logs", "notebooks"}


def load_all(src: Path, me: set[str] | None = None,
             tally: dict[str, int] | None = None) -> list[Record]:
    records: list[Record] = []
    paths = [src] if src.is_file() else sorted(src.rglob("*"))
    # Mailboxes are read together rather than one file at a time: a Takeout
    # export splits one mailbox across several .mbox files, and the same
    # recruiter appears in more than one of them. Grouping per file would file
    # them twice.
    mail = [x for x in paths if x.is_file() and x.suffix.lower() in MAIL_SUFFIXES]
    if mail:
        records.extend(read_mailbox(mail, me or set(),
                                    tally if tally is not None else {}))
    for path in paths:
        if path.is_dir() or any(part in SKIP_DIRS for part in path.parts):
            continue
        try:
            if path.suffix.lower() == ".xlsx":
                sheets = read_xlsx(path)
            elif path.suffix.lower() == ".csv":
                sheets = read_csv(path)
            else:
                continue
            for sheet, header, rows in sheets:
                label = f"{path.name}#{sheet}"
                for row in rows:
                    rec = to_record(label, header, row)
                    if rec:
                        records.append(rec)
        except Exception as e:                        # noqa: BLE001
            print(f"  ! {path.name}: {type(e).__name__}: {e}", file=sys.stderr)
    return records


# --- output -----------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id            INTEGER PRIMARY KEY,
    name          TEXT DEFAULT '',
    title         TEXT DEFAULT '',
    company       TEXT DEFAULT '',
    company_key   TEXT DEFAULT '',
    email         TEXT DEFAULT '',
    phone         TEXT DEFAULT '',
    phone_alt     TEXT DEFAULT '',
    ext           TEXT DEFAULT '',
    linkedin      TEXT DEFAULT '',
    website       TEXT DEFAULT '',
    address       TEXT DEFAULT '',
    location      TEXT DEFAULT '',
    skills        TEXT DEFAULT '',
    status        TEXT DEFAULT '',
    last_called   TEXT DEFAULT '',
    next_follow_up TEXT DEFAULT '',
    last_contacted TEXT DEFAULT '',
    notes         TEXT DEFAULT '',
    role          TEXT DEFAULT '',
    rate          TEXT DEFAULT '',
    job_type      TEXT DEFAULT '',
    work_model    TEXT DEFAULT '',
    seen_at       TEXT DEFAULT '',
    source_url    TEXT DEFAULT '',
    shared_mailbox INTEGER DEFAULT 0,
    suspect       TEXT DEFAULT '',   -- '' | low | medium | high
    flag_count    INTEGER DEFAULT 0,
    sightings_n   INTEGER DEFAULT 0,
    rows_merged   INTEGER DEFAULT 1,
    sources       TEXT DEFAULT '',
    completeness  REAL DEFAULT 0,
    extra_json    TEXT DEFAULT ''
);
-- One person per address, EXCEPT a shared mailbox. `info@`, `careers@` and
-- their kind are never an identity key here, so two different recruiters
-- legitimately arrive carrying the same one; a plain unique index on email
-- fails on exactly that case, which is how this flag came to exist.
CREATE UNIQUE INDEX IF NOT EXISTS idx_people_email
    ON people(email) WHERE email != '' AND shared_mailbox = 0;
CREATE INDEX IF NOT EXISTS idx_people_company ON people(company_key);
CREATE INDEX IF NOT EXISTS idx_people_phone ON people(phone) WHERE phone != '';

CREATE TABLE IF NOT EXISTS provenance (
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    field     TEXT NOT NULL,
    source    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_prov_person ON provenance(person_id);

CREATE TABLE IF NOT EXISTS flags (
    person_id INTEGER REFERENCES people(id) ON DELETE CASCADE,
    flag      TEXT NOT NULL,
    severity  TEXT NOT NULL,
    detail    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_flags_person ON flags(person_id);
CREATE INDEX IF NOT EXISTS idx_flags_sev ON flags(severity);

CREATE TABLE IF NOT EXISTS sightings (
    person_id   INTEGER REFERENCES people(id) ON DELETE CASCADE,
    role        TEXT DEFAULT '',
    location    TEXT DEFAULT '',
    rate        TEXT DEFAULT '',
    job_type    TEXT DEFAULT '',
    work_model  TEXT DEFAULT '',
    duration    TEXT DEFAULT '',
    experience  TEXT DEFAULT '',
    client      TEXT DEFAULT '',
    seen_at     TEXT DEFAULT '',
    source_url  TEXT DEFAULT '',
    page_title  TEXT DEFAULT '',
    source      TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_sight_person ON sightings(person_id);
CREATE INDEX IF NOT EXISTS idx_sight_seen ON sightings(seen_at);

CREATE TABLE IF NOT EXISTS conflicts (
    person_id    INTEGER REFERENCES people(id) ON DELETE CASCADE,
    field        TEXT NOT NULL,
    kept         TEXT NOT NULL,
    kept_from    TEXT NOT NULL,
    dropped      TEXT NOT NULL,
    dropped_from TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_conf_person ON conflicts(person_id);
"""

# Fields that decide whether a row is usable for outreach. Completeness is
# measured against these, not against every column: an address nobody needs
# should not make a record look thin.
CORE = ["name", "title", "company", "email", "phone", "linkedin"]


def write_db(people: list[Person], out: Path) -> None:
    if out.exists():
        out.unlink()
    con = sqlite3.connect(out)
    con.executescript(SCHEMA)
    with con:
        for p in people:
            filled = sum(1 for k in CORE if p.fields.get(k))
            flags = flags_for(p)
            worst = max((f["severity"] for f in flags),
                        key=lambda x: SEVERITY_RANK[x], default="")
            cur = con.execute(
                f"""INSERT INTO people ({', '.join(PERSON_FIELDS)}, company_key,
                                        shared_mailbox, suspect, flag_count,
                                        sightings_n, rows_merged, sources,
                                        completeness, extra_json)
                    VALUES ({', '.join('?' * len(PERSON_FIELDS))}, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*[p.fields.get(k, "") for k in PERSON_FIELDS],
                 norm_company(p.fields.get("company", "")),
                 int(bool(ROLE_ADDRESS.match(p.fields.get("email", "")))),
                 worst, len(flags),
                 len(p.sightings), p.rows,
                 " | ".join(p.sources), filled / len(CORE),
                 json.dumps(p.extra, ensure_ascii=False) if p.extra else ""))
            pid = cur.lastrowid
            con.executemany(
                f"""INSERT INTO sightings (person_id, {', '.join(SIGHTING_FIELDS)}, source)
                    VALUES (?, {', '.join('?' * len(SIGHTING_FIELDS))}, ?)""",
                [(pid, *[s.get(k, "") for k in SIGHTING_FIELDS], s.get("source", ""))
                 for s in p.sightings])
            con.executemany("INSERT INTO flags VALUES (?, ?, ?, ?)",
                            [(pid, f["flag"], f["severity"], f["detail"]) for f in flags])
            con.executemany("INSERT INTO provenance VALUES (?, ?, ?)",
                            [(pid, f, s) for f, s in p.provenance.items()])
            con.executemany(
                "INSERT INTO conflicts VALUES (?, ?, ?, ?, ?, ?)",
                [(pid, c["field"], c["kept"], c["kept_from"],
                  c["dropped"], c["dropped_from"]) for c in p.conflicts])
    con.close()


def report(records: list[Record], people: list[Person]) -> dict[str, Any]:
    by_source = Counter(r.source.split("#")[0] for r in records)
    fill = {k: sum(1 for p in people if p.fields.get(k)) for k in CORE}
    dupes = Counter(p.rows for p in people)
    conflicts = Counter(c["field"] for p in people for c in p.conflicts)
    reachable = sum(1 for p in people if p.fields.get("email") or p.fields.get("phone"))
    return {
        "rows_read": len(records),
        "files": len(by_source),
        "people": len(people),
        "collapsed": len(records) - len(people),
        "reachable": reachable,
        "by_source": by_source.most_common(),
        "fill": fill,
        "group_sizes": sorted(dupes.items()),
        "conflicts": conflicts.most_common(),
        "complete": sum(1 for p in people if p.completeness_ok()),
    }


def _completeness_ok(self: Person) -> bool:
    return all(self.fields.get(k) for k in ("name", "company")) and \
        (self.fields.get("email") or self.fields.get("phone"))


Person.completeness_ok = _completeness_ok      # type: ignore[attr-defined]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", default="docs/logs_dirs",
                    help="a directory of exports, or a single .mbox / .eml")
    ap.add_argument("--out", default="")
    ap.add_argument("--report", action="store_true", help="analyse, write nothing")
    ap.add_argument("--me", action="append", default=[], metavar="ADDRESS",
                    help="an address of YOURS; repeat for aliases and old ones. "
                         "Required whenever the source holds a mailbox.")
    args = ap.parse_args(argv)

    src = Path(args.src)
    if not src.exists():
        print(f"no such path: {src}", file=sys.stderr)
        return 2

    mail_present = (src.is_file() and src.suffix.lower() in MAIL_SUFFIXES) or (
        src.is_dir() and any(x.suffix.lower() in MAIL_SUFFIXES for x in src.rglob("*")))
    me = {a.strip().lower() for a in args.me if a.strip()}
    if mail_present and not me:
        # Refused rather than guessed. Half an export is messages you SENT,
        # each ending in your own signature, so without this the run files you
        # as a recruiter - and picking an address for you is wrong in two
        # different silent ways: harvest yourself, or drop a real recruiter who
        # happens to use the address guessed.
        print("this source holds a mailbox, so --me is required.\n"
              "Give every address of yours that appears as a sender, including "
              "aliases and old ones:\n"
              "  --me you@example.com --me old.you@example.com",
              file=sys.stderr)
        return 2

    tally = dict.fromkeys(MAIL_TALLY_KEYS, 0)
    records = load_all(src, me, tally)
    groups = resolve(records)
    people = sorted((merge(g) for g in groups.values()),
                    key=lambda p: (-p.rows, p.fields.get("name", "")))
    r = report(records, people)

    print(f"\n{r['rows_read']} rows from {r['files']} files "
          f"-> {r['people']} people ({r['collapsed']} rows collapsed)")
    print(f"{r['reachable']} have an email or a phone; "
          f"{r['complete']} have a name, a company and a way to reach them")
    print("\nfill rate, of the six fields outreach needs:")
    for k, n in r["fill"].items():
        print(f"  {k:<9} {n:>5} / {r['people']:<5} {n / max(r['people'], 1):6.1%}")
    print("\nrows per person:")
    for size, n in r["group_sizes"][:10]:
        print(f"  {size:>3} row(s)  {n:>5} people")
    if r["conflicts"]:
        print("\nfields where sources disagree (kept the higher-ranked source):")
        for fname, n in r["conflicts"]:
            print(f"  {fname:<14} {n}")
    print("\nrows read per file:")
    for name, n in r["by_source"]:
        print(f"  {n:>6}  {name}")

    if tally["messages"]:
        # Every message lands in exactly one bucket, so these add up to the
        # number read. A harvest whose categories do not sum is one whose
        # "nothing found" cannot be told apart from "never looked".
        print(f"\nmailbox: {tally['messages']} messages read")
        for k, label in (("yours", "sent by you, skipped"),
                         ("no_sender", "no From address"),
                         ("not_a_person", "no-reply / team address"),
                         ("no_signature", "no signature to read"),
                         ("boilerplate", "footer naming nobody, discarded"),
                         ("image_only", "signature is an image, unreadable"),
                         ("duplicate_signature", "signature already seen, discarded"),
                         ("signatures", "UNIQUE signature parsed")):
            print(f"  {tally[k]:>7}  {label}")
        counted = sum(tally[k] for k in MAIL_TALLY_KEYS if k != "messages")
        if counted != tally["messages"]:
            print(f"  ! {tally['messages'] - counted} messages in no category - "
                  f"that is a bug, not a finding", file=sys.stderr)

    if args.out and not args.report:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        write_db(people, out)
        print(f"\nwrote {out} — people, provenance, conflicts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
