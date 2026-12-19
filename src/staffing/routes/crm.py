"""The imported recruiter CRM, read-only.

Owns HTTP only; the queries are in `staffing/crm.py`, which opens its own
read-only connection to a **different** database file. That is why this router
ignores the `con` it is handed — the pipeline connection has nothing to do with
the import.

Nothing here writes. Promoting somebody out of the import and into `contacts`
is a separate decision and will go through the existing `POST /api/contacts`,
so that a recruiter you actually work gets there the same way whichever door
they came in by.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse

from .. import crm, db
from ..contacts import match_company, profile_url


def _name_key(name: str, company: str) -> str:
    """The weakest identity key: a person's name and the firm they were filed
    under, both flattened. Only consulted when there is no address and no
    profile URL to go on."""
    flat = lambda x: re.sub(r"[^a-z0-9]", "", (x or "").lower())   # noqa: E731
    return flat(name) + "|" + flat(company)


def _promotion_note(p: dict) -> str:
    """Why this row looks the way it does, carried across with it.

    A promoted contact whose company was guessed from an email domain, or who
    is flagged, must say so on arrival. The alternative is a clean-looking row
    in `contacts` that quietly lost the caveat it had in the import.
    """
    bits = [f"From the CRM import: {p.get('rows_merged', 1)} row(s), "
            f"{p.get('sources', '') or 'source unknown'}."]
    for f in p.get("flags", []):
        bits.append(f"[{f['severity']}] {f['flag']}: {f['detail']}")
    return " ".join(bits)[:900]


# Day 0 of an Excel date serial. The linkedin_jobs exports stored `seen_at` as
# one ("45996.50136..."), the hand trackers as ISO text, and 363 rows not at all.
EXCEL_EPOCH = date(1899, 12, 30)


def _seen_day(raw: str) -> str:
    """The day a sighting happened as YYYY-MM-DD, or '' when it cannot be read.

    '' is skipped, never replaced by today: `interactions.at` is the day it
    happened, and a posting from December filed as today would read as the
    newest thing in the person's history.
    """
    s = (raw or "").strip()
    try:
        return (EXCEL_EPOCH + timedelta(days=int(float(s)))).isoformat()
    except (ValueError, OverflowError):
        pass
    try:
        return date.fromisoformat(s[:10]).isoformat()
    except ValueError:
        return ""


def _sighting_rows(sightings: list[dict]) -> list[tuple[str, str]]:
    """(day, body) for each distinct posting, oldest first.

    One posting scraped on six runs is six rows in the import and one fact, so
    the same role on the same day is written once. A sighting with no role says
    nothing about what they were hiring for and is skipped. The body carries no
    arrow: `db.board` reads an arrow in a system row as a stage move.
    """
    out: dict[tuple[str, str], str] = {}
    for s in sightings:
        role = (s.get("role") or "").strip()
        day = _seen_day(s.get("seen_at") or "")
        if not role or not day or (day, role.casefold()) in out:
            continue
        detail = " · ".join(x.strip() for x in (role, s.get("location"), s.get("rate"),
                                                 s.get("job_type")) if x and x.strip())
        src = (s.get("source") or "").strip()
        out[(day, role.casefold())] = (f"Seen posting {detail}"
                                       + (f" ({src}, from the import)" if src
                                          else " (from the import)"))
    return sorted((day, body) for (day, _), body in out.items())


def _missing_history(con: sqlite3.Connection, contact_id: int | None,
                     pid: int) -> list[tuple[str, str]]:
    """This person's postings not yet in `contact_id`'s history.

    Matched on (day, body), so filing again adds only what is new. That is what
    lets the recruiters filed before this existed get their history through the
    same button, instead of through a second door.
    """
    have = set()
    if contact_id is not None:
        have = {(r["at"], r["body"]) for r in db.rows(
            con, "SELECT at, body FROM interactions WHERE contact_id = ? "
                 "AND channel = 'system'", (contact_id,))}
    return [x for x in _sighting_rows(crm.sightings(pid)) if x not in have]


def _write_history(con: sqlite3.Connection, contact_id: int, company_id: int | None,
                   pid: int) -> int:
    """Write the missing postings as the app's own history. Caller holds `with con:`.

    `system` and `-`: nothing that measures silence or replies counts them,
    because a posting you saw is not contact you made.
    """
    missing = _missing_history(con, contact_id, pid)
    for day, body in missing:
        db.add_interaction(con, company_id, "system", "-", body, at=day,
                           contact_id=contact_id, commit=False)
    return len(missing)


def _allowed(tier: str, sort: str) -> None:
    """Both are interpolated into SQL from an allow-list. A name not on it is a
    400: ignoring it answered with everyone, which reads as a match."""
    if tier and tier not in crm.TIERS:
        raise HTTPException(400, f"unknown tier {tier!r}; one of {', '.join(crm.TIERS)}")
    if sort not in crm.SORTS:
        raise HTTPException(400, f"unknown sort {sort!r}; one of {', '.join(crm.SORTS)}")


def router(con: sqlite3.Connection) -> APIRouter:      # noqa: ARG001
    r = APIRouter(prefix="/api")

    @r.get("/crm/stats")
    def crm_stats() -> dict:
        """Counts, the tier breakdown, the firms, and the months seen.

        Answers 200 with `available: false` when the file has not been built —
        a screen that says "no data" and one that says "you have not built this
        yet" must never look the same.
        """
        return crm.stats()

    @r.get("/crm")
    def crm_people(q: str = "", tier: str = "", sort: str = "completeness",
                   limit: int = 200) -> dict:
        _allowed(tier, sort)
        return crm.people(q=q, tier=tier, sort=sort, limit=limit)

    @r.get("/crm/export.csv")
    def crm_export(q: str = "", tier: str = "", sort: str = "completeness"):
        """The list as it is filtered on screen, as a CSV.

        Registered BEFORE /crm/{pid}, which would otherwise match
        "export.csv" and fail to parse it as an integer.
        """
        _allowed(tier, sort)
        buf = io.StringIO()
        csv.writer(buf).writerows(crm.export_rows(q=q, tier=tier, sort=sort))
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]), media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="crm-people.csv"'})

    @r.get("/crm/{pid}")
    def crm_person(pid: int) -> dict:
        p = crm.person(pid)
        if p is None:
            raise HTTPException(404, "no such person, or the CRM import has not been built")
        return p

    @r.get("/crm/{pid}/as-contact")
    def crm_as_contact(pid: int) -> dict:
        """This person, shaped as a contact — and nothing written.

        A GET, because it writes nothing and must not: the caller posts the
        result to `POST /api/contacts`, so a recruiter reaches `contacts`
        through the one door whichever screen sent them. Two round trips buys a
        single writer, which is why the capture route, the add form and this
        all end up in the same place with the same rules — including queueing
        no outreach task, because a row off a spreadsheet is not somebody you
        have spoken to.

        The import is a pile you look through; `contacts` is people you are
        actually dealing with. See `POST /api/crm/promote` for moving a whole
        filtered set across at once — one at a time was the only way to do it
        for a while, which was fine for correcting a capture and useless for
        517 recruiters.
        """
        p = crm.person(pid)
        if p is None:
            raise HTTPException(404, "no such person, or the CRM import has not been built")
        if not (p.get("name") or "").strip():
            # A contact needs a name, and 6,848 of these are an address alone.
            # Refusing here beats filing a row called "".
            raise HTTPException(400, "this record has no name — it is an email address and "
                                     "nothing else, so there is no person to file yet")
        return {
            "name": p["name"], "title": p.get("title", ""),
            "company": p.get("company", ""), "location": p.get("address", ""),
            "email": p.get("email", ""), "phone": p.get("phone", ""),
            "profile_url": p.get("linkedin", ""),
            "notes": _promotion_note(p), "source": "crm-import",
        }

    @r.post("/crm/promote")
    def crm_promote(body: dict = Body(default={})) -> dict:
        """File a whole filtered set of imported people into `contacts`.

        One at a time was the only route for a while. That is the right shape
        for correcting a capture and the wrong one for 517 recruiters, which is
        why they sat in the import while the Recruiters screen stayed empty.

        What it will not do, and why each:

        - **Nameless rows.** 6,848 of these are an address and nothing else. A
          contact called '' is one you can never greet.
        - **Anything flagged `high`.** Seven addresses name a well-known firm
          while writing from a consumer mailbox. Filing a probable scam beside
          the recruiters you actually deal with is how it stops looking like
          one.
        - **People already there.** Matched on the LinkedIn URL and on the
          email, so running it twice files nobody twice.
        - **Queue a task.** Same rule as the add form: a row off a spreadsheet
          is not somebody you have spoken to.

        `dry_run` is the default. Nothing is written until you ask twice.
        """
        tier = body.get("tier") or "workable"
        _allowed(tier, "completeness")
        limit = max(1, min(int(body.get("limit") or 1000), 2000))
        dry_run = bool(body.get("dry_run", True))

        listing = crm.people(tier=tier, sort="completeness", limit=limit)
        if not listing.get("available"):
            raise HTTPException(400, "the CRM import has not been built yet — run "
                                     "scripts/crm_ingest.py first")

        # Each key maps to the contact it found, so an already-filed person can
        # still be handed the history they were filed without. None marks one
        # filed earlier in THIS run, which has no id yet.
        have = db.rows(con, "SELECT id, company_id, profile_url, email, name, "
                            "company_raw FROM contacts")
        have_urls = {r["profile_url"]: r for r in have if r["profile_url"]}
        have_mail = {(r["email"] or "").lower(): r for r in have if r["email"]}
        # Third key, and it is load-bearing. Exactly 12 of the 517 usable rows
        # carry a phone and neither an email nor a LinkedIn URL, so on a second
        # run those twelve matched nothing and filed again. Name plus firm is
        # weaker than either of the others and is used only when both are
        # absent, never to override them.
        have_name = {_name_key(r["name"], r["company_raw"]): r for r in have}

        filed, skipped = [], {"no name": 0, "flagged high": 0, "already filed": 0}
        backfill: list[tuple[dict, int]] = []
        for row in listing["people"]:
            if not (row.get("name") or "").strip():
                skipped["no name"] += 1
                continue
            if row.get("suspect") == "high":
                skipped["flagged high"] += 1
                continue
            url = profile_url(row.get("linkedin") or "")
            mail = (row.get("email") or "").lower()
            key = _name_key(row.get("name") or "", row.get("company") or "")
            if ((url and url in have_urls) or (mail and mail in have_mail)
                    or (not url and not mail and key in have_name)):
                skipped["already filed"] += 1
                found = ((have_urls.get(url) if url else None)
                         or (have_mail.get(mail) if mail else None)
                         or (have_name.get(key) if not url and not mail else None))
                if found:
                    backfill.append((found, row["id"]))
                continue
            person = crm.person(row["id"])
            if person is None:
                continue
            filed.append({
                "name": person["name"], "title": person.get("title", ""),
                "company": person.get("company", ""), "location": person.get("address", ""),
                "email": person.get("email", ""), "phone": person.get("phone", ""),
                "profile_url": profile_url(person.get("linkedin") or ""),
                "notes": _promotion_note(person), "pid": row["id"],
            })
            if url:
                have_urls[url] = None
            if mail:
                have_mail[mail] = None
            have_name[key] = None

        if dry_run:
            history = (sum(len(_missing_history(con, None, f["pid"])) for f in filed)
                       + sum(len(_missing_history(con, c["id"], pid)) for c, pid in backfill))
            return {"dry_run": True, "would_file": len(filed),
                    "would_add_history": history,
                    "skipped": skipped, "tier": tier,
                    "sample": [f["name"] for f in filed[:8]]}

        # One transaction. A half-finished bulk file is worse than none: you
        # cannot tell which half, and running it again would double the rest.
        today = date.today().isoformat()
        history = 0
        with con:
            for f in filed:
                raw = (f["company"] or "").strip()
                matched = match_company(con, raw, f["email"])
                company_id = matched["id"] if matched else None
                cur = con.execute(
                    """INSERT INTO contacts (company_id, name, title, profile_url,
                                             location, email, phone, company_raw,
                                             source, notes, created_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'crm-import', ?, ?)""",
                    (company_id, f["name"], f["title"], f["profile_url"], f["location"],
                     f["email"], f["phone"], raw, f["notes"], today))
                history += _write_history(con, int(cur.lastrowid), company_id, f["pid"])
            for c, pid in backfill:
                history += _write_history(con, c["id"], c["company_id"], pid)
        return {"dry_run": False, "filed": len(filed), "history_added": history,
                "skipped": skipped, "tier": tier}

    return r
