"""The log of what actually happened, and the screen that reads it.

A task is what you meant to do. An interaction is what took place. Today's
screen is the difference between the two: what is due, and who has gone silent.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, Body, HTTPException

from .. import db, replyread
from ..constants import FOLLOW_UP_DAYS, TASK_KINDS


def applied_this_week(con: sqlite3.Connection, now: date) -> dict:
    """Applications sent since Monday: Apply tasks finished, and tracked jobs
    first marked applied. A job that came from a role whose Apply task was
    also finished is one application, so it is counted as the task only."""
    monday = (now - timedelta(days=now.weekday())).isoformat()
    tasks = db.one(con, "SELECT COUNT(*) n FROM tasks WHERE kind = 'apply' "
                        "AND done_at >= ?", (monday,))["n"]
    jobs = db.one(con, """SELECT COUNT(*) n FROM jobs j WHERE j.applied_at >= ?
                          AND NOT EXISTS (SELECT 1 FROM role_tasks rt JOIN tasks t
                              ON t.id = rt.task_id WHERE rt.role_id = j.role_id
                              AND t.done_at >= ?)""", (monday, monday))["n"]
    return {"from": monday, "applied": tasks + jobs}


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/interactions")
    def list_interactions(company_id: int | None = None,
                          contact_id: int | None = None) -> list[dict]:
        return db.timeline(con, company_id, contact_id)

    @r.post("/interactions")
    def log_interaction(body: dict = Body(...)) -> dict:
        cid = body.get("company_id")
        if cid is not None and not db.one(con, "SELECT id FROM companies WHERE id = ?", (cid,)):
            raise HTTPException(404, "no such company")
        pid = body.get("contact_id")
        if pid is not None and not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        # A hand-logged row may not claim to be the app's own history: 'system'
        # rows are excluded from the gone-quiet clock, so allowing one here
        # would be a way to silence a firm by accident.
        if body.get("channel") == "system":
            raise HTTPException(400, "'system' is written by the app, not by hand")
        # Logged from a recruiter's record, a touch carried no firm, so the
        # firm stayed "gone quiet" after its recruiter had answered.
        if cid is None and pid is not None:
            cid = (db.one(con, "SELECT company_id FROM contacts WHERE id = ?", (pid,))
                   or {}).get("company_id")
        try:
            iid = db.add_interaction(
                con, cid,
                channel=body.get("channel", ""),
                direction=body.get("direction", ""),
                body=(body.get("body") or "").strip(),
                at=(body.get("at") or "").strip(),
                contact_id=pid,
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        # They replied: the one follow-up is no longer owed. Left open, its
        # draft still said "following up once on my note".
        if body.get("direction") == "in" and cid is not None:
            with con:
                owed = db.rows(con, "SELECT id FROM tasks WHERE company_id = ? AND "
                                    "kind = 'follow_up' AND done_at IS NULL", (cid,))
                for t in owed:
                    con.execute("UPDATE tasks SET done_at = ? WHERE id = ?",
                                (date.today().isoformat(), t["id"]))
                if owed:
                    db.add_interaction(con, cid, "system", "-",
                                       "They replied, so the follow-up was closed",
                                       commit=False)
        return db.one(con, "SELECT * FROM interactions WHERE id = ?", (iid,)) or {}

    @r.post("/replies/read")
    def read_reply(body: dict = Body(...)) -> dict:
        """What a pasted reply says to do next. Writes nothing: the page shows
        the proposal, and logging it and adding the task are its own two calls."""
        text = str(body.get("text") or "")
        if not text.strip():
            raise HTTPException(400, "paste their reply first")
        if len(text) > 20_000:
            raise HTTPException(400, "that is too long to be one reply")
        return replyread.read(text)

    @r.delete("/interactions/{iid}")
    def delete_interaction(iid: int) -> dict:
        if not db.one(con, "SELECT id FROM interactions WHERE id = ?", (iid,)):
            raise HTTPException(404, "no such interaction")
        con.execute("DELETE FROM interactions WHERE id = ?", (iid,))
        con.commit()
        return {"deleted": iid}

    @r.get("/today")
    def today(ahead: int = 3, quiet_days: int = FOLLOW_UP_DAYS) -> dict:
        """What to do now, and who stopped answering.

        The second half is why this screen exists. Overdue work already shows up
        on the queue; a firm you wrote to eleven days ago that never replied
        appears on no list at all, because there is nothing queued against it —
        you did your part.
        """
        now = date.today()
        # No scheduler runs in this app, so the day's keep-in-touch tasks are
        # added when the day is first looked at. It is a write on a read, and
        # the only one: without it a task that depends on time passing would
        # need the app to be told that time passed.
        db.queue_keep_warm(con, now)
        due = db.open_tasks(con, through=now + timedelta(days=ahead))
        overdue = [t for t in due if t["due_date"] < now.isoformat()]
        return {
            "date": now.isoformat(),
            "overdue": overdue,
            "today": [t for t in due if t["due_date"] == now.isoformat()],
            "soon": [t for t in due if t["due_date"] > now.isoformat()],
            "quiet": db.gone_quiet(con, quiet_days),
            "quiet_days": quiet_days,
            "kinds": {k: v[0] for k, v in TASK_KINDS.items()},
            "week": applied_this_week(con, now),
        }

    return r
