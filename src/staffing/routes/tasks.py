"""Tasks, and the words for the ones that need words written.

The draft hangs off the task rather than the company because the recruiter's
name is on the task.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import PlainTextResponse

from .. import db, outreach
from ..constants import TASK_KINDS, TASK_MAX_DAYS

SNOOZE_MAX_DAYS = 30


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/tasks")
    def list_tasks(open_only: bool = True) -> list[dict]:
        if open_only:
            return db.open_tasks(con)
        return db.rows(con, """SELECT t.*, c.name AS company, c.tier FROM tasks t
                               JOIN companies c ON c.id = t.company_id
                               ORDER BY t.due_date DESC""")

    @r.post("/tasks/{tid}/done")
    def finish_task(tid: int) -> dict:
        t = db.complete_task(con, tid)
        if not t:
            raise HTTPException(404, "no such task")
        return t

    @r.post("/tasks/{tid}/snooze")
    def snooze_task(tid: int, body: dict = Body(...)) -> dict:
        """Put a task off to a named day.

        A list where everything is overdue says nothing: 21 late tasks read the
        same whether you forgot them or decided on Monday to do them next week.
        A snooze is that decision, written down. It moves `due_date` and files
        a `system` row in the firm's history, so the task being late and the
        task being deliberately later are different things on screen and in
        the record.

        The day must be after today and within SNOOZE_MAX_DAYS. A task put off
        for longer than that is a task you have decided not to do, and Done is
        the honest button for it.
        """
        t = db.one(con, "SELECT * FROM tasks WHERE id = ?", (tid,))
        if not t:
            raise HTTPException(404, "no such task")
        if t["done_at"]:
            raise HTTPException(409, "that task is already done")
        try:
            until = date.fromisoformat(str(body.get("until", "")))
        except ValueError as e:
            raise HTTPException(400, "until must be a date, YYYY-MM-DD") from e
        today = date.today()
        if not today < until <= today + timedelta(days=SNOOZE_MAX_DAYS):
            raise HTTPException(400, f"until must be after today and within "
                                     f"{SNOOZE_MAX_DAYS} days")
        label = TASK_KINDS.get(t["kind"], (t["kind"],))[0]
        with con:
            con.execute("UPDATE tasks SET due_date = ? WHERE id = ?", (until.isoformat(), tid))
            db.add_interaction(con, t["company_id"], "system", "-",
                               f"Put off to {until.isoformat()}: {label}", commit=False)
        return db.one(con, "SELECT * FROM tasks WHERE id = ?", (tid,)) or {}

    @r.post("/tasks")
    def create_task(body: dict = Body(...)) -> dict:
        cid = body.get("company_id")
        kind = body.get("kind", "follow_up")
        if kind not in TASK_KINDS:
            raise HTTPException(400, f"kind must be one of {sorted(TASK_KINDS)}")
        if not db.one(con, "SELECT id FROM companies WHERE id = ?", (cid,)):
            raise HTTPException(404, "no such company")
        due = None
        if body.get("due"):
            # A day you chose: a call on Thursday, an interview on the 19th.
            # Refused outside today..120 days, never moved to fit.
            try:
                due = date.fromisoformat(str(body["due"]))
            except ValueError as e:
                raise HTTPException(400, "due must be a date, year-month-day") from e
            if not 0 <= (due - date.today()).days <= TASK_MAX_DAYS:
                raise HTTPException(400, f"due must be from today to {TASK_MAX_DAYS} days out")
        pid = body.get("contact_id")
        if pid is not None:
            who = db.one(con, "SELECT company_id FROM contacts WHERE id = ?", (pid,))
            if not who:
                raise HTTPException(404, "no such contact")
            # A task for firm A that names a recruiter at firm B drafts to the
            # wrong person and logs the touch on the wrong firm.
            if who["company_id"] != cid:
                raise HTTPException(400, "that contact is not at this firm")
        tid = db.add_task(con, cid, kind, due=due, contact_id=pid,
                          notes=str(body.get("notes") or "").strip())
        con.commit()
        return db.one(con, "SELECT * FROM tasks WHERE id = ?", (tid,)) or {}

    @r.get("/tasks.ics", response_class=PlainTextResponse)
    def tasks_calendar() -> PlainTextResponse:
        """The dated tasks as a calendar file: one all-day event each.

        Only the kinds that are an appointment or a promise with a day. An
        "apply" task is not a calendar event. It is a file you open, not a feed:
        nothing here is reachable from outside this machine.
        """
        kinds = ("call", "check_in", "interview", "thank_you")
        marks = ", ".join("?" for _ in kinds)
        rows = db.rows(con, f"""SELECT t.id, t.kind, t.due_date, t.notes, c.name  -- noqa: S608
                                FROM tasks t JOIN companies c ON c.id = t.company_id
                                WHERE t.done_at IS NULL AND t.kind IN ({marks})
                                ORDER BY t.due_date""", kinds)

        def esc(text: str) -> str:
            # Every control character becomes a space, CR included: a note
            # holding "\rEND:VEVENT" closed the event in a parser that splits
            # on a bare CR.
            flat = "".join(ch if ch >= " " else " " for ch in text)
            return flat.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")

        def fold(line: str) -> str:
            """RFC 5545: a line is at most 75 octets; a longer one continues on
            the next line after one space. Cut on characters, counted in bytes."""
            parts, cur = [], ""
            for ch in line:
                if len((cur + ch).encode("utf-8")) > (75 if not parts else 74):
                    parts.append(cur)
                    cur = ""
                cur += ch
            return "\r\n ".join([*parts, cur])

        out = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//staffing-pipeline//tasks//EN"]
        for t in rows:
            day = date.fromisoformat(t["due_date"])
            out += ["BEGIN:VEVENT", f"UID:task-{t['id']}@staffing-pipeline",
                    f"DTSTAMP:{date.today():%Y%m%d}T000000Z",
                    f"DTSTART;VALUE=DATE:{day:%Y%m%d}",
                    f"DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}",
                    f"SUMMARY:{esc(TASK_KINDS[t['kind']][0])}: {esc(t['name'])}",
                    f"DESCRIPTION:{esc(t['notes'] or '')}", "END:VEVENT"]
        out.append("END:VCALENDAR")
        return PlainTextResponse("\r\n".join(fold(x) for x in out) + "\r\n",
                                 media_type="text/calendar",
                                 headers={"Content-Disposition":
                                          'attachment; filename="staffing-tasks.ics"'})

    @r.get("/tasks/{tid}/draft")
    def task_draft(tid: int, kind: str = "message") -> dict:
        """The words for this task, filled from your materials and its tier.

        Attached to the task rather than the company because the recruiter's name
        is on the task — a draft that opens "Hi there" when you already captured
        them is the draft you rewrite by hand every time.
        """
        t = db.one(con, """SELECT t.*, p.name AS contact_name FROM tasks t
                           LEFT JOIN contacts p ON p.id = t.contact_id
                           WHERE t.id = ?""", (tid,))
        if not t:
            raise HTTPException(404, "no such task")
        company = db.one(con, "SELECT * FROM companies WHERE id = ?", (t["company_id"],))
        if not t["contact_name"]:
            # A task made by "Start this firm" names nobody. When the firm has
            # exactly one active recruiter, that is who the message is for;
            # with two or more the app cannot know, and "Hi there" is honest.
            people = db.rows(con, "SELECT name FROM contacts WHERE company_id = ? "
                                  "AND dropped_at = '' AND name != ''", (t["company_id"],))
            if len(people) == 1:
                t["contact_name"] = people[0]["name"]
        try:
            d = outreach.draft(kind, db.get_profile(con), company or {},
                               {"name": t["contact_name"]} if t["contact_name"] else None)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        # Pinned research rides alongside the draft, never inside it. The panel
        # shows the headline and its link as a suggested opening and you write
        # the line — a model-written "I saw you just raised a Series B" is a fact
        # you did not read, sent to the people who would know.
        return {**d, "company": (company or {}).get("name", ""),
                "contact": t["contact_name"] or "",
                "pinned": db.research_items(con, company_id=t["company_id"], pinned_only=True)}

    return r
