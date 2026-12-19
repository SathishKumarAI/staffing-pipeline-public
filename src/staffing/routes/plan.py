"""`GET /api/plan`: today's work as time blocks, for Today's "Your day".

Owns: gathering the rows the plan needs (tasks late or due today, the best new
roles, recruiters never written to, the practice questions, your replies) and
checking the two settings. Does not own the order or the clock (`dayplan.py`).

Reads only. Unlike `/api/today` it does not queue keep-in-touch tasks; Today
calls both, and that write stays in one place.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta

from fastapi import APIRouter, HTTPException

from .. import ats, dayplan, db
from ..constants import PLAN_MAX_HOURS, PLAN_ROLES, TASK_KINDS, WEB_DIR
from ..settings import LOWER_WEIGHT, level
from . import connections
from .roles import title_matches

NEW_ROLE_DAYS = 7           # a role first seen within this many days is "new"
ROLES_SCANNED = 200         # newest roles matched against the resume, at most
SKILL_ROLES = 30            # best-fitting roles whose missing skills are counted
QUESTION_SECTIONS = ("first-call", "hiring-manager")
_cache: dict[tuple, tuple[list[dict], list[str]]] = {}


def practice_questions() -> list[str]:
    """The Playbook's interview questions, in file order."""
    book = json.loads((WEB_DIR / "playbook.json").read_text(encoding="utf-8"))
    return [i["q"] for s in book["sections"] if s["id"] in QUESTION_SECTIONS
            for i in s["items"] if i.get("kind") == "qa" and i.get("q")]


def best_roles(con: sqlite3.Connection, today: date) -> tuple[list[dict], list[str]]:
    """The best new roles not yet on your list, and the skills they lack.

    With a resume, ranked like Roles' fit sort (found / (named + 3)); without
    one, newest first and no skills. A title outside the level in Settings is
    left out, and one the level ranks lower counts LOWER_WEIGHT of its fit, so
    with "entry and mid" a mid role comes before a Senior one of the same fit.
    Kept for the day, the resume and the level, because matching 200 posts on
    every Today draw is work that gives the same answer.
    """
    resume = db.get_resume(con)
    newest = db.rows(con, """
        SELECT r.id, r.title, r.description, r.first_seen, r.company_id, c.name AS company
        FROM roles r JOIN companies c ON c.id = r.company_id
        LEFT JOIN role_tasks rt ON rt.role_id = r.id
        WHERE r.open = 1 AND rt.role_id IS NULL AND r.first_seen >= ?
        ORDER BY r.first_seen DESC, r.id DESC LIMIT ?""",
        ((today - timedelta(days=NEW_ROLE_DAYS)).isoformat(), ROLES_SCANNED))
    lv = level(db.get_settings(con)["level"])
    newest = [r for r in newest if not title_matches(r["title"], list(lv["drop"]))]
    lower = lambda r: LOWER_WEIGHT if title_matches(r["title"], list(lv["lower"])) else 1  # noqa: E731
    key = (today, hash(resume), tuple(r["id"] for r in newest), tuple(lv["lower"]))
    if key not in _cache:
        if not resume.strip():
            _cache[key] = (sorted(newest, key=lambda r: -lower(r))[:PLAN_ROLES], [])
        else:
            scored = []
            for r in newest:
                m = ats.match(resume, r["description"] or r["title"])
                if m["total"]:
                    scored.append((lower(r) * m["found"] / (m["total"] + 3), r, m))
            scored.sort(key=lambda x: -x[0])
            best = [{**r, "fit": {"percent": m["percent"]}} for _, r, m in scored[:PLAN_ROLES]]
            _cache.clear()
            _cache[key] = (best, dayplan.missing_skills([m for _, _, m in scored[:SKILL_ROLES]]))
    roles, skills = _cache[key]
    # Read after the cache, so a list imported today shows without a restart.
    return [{**{k: v for k, v in r.items() if k != "description"},
             "opt": bool(db.firm_marks(con, r["company"])["opt"])} for r in roles], skills


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/plan")
    def plan(start: str | None = None, hours: float | None = None) -> dict:
        # Omitted means "as in Settings", so every screen plans the same day.
        # Given, it is checked: hours=0 is still a 400, not "use the default".
        mine = db.get_settings(con)
        start = mine["plan_start"] if start is None else start
        hours = mine["plan_hours"] if hours is None else hours
        try:
            at = dayplan.parse_start(start)
        except ValueError as e:
            raise HTTPException(400, "start is a time like 09:00") from e
        if not 1 <= hours <= PLAN_MAX_HOURS:
            raise HTTPException(400, f"hours must be between 1 and {PLAN_MAX_HOURS}")
        today = date.today()
        tasks = db.open_tasks(con, through=today)
        roles, skills = best_roles(con, today)
        # Active recruiters at a firm you track that you have never written to,
        # tier 1 first. "Written to" is any `out` row naming them.
        reach = db.rows(con, """
            SELECT p.id, p.name, c.name AS company FROM contacts p
            JOIN companies c ON c.id = p.company_id
            WHERE p.dropped_at = '' AND p.name != ''
              AND p.id NOT IN (SELECT contact_id FROM interactions
                               WHERE direction = 'out' AND contact_id IS NOT NULL)
            ORDER BY c.tier, c.name, p.name""")
        replies = [x["at"] for x in db.rows(
            con, "SELECT at FROM interactions WHERE direction = 'in' AND channel != 'system'")]
        kinds = {k: v[0] for k, v in TASK_KINDS.items()}
        items = dayplan.order(tasks, roles, reach, kinds, today.isoformat(),
                              connections.due(con, today))
        practise = dayplan.practice(today, skills, practice_questions())
        out = dayplan.schedule(items, datetime.combine(today, at), hours, practise)
        return {**out, "date": today.isoformat(), "start": f"{at:%H:%M}", "hours": hours,
                "now": f"{datetime.now():%H:%M}", "pattern": dayplan.pattern(replies),
                "skills": skills[:7]}

    return r
