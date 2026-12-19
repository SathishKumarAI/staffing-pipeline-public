"""Reading text you pasted. One route, and it writes nothing.

The parsing is in `staffing/paste.py`, which has no network import at all —
that is the guarantee, not a convention. This reads what you already had on
screen; it never fetches a profile, iterates a search, or runs over a list.

Filing what it found goes through `POST /api/contacts` like every other door
into that table, so the identity check on the LinkedIn URL and the rule that no
outreach task is queued apply here too.
"""

from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Body, HTTPException

from .. import db, paste, pastekinds, replyread
from ..contacts import match_company

# Long enough for a pasted profile, short enough that a mis-paste of a whole
# document is refused rather than parsed for a minute.
MAX_CHARS = 20_000


def _firm_in(con: sqlite3.Connection, text: str) -> dict | None:
    """A firm on your list that the text names, the longest name first.

    Whole words, and four letters or more: "EY" is inside half the language.
    """
    low = text.lower()
    firms = sorted(db.rows(con, "SELECT id, name FROM companies"),
                   key=lambda c: -len(c["name"]))
    for c in firms:
        name = c["name"].split("(")[0].strip().lower()
        if len(name) >= 4 and re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", low):
            return {"id": c["id"], "name": c["name"]}
    return None


# The kinds Capture's chips may force: the ones decided by the text alone.
FORCEABLE = ("people", "firms", "job_post")


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/paste")
    def read_paste(body: dict = Body(...)) -> dict:
        """What the text says, with the line each field came from.

        Writes nothing, so it is safe to paste, look, and change your mind.
        """
        text = body.get("text") or ""
        if not text.strip():
            raise HTTPException(400, "nothing to read — paste a profile, a signature "
                                     "or a job post first")
        if len(text) > MAX_CHARS:
            raise HTTPException(400, f"that is {len(text):,} characters; this reads one "
                                     f"profile or signature at a time, up to {MAX_CHARS:,}")
        return paste.parse(text)

    @r.post("/paste/smart")
    def read_any(body: dict = Body(...)) -> dict:
        """What was pasted, whatever it is. Writes nothing.

        Six answers. `people`, `firms` and `job_post` are decided by the text
        alone (`pastekinds.classify`). The other three need to know who is on
        file, so they are decided here:

          reply   the text holds the address of a recruiter you have
          invite  it names a firm on your list, a step and a day
          person  anything else: one profile or signature, read by `paste.py`

        `why` says which rule fired, and the page offers "read it as one
        person" for the day a rule is wrong. `as` (people, firms or job_post)
        skips the guess for one of the three read from the text alone; the
        other three need someone on file, so they cannot be forced. Any other
        `as` is a 400, never a default.
        """
        text = body.get("text") or ""
        if not text.strip():
            raise HTTPException(400, "nothing to read: paste something first")
        if len(text) > MAX_CHARS:
            raise HTTPException(400, f"that is {len(text):,} characters; this reads up to "
                                     f"{MAX_CHARS:,}. A whole export goes through CRM import")
        forced = body.get("as")
        if forced is not None and forced not in FORCEABLE:
            raise HTTPException(400, f"as must be one of {', '.join(FORCEABLE)}")
        kind, why = (forced, "you asked for it") if forced else pastekinds.classify(text)
        if kind == "people":
            rows = pastekinds.people(text)
            have = {x["email"].lower() for x in db.rows(
                con, "SELECT email FROM contacts WHERE email != ''")}
            for x in rows:
                x["known"] = x["email"] in have
            return {"kind": kind, "why": why, "people": rows}
        if kind == "firms":
            rows = pastekinds.firms(text)
            have = {x["name"].lower() for x in db.rows(con, "SELECT name FROM companies")}
            for x in rows:
                x["known"] = bool(x["name"]) and x["name"].lower() in have
            return {"kind": kind, "why": why, "firms": rows}
        if kind == "job_post":
            post = pastekinds.job_post(text)
            firm = match_company(con, post["company"]) if post["company"] else None
            firm = {"id": firm["id"], "name": firm["name"]} if firm else _firm_in(con, text)
            return {"kind": kind, "why": why, "post": post, "firm": firm}

        addresses = [a.lower() for a in paste.EMAIL_RE.findall(text)]
        who = next((x for a in addresses for x in db.rows(
            con, "SELECT p.id, p.name, p.company_id, c.name AS company FROM contacts p "
                 "LEFT JOIN companies c ON c.id = p.company_id "
                 "WHERE LOWER(p.email) = ? AND p.dropped_at = ''", (a,))), None)
        step = replyread.read(text)
        if who:
            return {"kind": "reply", "why": f"it holds {who['name']}'s address",
                    "contact": who, **step}
        firm = _firm_in(con, text)
        if firm and step["task"] and step["task"]["day_from"]:
            return {"kind": "invite", "firm": firm, **step,
                    "why": f"it names {firm['name']} and a day"}
        return {"kind": "person", "why": why, "person": paste.parse(text)}

    return r
