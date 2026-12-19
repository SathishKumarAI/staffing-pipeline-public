"""The jobs you are going for: one record for each, with its interview rounds.

Owns: tracking a job, moving it between stages, the resume that went, your
notes, and each interview round.
Does not own: the open roles read from job boards (`routes/roles.py`, a cache
of what the boards publish), or where a staffing firm sent you
(`routes/submissions.py`).

Why it exists: a task hangs on a firm, so two roles at one firm were one
"Apply" line, and an interview had nowhere to keep who you met and what they
asked. A job is the thing you prepare for; this is its record.

A job is never deleted. Closing it is a stage, so "I already looked at this
one" survives, the same reason a dropped recruiter is kept.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..constants import JOB_STAGES, ROUND_KINDS, STATUSES

MAX_TEXT = 20_000        # a job description; past this it is not one
EDITABLE = ("title", "url", "description", "resume", "notes")


def _clean(value: object, limit: int = 300) -> str:
    return " ".join(str(value or "").split())[:limit]


def _url(value: object) -> str:
    """The link becomes an `href`, so only https is kept. Anything else is a
    400 and not a blank: a link silently dropped reads as "it had none"."""
    url = str(value or "").strip()
    if url and not url.lower().startswith("https://"):
        raise HTTPException(400, "the link must start with https://")
    return url[:1000]


def _day(value: object) -> str:
    day = str(value or date.today().isoformat())
    try:
        date.fromisoformat(day)
    except ValueError as e:
        raise HTTPException(400, "the day must be a date, year-month-day") from e
    return day


def _firm_forward(con: sqlite3.Connection, cid: int, to: str) -> None:
    """The firm's stage follows the work, forward only, with the same
    `A → B` row a hand move writes: the funnel reads it."""
    firm = db.one(con, "SELECT status FROM companies WHERE id = ?", (cid,))
    if firm and firm["status"] != "Closed" \
            and STATUSES.index(firm["status"]) < STATUSES.index(to):
        con.execute("UPDATE companies SET status = ? WHERE id = ?", (to, cid))
        db.add_interaction(con, cid, "system", "-", f"{firm['status']} → {to}", commit=False)


def jobs_of(con: sqlite3.Connection, where: str = "", args: tuple = ()) -> list[dict]:
    found = db.rows(con, "SELECT j.*, c.name AS company FROM jobs j "   # noqa: S608
                         "JOIN companies c ON c.id = j.company_id "
                         f"{where} ORDER BY j.saved_at DESC, j.id DESC", args)
    rounds = db.rows(con, "SELECT * FROM job_rounds ORDER BY day, id")
    for j in found:
        j["rounds"] = [r for r in rounds if r["job_id"] == j["id"]]
    return found


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    def job_or_404(jid: int) -> dict:
        found = jobs_of(con, "WHERE j.id = ?", (jid,))
        if not found:
            raise HTTPException(404, "no such job")
        return found[0]

    @r.get("/jobs")
    def list_jobs() -> dict:
        return {"jobs": jobs_of(con), "stages": list(JOB_STAGES), "round_kinds": ROUND_KINDS,
                "today": date.today().isoformat()}

    @r.post("/jobs")
    def add_job(body: dict = Body(...)) -> dict:
        """Track one job. From a kept role (`role_id`), or typed: a firm on
        your list, a title, and the link and description if you have them."""
        role = None
        if body.get("role_id") is not None:
            role = db.one(con, "SELECT id, company_id, title, url, description FROM roles "
                               "WHERE id = ?", (body["role_id"],))
            if not role:
                raise HTTPException(404, "no such role")
            if db.one(con, "SELECT 1 FROM jobs WHERE role_id = ?", (role["id"],)):
                raise HTTPException(409, "this role is already in your applications")
        cid = role["company_id"] if role else body.get("company_id")
        if not db.one(con, "SELECT id FROM companies WHERE id = ?", (cid,)):
            raise HTTPException(404, "no such company: add the firm first")
        title = role["title"] if role else _clean(body.get("title"))
        if not title:
            raise HTTPException(400, "a job needs a title")
        url = _url(role["url"] if role else body.get("url"))
        text = str((role["description"] if role else body.get("description")) or "").strip()
        if len(text) > MAX_TEXT:
            raise HTTPException(400, f"that description is {len(text):,} characters; "
                                     f"one job post is under {MAX_TEXT:,}")
        if db.one(con, "SELECT 1 FROM jobs WHERE company_id = ? AND LOWER(title) = LOWER(?) "
                       "AND url = ? AND stage != 'closed'", (cid, title, url)):
            raise HTTPException(409, "that job is already in your applications")
        today = date.today().isoformat()
        with con:
            cur = con.execute(
                "INSERT INTO jobs (company_id, role_id, title, url, description, saved_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, role["id"] if role else None, title, url, text, today))
            # A tracked job is work started on the firm.
            con.execute("UPDATE companies SET started_at = COALESCE(started_at, ?) WHERE id = ?",
                        (today, cid))
            db.add_interaction(con, cid, "system", "-", f"Tracking a job: {title}", commit=False)
        return job_or_404(cur.lastrowid)

    @r.patch("/jobs/{jid}")
    def update_job(jid: int, body: dict = Body(...)) -> dict:
        job = job_or_404(jid)
        fields: dict[str, str] = {}
        for k in EDITABLE:
            if k in body:
                long = k in ("description", "notes")
                fields[k] = (_url(body[k]) if k == "url"
                             else str(body[k] or "").strip()[:MAX_TEXT] if long
                             else _clean(body[k]))
        if "title" in fields and not fields["title"]:
            raise HTTPException(400, "a job needs a title")
        stage = body.get("stage")
        if stage is not None and stage not in JOB_STAGES:
            raise HTTPException(400, f"stage must be one of {', '.join(JOB_STAGES)}")
        if stage is None and not fields:
            raise HTTPException(400, f"nothing to change; one of stage, {', '.join(EDITABLE)}")
        with con:
            if fields:
                con.execute(f"UPDATE jobs SET {', '.join(f'{k} = ?' for k in fields)} "   # noqa: S608
                            "WHERE id = ?", (*fields.values(), jid))
            if stage is not None and stage != job["stage"]:
                con.execute("UPDATE jobs SET stage = ? WHERE id = ?", (stage, jid))
                db.add_interaction(con, job["company_id"], "system", "-",
                                   f"{job['title']}: {job['stage']} to {stage}", commit=False)
                # The day you applied is written once: moving back and forward
                # again must not make an old application look like this week's.
                if stage == "applied" and not job["applied_at"]:
                    con.execute("UPDATE jobs SET applied_at = ? WHERE id = ?",
                                (date.today().isoformat(), jid))
                forward = {"applied": "Applied", "interviewing": "Interview",
                           "offer": "Offer"}.get(stage)
                if forward:
                    _firm_forward(con, job["company_id"], forward)
        return job_or_404(jid)

    @r.post("/jobs/{jid}/rounds")
    def add_round(jid: int, body: dict = Body(...)) -> dict:
        """One interview round: the day, what kind, who you meet. A round on a
        job that was not yet at interviews moves it there."""
        job = job_or_404(jid)
        kind = body.get("kind")
        if kind not in ROUND_KINDS:
            raise HTTPException(400, f"kind must be one of {', '.join(ROUND_KINDS)}")
        day = _day(body.get("day"))
        with con:
            con.execute("INSERT INTO job_rounds (job_id, day, kind, who, notes) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (jid, day, kind, _clean(body.get("who")),
                         str(body.get("notes") or "").strip()[:MAX_TEXT]))
            db.add_interaction(con, job["company_id"], "system", "-",
                               f"{job['title']}: {ROUND_KINDS[kind].lower()} on {day}",
                               commit=False)
            if JOB_STAGES.index(job["stage"]) < JOB_STAGES.index("interviewing"):
                con.execute("UPDATE jobs SET stage = 'interviewing' WHERE id = ?", (jid,))
                _firm_forward(con, job["company_id"], "Interview")
        return job_or_404(jid)

    @r.patch("/rounds/{rid}")
    def update_round(rid: int, body: dict = Body(...)) -> dict:
        """What you write down after it: who it was, and what they asked."""
        row = db.one(con, "SELECT * FROM job_rounds WHERE id = ?", (rid,))
        if not row:
            raise HTTPException(404, "no such round")
        fields: dict[str, str] = {}
        if "notes" in body:
            fields["notes"] = str(body["notes"] or "").strip()[:MAX_TEXT]
        if "who" in body:
            fields["who"] = _clean(body["who"])
        if "day" in body:
            fields["day"] = _day(body["day"])
        if not fields:
            raise HTTPException(400, "nothing to change; one of notes, who, day")
        with con:
            con.execute(f"UPDATE job_rounds SET {', '.join(f'{k} = ?' for k in fields)} "   # noqa: S608
                        "WHERE id = ?", (*fields.values(), rid))
        return job_or_404(row["job_id"])

    return r
