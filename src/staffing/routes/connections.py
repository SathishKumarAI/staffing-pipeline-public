"""`/api/connections`: the people you are building connections with.

Owns: the list, adding one, and changing one (what you learned, the next
follow-up, done). Does not own the screen (`web/js/views/network.js`) or the
follow-up block in Your day (`dayplan.order`, fed by `routes/plan.py`).

Not recruiters: an alumnus, someone from an informational interview, a
referral, someone met at an event. They often work nowhere you track, so they
are their own table and need no firm. A follow-up is a date on the row, and
Your day shows it when it is due.

Every value is checked: `how` is from `HOW`, a date is a date, a link is https
or empty (it becomes a link on the page, and `javascript:` in an href runs in
this app's origin).
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from fastapi import APIRouter, Body, HTTPException

from .. import db

HOW = {"alumni": "Alumni of my school", "informational": "Informational interview",
       "referral": "Referral or introduction", "event": "Career fair or event",
       "linkedin": "LinkedIn", "other": "Something else"}
TEXT_MAX = 4_000


def _clean(body: dict, partial: bool) -> dict:
    out: dict = {}
    for k in ("name", "company", "learned"):
        if k in body:
            v = body[k]
            if not isinstance(v, str) or len(v) > TEXT_MAX:
                raise HTTPException(400, f"{k} must be text, at most {TEXT_MAX:,} characters")
            out[k] = v.strip()
    if not partial and not out.get("name"):
        raise HTTPException(400, "a connection needs a name")
    if "name" in out and not out["name"]:
        raise HTTPException(400, "a connection needs a name")
    if "how" in body:
        if body["how"] not in HOW:
            raise HTTPException(400, f"how must be one of {', '.join(HOW)}")
        out["how"] = body["how"]
    for k in ("met_on", "next_on"):
        if k in body:
            v = body[k] or ""
            try:
                out[k] = date.fromisoformat(v).isoformat() if v else ""
            except (TypeError, ValueError) as e:
                raise HTTPException(400, f"{k} is a date like 2026-12-18, or empty") from e
    if "profile_url" in body:
        v = (body["profile_url"] or "").strip()
        if v and not v.startswith("https://"):
            raise HTTPException(400, "a profile link starts with https://")
        out["profile_url"] = v
    if "done" in body:
        if not isinstance(body["done"], bool):
            raise HTTPException(400, "done must be true or false")
        out["done"] = int(body["done"])
    return out


def due(con: sqlite3.Connection, today: date) -> list[dict]:
    """Follow-ups due today or earlier, oldest first. Read by Your day."""
    return db.rows(con, "SELECT id, name, company, how, next_on FROM connections "
                        "WHERE done = 0 AND next_on != '' AND next_on <= ? "
                        "ORDER BY next_on, name", (today.isoformat(),))


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/connections")
    def list_connections() -> dict:
        today = date.today()
        rows = db.rows(con, "SELECT * FROM connections ORDER BY done, "
                            "next_on = '', next_on, met_on DESC, id DESC")
        return {"connections": rows, "how": HOW, "today": today.isoformat(),
                "due": len(due(con, today)), "open": sum(1 for x in rows if not x["done"])}

    @r.post("/connections")
    def add_connection(body: dict = Body(...)) -> dict:
        v = {"how": "other", "company": "", "profile_url": "", "met_on": "", "next_on": "",
             "learned": "", **_clean(body, partial=False)}
        v.pop("done", None)
        now = datetime.now().isoformat(timespec="seconds")
        with con:
            cur = con.execute(
                "INSERT INTO connections (name, how, company, profile_url, met_on, next_on, "
                "learned, done, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
                (v["name"], v["how"], v["company"], v["profile_url"], v["met_on"],
                 v["next_on"], v["learned"], now))
        return {"id": cur.lastrowid}

    @r.patch("/connections/{cid}")
    def change_connection(cid: int, body: dict = Body(...)) -> dict:
        if not db.one(con, "SELECT 1 FROM connections WHERE id = ?", (cid,)):
            raise HTTPException(404, "no such connection")
        v = _clean(body, partial=True)
        if not v:
            raise HTTPException(400, "nothing to change")
        # Column names come from _clean's fixed keys, never from the request.
        with con:
            con.execute(f"UPDATE connections SET {', '.join(f'{k} = ?' for k in v)} "  # noqa: S608
                        "WHERE id = ?", (*v.values(), cid))
        return {"id": cid, **v}

    return r
