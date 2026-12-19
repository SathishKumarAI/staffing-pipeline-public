"""`/api/strategy`: this week against its targets, and the plan built from your answers.

Owns: counting this week (applications, recruiters written to, connections
made or followed up, practice answers, journal days) and the strategy lines
that follow from your settings. Does not own any of the counts' sources: it
reads tasks, jobs, interactions, connections, practice and journal, the same
rows the other screens show, so the numbers agree with them.

The targets are the applications goal you set, and `WEEK_TARGETS` for the
rest: the app's own suggestion, said as such on the page. With no goal the
applications row shows a count and no target.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter

from .. import db, settings, studentstatus
from ..constants import WEEK_TARGETS
from .interactions import applied_this_week

# The order Your day works in, in words. dayplan.order is the rule; this is it
# said once for a person to read.
DAILY_ORDER = [
    "Interviews and calls first: someone else's time is attached.",
    "Then the replies you owe, and follow-ups due with your connections.",
    "Then the best new roles from the boards: a posting is freshest in its first days.",
    "Then each firm's steps in order: research, then apply, then write to the recruiter.",
    "Then recruiters on file you have never written to.",
    "Every day ends with practice: one skill and one interview question.",
]


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/strategy")
    def strategy() -> dict:
        today = date.today()
        monday = (today - timedelta(days=today.weekday())).isoformat()
        s = db.get_settings(con)
        n = lambda sql: db.one(con, sql, (monday,))["n"]  # noqa: E731
        week = [
            {"key": "applications", "label": "Applications sent",
             "n": applied_this_week(con, today)["applied"], "target": s["week_goal"] or None,
             "where": "today"},
            {"key": "recruiters", "label": "Messages to recruiters",
             "n": n("SELECT COUNT(*) n FROM interactions WHERE direction = 'out' "
                    "AND channel != 'system' AND at >= ?"),
             "target": WEEK_TARGETS["recruiters"], "where": "contacts"},
            # Met this week, or added this week when no meeting day was given.
            {"key": "connections", "label": "New connections",
             "n": db.one(con, "SELECT COUNT(*) n FROM connections WHERE met_on >= ? "
                              "OR (met_on = '' AND substr(created_at, 1, 10) >= ?)",
                         (monday, monday))["n"],
             "target": WEEK_TARGETS["connections"], "where": "network"},
            {"key": "practice", "label": "Practice answers",
             "n": n("SELECT COUNT(*) n FROM practice WHERE day >= ?"),
             "target": WEEK_TARGETS["practice"], "where": "practice"},
            {"key": "journal", "label": "Days written in the Journal",
             "n": n("SELECT COUNT(*) n FROM journal WHERE note != '' AND day >= ?"),
             "target": WEEK_TARGETS["journal"], "where": "journal"},
        ]
        lv = settings.LEVELS.get(s["level"], settings.LEVELS["entry_mid"])
        plan = [f"You apply for {lv['label'].lower()} roles. A board read never keeps a title "
                f"above that"
                + (f" ({', '.join(lv['drop'][:4])} and the like)" if lv["drop"] else "")
                + (f", and Your day ranks {', '.join(lv['lower'][:3])} roles lower."
                   if lv["lower"] else ".")]
        if s["week_goal"]:
            plan.append(f"Your goal is {s['week_goal']} applications a week: about "
                        f"{-(-s['week_goal'] // 5)} each working day.")
        else:
            plan.append("Set a weekly applications goal in Your answers, so this page can "
                        "measure the week against it.")
        student = s["visa"] in studentstatus.STUDENT
        if student:
            k = studentstatus.key_dates(s, today)
            plan.append("You are on " + settings.VISAS[s["visa"]]
                        + (f": {k['left']} of {k['limit']} unemployment days left."
                           if k["limit"] else ".")
                        + " Ask every employer early whether they sponsor, and keep Status "
                          "up to date.")
        sections = [("reach", "Find the recruiter and write to them"),
                    ("network", "Make connections"),
                    ("first-call", "The recruiter's first call"),
                    ("hiring-manager", "The hiring manager interview"),
                    ("negotiation", "Negotiating rate and offer")]
        return {"from": monday, "week": week, "plan": plan, "order": DAILY_ORDER,
                "student": student, "read": [{"id": i, "title": t} for i, t in sections]}

    return r
