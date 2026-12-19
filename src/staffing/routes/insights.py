"""The numbers, in one place, and the short list of things asking for you.

Every screen used to carry the counts strip. It was the same seven figures nine
times, above work that needed the vertical space more, and none of them changed
because of what you were looking at. They live here now; the sticky bar keeps
the one figure that is a claim on today.

Nothing here computes anything the rest of the app does not already know. A
number on a dashboard that no other screen can corroborate is the fastest way
to stop trusting all of them.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from fastapi import APIRouter

from .. import crm, db
from ..constants import (
    FIT_NOTICE,
    FIT_NOTICE_SKILLS,
    FOLLOW_UP_DAYS,
    RATE_MIN_FIRMS,
    STATUS_OPEN,
    STATUSES,
    TIER_LABEL,
)
from ..tiers import tier_counts
from .roles import _fit

WEEKS_BACK = 8


def _replies(con: sqlite3.Connection) -> dict:
    """Of the firms you wrote to, how many wrote back: by tier and by channel.

    Counted per FIRM, not per message: three notes to one firm that never
    answers is one firm that did not answer. A firm "replied" when it has an
    `in` row on or after the day of your first note. The channel is the channel
    of that first note. System rows are the app's own and are not contact.

    `enough` is False under RATE_MIN_FIRMS firms written to. A percentage of
    three firms is a coin toss with a decimal point, so the page then shows the
    counts and says so.
    """
    first = db.rows(con, """
        SELECT i.company_id, c.tier, MIN(i.at) AS at,
               (SELECT x.channel FROM interactions x WHERE x.company_id = i.company_id
                AND x.direction = 'out' AND x.channel != 'system'
                ORDER BY x.at, x.id LIMIT 1) AS channel
        FROM interactions i JOIN companies c ON c.id = i.company_id
        WHERE i.direction = 'out' AND i.channel != 'system'
        GROUP BY i.company_id""")
    # One query for every firm, not one each: this runs on every Insights load.
    answered = {x["company_id"] for x in db.rows(con, """
        SELECT DISTINCT i.company_id FROM interactions i
        JOIN (SELECT company_id, MIN(at) AS at FROM interactions
              WHERE direction = 'out' AND channel != 'system' GROUP BY company_id) f
          ON f.company_id = i.company_id
        WHERE i.direction = 'in' AND i.channel != 'system' AND i.at >= f.at""")}

    def table(key: str, label) -> list[dict]:
        out: dict = {}
        for f in first:
            row = out.setdefault(f[key], {"key": str(f[key]), "label": label(f[key]),
                                         "wrote": 0, "replied": 0})
            row["wrote"] += 1
            row["replied"] += f["company_id"] in answered
        return [out[k] for k in sorted(out, key=str)]

    return {"wrote": len(first), "replied": len(answered),
            "enough": len(first) >= RATE_MIN_FIRMS, "min_firms": RATE_MIN_FIRMS,
            "by_tier": table("tier", lambda t: f"Tier {t}: {TIER_LABEL.get(t, '')}"),
            "by_channel": table("channel", lambda c: str(c))}


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/insights")
    def insights() -> dict:
        """Everything the charts draw, already shaped for them.

        Shaped on the server so the front end never has to aggregate — a total
        computed twice in two languages is a total that will disagree with
        itself eventually.
        """
        companies = db.rows(con, "SELECT * FROM companies")
        by_status = {s: 0 for s in STATUSES}
        for c in companies:
            by_status[c["status"]] = by_status.get(c["status"], 0) + 1
        tiers = tier_counts(companies)

        # Finished work, by the week it was finished. Eight weeks because that
        # is long enough to see a habit and short enough to still be about now.
        today = date.today()
        monday = today - timedelta(days=today.weekday())
        weeks = [(monday - timedelta(weeks=i)) for i in range(WEEKS_BACK - 1, -1, -1)]
        done = db.rows(con, """SELECT done_at, kind FROM tasks
                               WHERE done_at IS NOT NULL AND done_at >= ?""",
                       (weeks[0].isoformat(),))
        per_week = {w.isoformat(): 0 for w in weeks}
        for t in done:
            try:
                d = date.fromisoformat(t["done_at"])
            except ValueError:
                continue
            wk = (d - timedelta(days=d.weekday())).isoformat()
            if wk in per_week:
                per_week[wk] += 1

        quiet = db.gone_quiet(con, FOLLOW_UP_DAYS)
        crm_stats = crm.stats()

        # The funnel: the furthest stage each firm in play has EVER been seen in.
        # Not a guess. Every status change writes "A → B" to the firm's history
        # as a `system` row, in the same transaction as the change, so the
        # stages a firm has been in are on record. A firm now at Applied that
        # was once at Interview counts as having reached Interview.
        # Closed is not a rung: a firm can close from anywhere, so it says
        # nothing about how far it got, and what it was before closing does.
        seen: dict[int, set[str]] = {}
        for c in companies:
            if c["started_at"] or c["status"] != STATUSES[0]:
                seen[c["id"]] = {c["status"]}
        for row in db.rows(con, """SELECT company_id, body FROM interactions
                                   WHERE channel = 'system' AND body LIKE '%→%'"""):
            if row["company_id"] in seen:
                seen[row["company_id"]].update(s.strip() for s in row["body"].split("→"))
        furthest = [max((STATUS_OPEN.index(s) for s in stages if s in STATUS_OPEN), default=0)
                    for stages in seen.values()]

        return {
            "companies": len(companies),
            "verified": sum(c["verified"] for c in companies),
            "in_play": sum(1 for c in companies
                           if c["started_at"] or c["status"] != "Not Started"),
            "contacts": db.one(
                con, "SELECT COUNT(*) n FROM contacts WHERE dropped_at = ''")["n"],
            "contacts_dropped": db.one(
                con, "SELECT COUNT(*) n FROM contacts WHERE dropped_at != ''")["n"],
            "open_tasks": db.one(
                con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NULL")["n"],
            "overdue": db.one(
                con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NULL AND due_date < ?",
                (today.isoformat(),))["n"],
            "done_total": db.one(
                con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NOT NULL")["n"],
            "quiet": len(quiet),
            # Charts want name + value, in the order they should be drawn. The
            # front end sorts nothing: the order is a decision, and it is made
            # once, here.
            "tiers": [{"key": str(t), "label": TIER_LABEL[t], "value": tiers.get(t, 0)}
                      for t in (1, 2, 3, 4)],
            "statuses": [{"key": s, "label": s, "value": by_status[s]} for s in STATUSES],
            "replies": _replies(con),
            "funnel": {"in_play": len(seen),
                       "stages": [{"key": s, "label": s,
                                   "value": sum(1 for f in furthest if f >= i)}
                                  for i, s in enumerate(STATUS_OPEN) if i]},
            "weekly": [{"key": w.isoformat(), "label": w.strftime("%d %b"),
                        "value": per_week[w.isoformat()]} for w in weeks],
            "crm": ({"available": True,
                     "people": crm_stats["people"],
                     "workable": crm_stats["workable"],
                     "email_only": crm_stats["email_only"],
                     "suspect": crm_stats["suspect"],
                     "impersonation": crm_stats["impersonation"]}
                    if crm_stats.get("available") else {"available": False}),
        }

    @r.get("/notices")
    def notices() -> dict:
        """The short list of things asking for you, and where to go.

        Only what is already true in the database. No streaks, no nudges, no
        "you have not logged in for 3 days" — a notice you cannot act on is an
        interruption, and one the tool invented is worse.
        """
        today = date.today().isoformat()
        out: list[dict] = []

        def add(severity: str, view: str, title: str, detail: str) -> None:
            out.append({"severity": severity, "view": view,
                        "title": title, "detail": detail})

        overdue = db.rows(con, """SELECT t.*, c.name FROM tasks t
                                  JOIN companies c ON c.id = t.company_id
                                  WHERE t.done_at IS NULL AND t.due_date < ?
                                  ORDER BY t.due_date""", (today,))
        if overdue:
            oldest = overdue[0]
            add("high", "today", f"{len(overdue)} task(s) overdue",
                f"The oldest is {oldest['name']}, due {oldest['due_date']}.")

        quiet = db.gone_quiet(con, FOLLOW_UP_DAYS)
        if quiet:
            add("medium", "today", f"{len(quiet)} firm(s) have gone quiet",
                "You wrote; they did not answer. They are on no other list, "
                "because nothing is queued against them.")

        gaps = db.profile_gaps(db.get_profile(con))
        if gaps:
            add("high", "me", f"{len(gaps)} of your materials are blank",
                "Every outreach draft renders visible [placeholders] until "
                f"these exist: {', '.join(gaps[:4])}"
                + ("…" if len(gaps) > 4 else "."))

        started_nothing = db.rows(con, """SELECT c.name FROM companies c
            WHERE c.started_at IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM tasks t
                              WHERE t.company_id = c.id AND t.done_at IS NOT NULL)""")
        if started_nothing:
            add("medium", "review", f"{len(started_nothing)} firm(s) started, nothing ticked",
                "Never overdue, just old — they appear on no list of open work.")

        # New today and a fit: the one reason to open Roles without being asked.
        resume = db.get_resume(con)
        if resume.strip():
            fresh = db.rows(con, "SELECT id, description FROM roles WHERE open = 1 "
                                 "AND first_seen = ? AND description != ''", (today,))
            fits = [_fit(x["id"], x["description"], resume) for x in fresh]
            good = sum(1 for f in fits if f and f["percent"] >= FIT_NOTICE
                       and f["total"] >= FIT_NOTICE_SKILLS)
            if good:
                add("medium", "roles", f"{good} new role(s) fit your resume",
                    f"First seen today. Each names {FIT_NOTICE_SKILLS} or more skills, and "
                    f"your resume has {FIT_NOTICE}% or more of them. Order Roles by best fit.")

        c = crm.stats()
        if c.get("available") and c.get("impersonation"):
            add("high", "crm", f"{c['impersonation']} address(es) look like impersonation",
                "A well-known brand writing from a consumer mailbox. Treat as a "
                "scam until proven otherwise.")

        rank = {"high": 0, "medium": 1, "low": 2}
        out.sort(key=lambda n: rank.get(n["severity"], 3))
        return {"notices": out, "count": len(out),
                "worst": out[0]["severity"] if out else ""}

    return r
