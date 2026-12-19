"""Turning a captured LinkedIn profile into a tracked recruiter.

The bookmarklet sends what the page says. The company string it sends is free
text ("Aston Carter · Full-time", "TEKsystems | Talent Acquisition"), so it has
to be matched against the 200 names rather than looked up.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from urllib.parse import urlsplit

from .db import add_interaction, add_task, one, rows

_SUFFIXES = re.compile(
    r"\b(inc|llc|ltd|corp|corporation|company|co|group|staffing|recruiting|"
    r"recruitment|solutions|services|consulting|partners|technologies|technology)\b",
    re.I,
)


def _key(name: str) -> str:
    """A company name reduced to its distinctive words.

    "Aston Carter, Inc." and "Aston Carter Staffing" both key to "aston carter",
    which is what makes a captured profile land on the right row.
    """
    s = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower())
    s = _SUFFIXES.sub(" ", s)
    return " ".join(s.split())


def match_company(con: sqlite3.Connection, raw: str, email: str = "") -> dict | None:
    """Best company for a captured company string, or None if nothing is close.

    None is a real answer: a recruiter at a firm you never listed is still worth
    keeping, so the caller files the contact without a company rather than
    guessing one wrong.

    `email` is a second pass, used only when the name finds nothing.
    """
    all_c = rows(con, "SELECT id, name, tier, category, website FROM companies")
    want = _key(raw)
    if want:
        keyed = [(c, _key(c["name"])) for c in all_c]
        for c, k in keyed:
            if k == want:
                return c
        # one side contains the other, longest match wins ("aston carter" inside
        # "aston carter full time"); a two-character key would match everything,
        # so substring matching needs a floor
        cands = [(c, k) for c, k in keyed if len(k) >= 4 and (k in want or want in k)]
        if cands:
            return max(cands, key=lambda ck: len(ck[1]))[0]
    return _match_domain(all_c, raw, email)


def _match_domain(companies: list[dict], raw: str, email: str) -> dict | None:
    """The firm whose website host IS this address's domain, or a parent of it.

    An exact string, not fuzzy matching by the back door: `@vsoftconsulting.com`
    against `vsoftconsulting.com`, never `@notvsoftconsulting.com`. Exactness
    is also why consumer mailboxes and ATS relays need no list here — no firm's
    website is gmail.com or ceipal.com.

    Refused when the firm typed beside it is a different name: "Acme" with an
    @kforce.com address filed under Kforce would be a row that disagrees with
    itself. A firm the ingest derived FROM the domain ("Vsoftconsulting") is
    spelled inside it and passes.
    """
    domain = email.rpartition("@")[2].strip().lower()
    if not domain:
        return None
    flat = re.sub(r"[^a-z0-9]", "", (raw or "").lower())
    if flat and flat not in domain.replace(".", "").replace("-", ""):
        return None
    for c in companies:
        site = (c.get("website") or "").strip()
        host = (urlsplit(site if "//" in site else "//" + site).hostname or "")
        host = host.removeprefix("www.")
        if host and (domain == host or domain.endswith("." + host)):
            return c
    return None


def profile_url(raw: str) -> str:
    """A LinkedIn profile URL, or '' if what arrived does not identify a person.

    This is the identity key for a contact, so anything that is not actually one
    person's profile has to become ''. A capture from a search results page or a
    side panel carries the *search* URL — the same string for everyone on it —
    and storing that would file the second recruiter on top of the first.
    """
    url = (raw or "").split("?")[0].split("#")[0].strip().rstrip("/")
    slug = re.search(r"/in/([^/]+)", url)
    if not slug or not slug.group(1):
        return ""
    kept = url[:url.index(slug.group(0)) + len(slug.group(0))]
    # One spelling per person. Text people paste — a signature, a headline —
    # almost never carries the scheme, so `www.linkedin.com/in/dana` and
    # `https://www.linkedin.com/in/dana` would be two identity keys for one
    # human, and the partial unique index cannot see that they are the same.
    # Normalising here rather than at each caller is the point of the function:
    # identity is decided in one place.
    kept = re.sub(r"^(?:https?://)?(?:www\.)?", "", kept, flags=re.IGNORECASE)
    return "https://www.linkedin.com/" + kept.split("linkedin.com/", 1)[-1] \
        if "linkedin.com/" in kept.lower() else ""


def capture(con: sqlite3.Connection, payload: dict) -> dict:
    """Store a captured profile and queue the outreach that follows it.

    Re-capturing the same profile updates it instead of creating a duplicate and
    does NOT queue a second outreach task — clicking the bookmarklet twice on one
    recruiter is a slip, not a decision to contact them twice.
    """
    url = profile_url(payload.get("profile_url", ""))
    name = (payload.get("name") or "").strip()
    if not name:
        raise ValueError("a captured profile needs at least a name")

    company_raw = (payload.get("company") or "").strip()
    company = match_company(con, company_raw, payload.get("email") or "")

    existing = one(con, "SELECT * FROM contacts WHERE profile_url = ? AND profile_url != ''",
                   (url,)) if url else None
    if existing:
        con.execute(
            """UPDATE contacts SET name = ?, title = ?, location = ?, company_raw = ?,
                                   company_id = COALESCE(company_id, ?)
               WHERE id = ?""",
            (name, payload.get("title", ""), payload.get("location", ""), company_raw,
             company["id"] if company else None, existing["id"]),
        )
        con.commit()
        return {"contact_id": existing["id"], "company": company, "created": False,
                "task_id": None}

    cur = con.execute(
        """INSERT INTO contacts (company_id, name, title, profile_url, location,
                                 company_raw, source, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (company["id"] if company else None, name, payload.get("title", ""), url,
         payload.get("location", ""), company_raw, payload.get("source", "bookmarklet"),
         payload.get("notes", ""), date.today().isoformat()),
    )
    contact_id = int(cur.lastrowid)

    task_id = None
    if company:
        # A company started from the weekly queue already carries an unnamed
        # "send the recruiter a note" task. Naming that one is the whole point of
        # capturing a profile — adding a second would have you write to the same
        # firm twice.
        pending = one(con, """SELECT id FROM tasks WHERE company_id = ? AND kind = 'outreach'
                              AND done_at IS NULL AND contact_id IS NULL
                              ORDER BY due_date LIMIT 1""", (company["id"],))
        if pending:
            con.execute("UPDATE tasks SET contact_id = ?, notes = ? WHERE id = ?",
                        (contact_id, f"Reach out to {name}", pending["id"]))
            task_id = pending["id"]
        else:
            task_id = add_task(con, company["id"], "outreach", contact_id=contact_id,
                               notes=f"Reach out to {name}")
        con.execute("UPDATE companies SET started_at = COALESCE(started_at, ?) WHERE id = ?",
                    (date.today().isoformat(), company["id"]))
        # History, not contact: filing someone is not writing to them, so this
        # is a 'system' row and must not start the gone-quiet clock.
        add_interaction(con, company["id"], "system", "-", f"recruiter filed: {name}",
                        contact_id=contact_id, commit=False)
    con.commit()
    return {"contact_id": contact_id, "company": company, "created": True, "task_id": task_id}
