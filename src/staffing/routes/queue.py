"""This week's work: what is due, what to start, and Friday's review.

Owns the two questions that are about the week rather than about one record —
"what should I pick up" and "what quietly stopped moving".
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..constants import TASK_KINDS, WEEKLY_TARGET
from ..tiers import is_excluded, weekly_picks


def _counted(con: sqlite3.Connection, excluded: list[dict]) -> list[dict]:
    """The SQL counts a whole category. An exclusion that is one word covers
    every category holding that word, so its two counts are made here, with
    the same rule the week uses."""
    words = [e for e in excluded if " " not in e["category"].strip()]
    if words:
        firms = db.rows(con, "SELECT category, started_at, status FROM companies")
        for e in words:
            hit = [c for c in firms
                   if is_excluded(c["category"] or "", {e["category"].strip().lower()})]
            e["companies"] = len(hit)
            e["in_play"] = sum(1 for c in hit
                               if c["started_at"] or c["status"] != "Not Started")
    return excluded


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/queue")
    def queue(n: int = WEEKLY_TARGET, tier: int | None = None) -> dict:
        """This week: what is already due, plus fresh companies to start.

        `tier` narrows both lists. It filters the picks *after* weighting rather
        than before, so asking for tier 1 shows the tier 1 companies this week
        would have suggested — not a fresh week of nothing but tier 1, which is
        the mix the whole thing exists to stop you from working.
        """
        due = db.open_tasks(con, through=date.today() + timedelta(days=7))
        excluded = _counted(con, db.excluded_categories(con))
        # `named` counts ACTIVE recruiters only, like every other recruiter
        # count: a dropped one is not somebody outreach can go to.
        picks = weekly_picks(db.rows(con, """
            SELECT c.*, (SELECT COUNT(*) FROM contacts p
                          WHERE p.company_id = c.id AND COALESCE(p.dropped_at, '') = '')
                        AS named
            FROM companies c"""), n, excluded={e["category"] for e in excluded})
        if tier:
            due = [t for t in due if t["tier"] == tier]
            picks = [c for c in picks if c["tier"] == tier]
        return {
            "due": due,
            "overdue": [t for t in due if t["due_date"] < date.today().isoformat()],
            "suggested": picks,
            # Shown on the week itself, not buried in a settings screen: a
            # category you excluded in March is a decision that keeps being made
            # every week, so it has to stay visible where it takes effect.
            "excluded": excluded,
            "kinds": {k: v[0] for k, v in TASK_KINDS.items()},
        }

    @r.get("/review")
    def review(days: int = 7) -> dict:
        """The Friday question: what moved, and what is quietly stuck.

        Stuck is the half worth having. A pipeline does not fail loudly — it
        fails by a company sitting "started" for three weeks with nothing ticked,
        which no list of open tasks makes obvious because the task is not overdue
        yet, it is just old.
        """
        since = (date.today() - timedelta(days=days)).isoformat()
        today = date.today().isoformat()
        moved = {
            "tasks_done": db.rows(con, """SELECT t.*, c.name AS company, c.tier FROM tasks t
                                          JOIN companies c ON c.id = t.company_id
                                          WHERE t.done_at >= ? ORDER BY t.done_at""", (since,)),
            "companies_started": db.rows(
                con, "SELECT * FROM companies WHERE started_at >= ? ORDER BY started_at", (since,)),
            "contacts_added": db.rows(
                con, """SELECT p.*, c.name AS company_name FROM contacts p
                        LEFT JOIN companies c ON c.id = p.company_id
                        WHERE p.created_at >= ? ORDER BY p.created_at""", (since,)),
        }
        stuck = {
            "overdue": db.rows(con, """SELECT t.*, c.name AS company, c.tier,
                                              julianday(?) - julianday(t.due_date) AS days_late
                                       FROM tasks t JOIN companies c ON c.id = t.company_id
                                       WHERE t.done_at IS NULL AND t.due_date < ?
                                       ORDER BY t.due_date""", (today, today)),
            # started, and not one of its three tasks ever ticked
            "never_touched": db.rows(con, """SELECT c.*, julianday(?) - julianday(c.started_at)
                                                    AS days_open
                                             FROM companies c
                                             WHERE c.started_at IS NOT NULL
                                               AND NOT EXISTS (SELECT 1 FROM tasks t
                                                               WHERE t.company_id = c.id
                                                                 AND t.done_at IS NOT NULL)
                                               AND julianday(?) - julianday(c.started_at) >= ?
                                             ORDER BY c.started_at""", (today, today, days)),
            # you applied but never found a human — the guide's whole point
            # A DROPPED recruiter does not count as a human here. If the only
            # person you had at a firm is someone you decided not to work with,
            # that firm is back to having nobody - and this list is the one
            # place that would otherwise go on quietly saying it is covered.
            "no_recruiter": db.rows(con, """SELECT c.* FROM companies c
                                            WHERE c.started_at IS NOT NULL
                                              AND NOT EXISTS (SELECT 1 FROM contacts p
                                                              WHERE p.company_id = c.id
                                                                AND p.dropped_at = '')
                                            ORDER BY c.tier, c.name"""),
        }
        return {"days": days, "since": since,
                "moved": moved, "stuck": stuck,
                "kinds": {k: v[0] for k, v in TASK_KINDS.items()}}

    @r.get("/exclusions")
    def list_exclusions() -> list[dict]:
        return _counted(con, db.excluded_categories(con))

    @r.post("/exclusions")
    def add_exclusion(body: dict = Body(...)) -> dict:
        """Stop suggesting a whole category.

        It filters the week; it does not edit a single company row. That is what
        makes it reversible: restoring gives you back the tier, priority, status
        and notes you had, because they were never touched. Work already started
        in that category stays exactly where it is — an exclusion decides what
        you pick up next, never what you have already picked up.
        """
        category = (body.get("category") or "").strip()
        if not category:
            raise HTTPException(400, "which category?")
        return db.exclude_category(con, category, (body.get("reason") or "").strip())

    @r.delete("/exclusions/{category:path}")
    def drop_exclusion(category: str) -> dict:
        if not db.restore_category(con, category):
            raise HTTPException(404, "that category is not excluded")
        return {"restored": category}

    @r.post("/queue/start")
    def start_companies(body: dict = Body(...)) -> dict:
        """Commit companies to this week: each gets research → apply → outreach."""
        ids = body.get("company_ids") or []
        made = 0
        # One transaction: a company must never end up "started" with only two of
        # its three tasks, which reads as work already done.
        with con:
            for cid in ids:
                if not db.one(con, "SELECT id FROM companies WHERE id = ?", (cid,)):
                    continue
                for kind in ("research", "apply", "outreach"):
                    db.add_task(con, cid, kind)
                    made += 1
                con.execute(
                    "UPDATE companies SET started_at = COALESCE(started_at, ?) WHERE id = ?",
                    (date.today().isoformat(), cid))
        return {"started": len(ids), "tasks_created": made}

    return r
