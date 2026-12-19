"""Your materials, the resume keyword check, the counts on the header, and the
CSV the tracker exports as.

Four small things that share nothing except being about you rather than about a
company. Kept together so none of them becomes a file of its own.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse

from .. import ats, db, resumefile, scoring, tailor
from ..constants import STATUSES, TIER_LABEL
from ..tiers import tier_counts

# A resume is two pages and a job post is one. Past this it is a mis-paste.
MAX_CHARS = 40_000


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    def _profile() -> dict:
        p = db.get_profile(con)
        return {**p, "resume_text": db.get_resume(con), "gaps": db.profile_gaps(p),
                "checklist": db.profile_checklist(p)}

    @r.get("/profile")
    def read_profile() -> dict:
        return _profile()

    @r.put("/profile")
    def write_profile(body: dict = Body(...)) -> dict:
        if "resume_text" in body:
            text = str(body["resume_text"] or "")
            if len(text) > MAX_CHARS:
                raise HTTPException(400, f"the resume text is over {MAX_CHARS:,} "
                                         "characters; paste the resume alone")
            db.save_resume(con, text)
        db.save_profile(con, body)
        return _profile()

    @r.post("/resume/match")
    def resume_match(body: dict = Body(...)) -> dict:
        """The job post's keywords, each marked found or missing in the saved
        resume text, and the facts the message states. Keeps the post, so it
        can be checked again after the resume changes; changes nothing else."""
        job = str(body.get("job_text") or "")
        resume = db.get_resume(con)
        if not resume.strip():
            raise HTTPException(400, "paste your resume text and save it first")
        if not job.strip():
            raise HTTPException(400, "paste the job post or the recruiter's message first")
        if len(job) > MAX_CHARS:
            raise HTTPException(400, f"that is {len(job):,} characters; paste one job "
                                     f"post at a time, up to {MAX_CHARS:,}")
        db.save_job_post(con, job.strip())
        cid = body.get("company_id")
        if cid is not None:
            if not db.one(con, "SELECT id FROM companies WHERE id = ?", (cid,)):
                raise HTTPException(404, "no such company")
            db.link_post(con, job.strip(), cid)
        return ats.match(resume, job)

    @r.post("/resume/suggest")
    def resume_suggest(body: dict = Body(...)) -> dict:
        """Wording for resume lines that already show a skill the post names,
        from the model on this machine. Writes nothing. With no model it is a
        503 that says so; a model that answers anything but JSON is a 502."""
        job = str(body.get("job_text") or "")
        resume = db.get_resume(con)
        if not resume.strip():
            raise HTTPException(400, "paste your resume text and save it first")
        if not job.strip():
            raise HTTPException(400, "paste the job post or the recruiter's message first")
        if len(job) > MAX_CHARS:
            raise HTTPException(400, f"that is {len(job):,} characters; paste one job "
                                     f"post at a time, up to {MAX_CHARS:,}")
        try:
            return tailor.suggest(resume, job)
        except scoring.NotConfigured as e:
            raise HTTPException(503, str(e)) from e
        except ValueError as e:
            raise HTTPException(502, str(e)) from e

    @r.get("/resume/posts")
    def resume_posts() -> list[dict]:
        return db.job_posts(con)

    @r.get("/resume/posts/{pid}")
    def resume_post(pid: int) -> dict:
        row = db.one(con, "SELECT id, title, text, saved_at FROM job_posts WHERE id = ?", (pid,))
        if not row:
            raise HTTPException(404, "no saved job post with that id")
        return row

    @r.post("/resume/read-file")
    def resume_read_file() -> dict:
        """The text of the file named in Tailored resume. Saves nothing: the
        page shows it in the box, and the check or Save stores it."""
        path = (db.get_profile(con).get("resume_path") or "").strip()
        if not path:
            raise HTTPException(400, "type the file's path in Tailored resume and save first")
        try:
            text = resumefile.read(path)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        if len(text) > MAX_CHARS:
            raise HTTPException(400, f"that file holds {len(text):,} characters; a resume "
                                     f"is under {MAX_CHARS:,}")
        return {"text": text}

    @r.get("/stats")
    def stats() -> dict:
        companies = db.rows(con, "SELECT * FROM companies")
        by_status = {s: 0 for s in STATUSES}
        for c in companies:
            by_status[c["status"]] = by_status.get(c["status"], 0) + 1
        return {
            "companies": len(companies),
            "verified": sum(c["verified"] for c in companies),
            # "in play" is work started, not status changed: a company you queued
            # today is in play even though you have not applied yet
            "in_play": sum(1 for c in companies
                           if c["started_at"] or c["status"] != "Not Started"),
            "tiers": {str(k): v for k, v in tier_counts(companies).items()},
            "tier_labels": {str(k): v for k, v in TIER_LABEL.items()},
            "statuses": by_status,
            # Active only, and the dropped count beside it. Two numbers about
            # recruiters that count different populations, with nothing saying
            # so, is exactly the confusion /insights already had between its
            # 505 and its 511 - one is enough.
            "contacts": db.one(
                con, "SELECT COUNT(*) n FROM contacts WHERE dropped_at = ''")["n"],
            "contacts_dropped": db.one(
                con, "SELECT COUNT(*) n FROM contacts WHERE dropped_at != ''")["n"],
            "open_tasks": db.one(con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NULL")["n"],
            "overdue": db.one(
                con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NULL AND due_date < ?",
                (date.today().isoformat(),))["n"],
            "statuses_allowed": STATUSES,
        }

    @r.get("/export.csv")
    def export_csv() -> StreamingResponse:
        """The guide's seven-column tracker, for the people who want it in Excel."""
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Company", "Category", "Tier", "Recruiter Name", "Date Applied",
                    "Status", "Next Follow-up"])
        for c in db.rows(con, "SELECT * FROM companies WHERE started_at IS NOT NULL "
                              "OR status != 'Not Started' ORDER BY tier, name"):
            # Never a dropped recruiter: this column is what you hand to
            # someone as the human at that firm, and a name you have decided
            # not to work with is worse there than a blank.
            contact = db.one(con, "SELECT name FROM contacts WHERE company_id = ? "
                                  "AND dropped_at = '' ORDER BY id LIMIT 1", (c["id"],))
            applied = db.one(con, "SELECT done_at FROM tasks WHERE company_id = ? AND kind = "
                                  "'apply' AND done_at IS NOT NULL ORDER BY done_at LIMIT 1",
                             (c["id"],))
            nxt = db.one(con, "SELECT due_date FROM tasks WHERE company_id = ? AND done_at IS "
                              "NULL ORDER BY due_date LIMIT 1", (c["id"],))
            w.writerow([c["name"], c["category"], c["tier"], contact["name"] if contact else "",
                        applied["done_at"] if applied else "", c["status"],
                        nxt["due_date"] if nxt else ""])
        buf.seek(0)
        return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition":
                                          'attachment; filename="tracker.csv"'})

    return r
