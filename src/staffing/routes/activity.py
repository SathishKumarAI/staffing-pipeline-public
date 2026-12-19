"""Reading the activity log. Writing it is `activity.record`, called by `api.py`."""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException

from .. import db
from ..activity import LEVELS


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/activity")
    def activity(level: str = "", area: str = "", q: str = "", limit: int = 200) -> dict:
        """Newest first. `level` and `area` narrow it; `q` looks in the sentence
        and the path. The counts are for the whole log, so the filter buttons
        can say how many each would show."""
        if level and level not in LEVELS:
            raise HTTPException(400, f"unknown level {level!r}; one of {', '.join(LEVELS)}")
        if not 1 <= limit <= 1000:
            raise HTTPException(400, "limit must be between 1 and 1000")
        where, args = ["1 = 1"], []
        if level:
            where.append("level = ?")
            args.append(level)
        if area:
            where.append("area = ?")
            args.append(area)
        if q.strip():
            where.append("(LOWER(what) LIKE ? OR LOWER(path) LIKE ?)")
            args += [f"%{q.strip().lower()}%"] * 2
        clause = " AND ".join(where)       # built from the fixed strings above only
        rows = db.rows(con, f"SELECT * FROM activity WHERE {clause} "    # noqa: S608
                            f"ORDER BY id DESC LIMIT ?", (*args, limit))
        total = db.one(con, f"SELECT COUNT(*) n FROM activity WHERE {clause}",  # noqa: S608
                       tuple(args))["n"]
        return {
            "rows": rows, "total": total,
            "levels": {x["level"]: x["n"] for x in db.rows(
                con, "SELECT level, COUNT(*) n FROM activity GROUP BY level")},
            "areas": [x["area"] for x in db.rows(
                con, "SELECT area FROM activity GROUP BY area ORDER BY area")],
        }

    return r
