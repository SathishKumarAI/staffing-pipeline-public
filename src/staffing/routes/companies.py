"""Browsing and editing the company list, and the job board attached to one.

Owns: list with filters, the hand-edit PATCH, board configuration, live postings,
and a local model's opinion of those postings.
Does not own: importing the workbook or re-tiering the whole list — those are the
spreadsheet's routes and live in `workbook.py`.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException

from .. import crm, db, scoring
from ..constants import STATUSES, TASK_KINDS
from ..postings import board_from_url, fetch_postings
from ..tiers import suggest_tier


def _in_import(name: str) -> dict:
    """How many people in the CRM import name this firm, and the word to search.

    The research task says "find a named recruiter"; the import often already
    holds one. The count is a text search on the firm's first word, so it is an
    upper bound ("vaco" is also inside "Avaconsulting") and is shown as one.
    """
    word = name.split("(")[0].strip()
    if len(word) < 3:
        return {"q": word, "n": 0}
    try:
        found = crm.people(q=word, limit=1)
    except Exception:       # noqa: BLE001 - the import is optional; its absence is not an error
        return {"q": word, "n": 0}
    return {"q": word, "n": found.get("total", 0) if found.get("available") else 0}


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/companies")
    def list_companies(tier: int | None = None, status: str | None = None,
                       q: str | None = None, verified: bool | None = None,
                       limit: int = 500) -> list[dict]:
        sql = "SELECT * FROM companies WHERE 1=1"
        args: list = []
        if tier:
            sql += " AND tier = ?"
            args.append(tier)
        if status:
            sql += " AND status = ?"
            args.append(status)
        if verified is not None:
            sql += " AND verified = ?"
            args.append(int(verified))
        if q:
            sql += " AND (name LIKE ? OR category LIKE ? OR hq LIKE ?)"
            args += [f"%{q}%"] * 3
        sql += " ORDER BY priority DESC, tier, name LIMIT ?"
        args.append(limit)
        return db.rows(con, sql, tuple(args))

    @r.get("/board")
    def board() -> dict:
        """The same companies as the list, grouped by the stage they are in.

        Columns come from `STATUSES` so the board can never invent a stage the
        rest of the app does not know, and empty columns are returned rather
        than skipped — a stage with nothing in it is information.
        """
        cards = db.board(con)
        by_status: dict[str, list] = {s: [] for s in STATUSES}
        for c in cards:
            by_status.setdefault(c["status"], []).append(c)
        return {"columns": STATUSES, "cards": by_status, "in_play": len(cards)}

    @r.get("/companies/{cid}")
    def company_record(cid: int) -> dict:
        """One firm, with the people and the open work attached to it.

        Recruiters here are the ACTIVE ones, like every other count about
        recruiters: a dropped person is somebody you set aside, and listing them
        under the firm would put them back in front of you. Tasks are the open
        ones, in the order the other screens show them.
        """
        c = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
        if not c:
            raise HTTPException(404, "no such company")
        return {**c,
                "contacts": db.rows(con, """SELECT id, name, title, email, phone FROM contacts
                                            WHERE company_id = ? AND dropped_at = ''
                                            ORDER BY name COLLATE NOCASE""", (cid,)),
                "tasks": [t for t in db.open_tasks(con) if t["company_id"] == cid],
                "kinds": {k: v[0] for k, v in TASK_KINDS.items()},
                "submissions": db.submissions(con, cid),
                "posts": db.firm_posts(con, cid),
                "jobs": db.rows(con, "SELECT id, title, stage, saved_at FROM jobs "
                                     "WHERE company_id = ? ORDER BY saved_at DESC, id DESC",
                                (cid,)),
                "import": _in_import(c["name"]),
                "lists": db.firm_marks(con, c["name"]),
                # The file name on My materials, to start the "resume sent" box.
                "resume_name": (db.get_profile(con).get("resume_path") or "")
                .replace("\\", "/").rsplit("/", 1)[-1]}

    @r.patch("/companies/{cid}")
    def update_company(cid: int, body: dict = Body(...)) -> dict:
        allowed = {"tier", "priority", "status", "notes", "board_type", "board_slug"}
        fields = {k: v for k, v in body.items() if k in allowed}
        if not fields:
            raise HTTPException(400, f"nothing to update; allowed: {sorted(allowed)}")
        if "status" in fields and fields["status"] not in STATUSES:
            raise HTTPException(400, f"status must be one of {STATUSES}")
        # a hand-set tier must survive the next spreadsheet import
        if "tier" in fields:
            fields["tier_locked"] = 1
        before = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
        if not before:
            raise HTTPException(404, "no such company")
        # One transaction: a status that moved with no log entry is a board
        # lying about how long this firm has been sitting where it is.
        with con:
            con.execute(
                f"UPDATE companies SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                (*fields.values(), cid))
            if fields.get("status") == "Closed" and before["status"] != "Closed":
                # A closed firm's tasks stayed overdue on Today for ever.
                n = con.execute("UPDATE tasks SET done_at = ? WHERE company_id = ? "
                                "AND done_at IS NULL", (date.today().isoformat(), cid)).rowcount
                if n:
                    db.add_interaction(con, cid, "system", "-",
                                       f"Closed, so {n} open task(s) were closed with it",
                                       commit=False)
            if "status" in fields and fields["status"] != before["status"]:
                db.add_interaction(con, cid, "system", "-",
                                   f"{before['status']} → {fields['status']}", commit=False)
        return db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,)) or {}

    @r.post("/companies")
    def add_company(body: dict = Body(...)) -> dict:
        """One firm, by name. For the recruiter whose firm is not in the sheet:
        493 of 503 people on file were at firms with no row here, so they could
        have no task, no draft and no "gone quiet".

        Goes through `add_discovered_company`, so a firm you already have is
        returned untouched. A new one arrives unverified and not started, with
        the tier the name alone suggests.
        """
        name = " ".join(str(body.get("name") or "").split())
        if not name:
            raise HTTPException(400, "a firm needs a name")
        if len(name) > 120:
            raise HTTPException(400, "that is too long to be a firm's name")
        with con:
            what = db.add_discovered_company(
                con, {"name": name, "notes": "Added by hand from a recruiter's record."},
                suggest_tier(name, ""))
        row = db.one(con, "SELECT * FROM companies WHERE LOWER(name) = LOWER(?)", (name,))
        return {**(row or {}), "result": what}

    @r.get("/companies/{cid}/postings")
    def company_postings(cid: int) -> dict:
        c = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
        if not c:
            raise HTTPException(404, "no such company")
        if not c["board_type"]:
            return {"configured": False, "jobs": [],
                    "hint": "Set board_type + board_slug from the firm's job-board URL."}
        try:
            return {"configured": True, "jobs": fetch_postings(c["board_type"], c["board_slug"])}
        except Exception as e:      # a dead board must not read as "no openings"
            raise HTTPException(502, f"{c['board_type']} board unreachable: {e}") from e

    @r.get("/llm")
    def llm_status() -> dict:
        """Whether a local model is listening. Never fails — with nothing running
        this answers `configured: false` and every other route is unaffected."""
        return scoring.status()

    @r.post("/companies/{cid}/score")
    def score_company_roles(cid: int) -> dict:
        """A local model's opinion of this firm's open roles, against your materials.

        Labelled as a machine opinion and returned with the inputs it read. It
        never writes to the company: `tier` stays a rule you can read, and a
        number you cannot audit does not get to decide your week.
        """
        c = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
        if not c:
            raise HTTPException(404, "no such company")
        if not c["board_type"]:
            raise HTTPException(400, "no board configured for this firm, so there are no "
                                     "roles to score")
        try:
            jobs = fetch_postings(c["board_type"], c["board_slug"])
        except Exception as e:      # a dead board must not read as "nothing worth scoring"
            raise HTTPException(502, f"{c['board_type']} board unreachable: {e}") from e
        try:
            return {"company": c["name"], **scoring.score_roles(db.get_profile(con), jobs)}
        except scoring.NotConfigured as e:
            raise HTTPException(503, str(e)) from e
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @r.post("/companies/{cid}/board")
    def set_board(cid: int, body: dict = Body(...)) -> dict:
        kind, slug = board_from_url(body.get("url", ""))
        if not kind:
            raise HTTPException(400, "not a Greenhouse, Lever, Ashby or SmartRecruiters URL")
        con.execute("UPDATE companies SET board_type = ?, board_slug = ? WHERE id = ?",
                    (kind, slug, cid))
        con.commit()
        return {"board_type": kind, "board_slug": slug}

    return r
