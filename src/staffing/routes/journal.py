"""`/api/journal`: a page a day of what got done, and your note on it.

Owns: reading one day (the tasks finished, the contacts logged, the jobs
applied, the practice answers, the note), the list of recent days, saving a note, and the streak.
Does not own the screen (`web/js/views/journal.js`).

What was done is never typed twice: it comes from the rows that already say
so (`tasks.done_at`, `interactions.at`, `jobs.applied_at`, `practice.day`), so the journal
cannot disagree with the rest of the app. Only the note is yours to write. A
`system` interaction is the app's own history, not contact you made, and is
left out, as everywhere else.

A day after today is refused: a note for tomorrow is a task, and Today holds
those.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..constants import TASK_KINDS

NOTE_MAX = 20_000
DAYS_LISTED = 60


def _day(raw: str) -> date:
    try:
        d = date.fromisoformat(raw)
    except ValueError as e:
        raise HTTPException(400, "a day is written like 2026-12-18") from e
    if d > date.today():
        raise HTTPException(400, "a day after today has nothing done yet; put it on Today")
    return d


def counts_by_day(con: sqlite3.Connection, since: str) -> dict[str, dict[str, int]]:
    """Per day since `since`: tasks done, contacts logged, jobs applied, a note."""
    out: dict[str, dict[str, int]] = {}

    def add(sql: str, key: str) -> None:
        for r in db.rows(con, sql, (since,)):
            out.setdefault(r["d"], {"done": 0, "logged": 0, "applied": 0, "practised": 0,
                                    "note": 0})[key] = r["n"]

    add("SELECT done_at d, COUNT(*) n FROM tasks WHERE done_at >= ? GROUP BY d", "done")
    add("SELECT substr(at, 1, 10) d, COUNT(*) n FROM interactions "
        "WHERE channel != 'system' AND at >= ? GROUP BY d", "logged")
    add("SELECT applied_at d, COUNT(*) n FROM jobs WHERE applied_at != '' AND applied_at >= ? "
        "GROUP BY d", "applied")
    add("SELECT day d, COUNT(*) n FROM practice WHERE day >= ? GROUP BY d", "practised")
    add("SELECT day d, 1 n FROM journal WHERE note != '' AND day >= ?", "note")
    return out


def streak(active: set[str], today: date) -> int:
    """Days in a row with something done or written, ending today, or ending
    yesterday when today is still empty: a streak does not break at breakfast."""
    d = today if today.isoformat() in active else today - timedelta(days=1)
    n = 0
    while d.isoformat() in active:
        n, d = n + 1, d - timedelta(days=1)
    return n


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/journal")
    def journal_days() -> dict:
        today = date.today()
        since = (today - timedelta(days=DAYS_LISTED)).isoformat()
        by_day = counts_by_day(con, (today - timedelta(days=400)).isoformat())
        days = [{"day": d, **c} for d, c in sorted(by_day.items(), reverse=True) if d >= since]
        return {"today": today.isoformat(), "days": days,
                "streak": streak(set(by_day), today)}

    @r.get("/journal/{day}")
    def journal_day(day: str) -> dict:
        d = _day(day).isoformat()
        kinds = {k: v[0] for k, v in TASK_KINDS.items()}
        done = db.rows(con, """SELECT t.id, t.kind, t.notes, c.id AS company_id, c.name AS company
                               FROM tasks t JOIN companies c ON c.id = t.company_id
                               WHERE t.done_at = ? ORDER BY c.name""", (d,))
        logged = db.rows(con, """SELECT i.id, i.channel, i.direction, i.body,
                                        c.id AS company_id, c.name AS company, p.name AS contact
                                 FROM interactions i
                                 LEFT JOIN companies c ON c.id = i.company_id
                                 LEFT JOIN contacts p ON p.id = i.contact_id
                                 WHERE substr(i.at, 1, 10) = ? AND i.channel != 'system'
                                 ORDER BY i.id""", (d,))
        applied = db.rows(con, """SELECT j.id, j.title, c.name AS company FROM jobs j
                                  LEFT JOIN companies c ON c.id = j.company_id
                                  WHERE j.applied_at = ? ORDER BY j.id""", (d,))
        practised = db.rows(con, "SELECT id, skill, question FROM practice WHERE day = ? "
                                 "ORDER BY id", (d,))
        note = db.one(con, "SELECT note, updated_at FROM journal WHERE day = ?", (d,))
        return {"day": d, "kinds": kinds, "done": done, "logged": logged, "applied": applied,
                "practised": practised,
                "note": note["note"] if note else "",
                "updated_at": note["updated_at"] if note else ""}

    @r.put("/journal/{day}")
    def save_journal(day: str, body: dict = Body(...)) -> dict:
        d = _day(day).isoformat()
        note = body.get("note")
        if not isinstance(note, str):
            raise HTTPException(400, "note must be text")
        if len(note) > NOTE_MAX:
            raise HTTPException(400, f"a day's note is at most {NOTE_MAX:,} characters")
        now = datetime.now().isoformat(timespec="seconds")
        with con:
            con.execute("INSERT INTO journal (day, note, updated_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(day) DO UPDATE SET note = excluded.note, "
                        "updated_at = excluded.updated_at", (d, note.strip(), now))
        return {"day": d, "updated_at": now}

    return r
