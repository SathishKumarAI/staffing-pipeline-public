"""The two routes that act on the whole list at once: re-import, re-tier.

Separate from `companies.py` because they are the spreadsheet's routes, not the
list's. Both are all-or-nothing and both can rewrite 200 rows, which is a
different kind of care from editing one.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..constants import BACKUPS_KEPT, DEFAULT_FIELD, FIELDS
from ..tiers import suggest_tier


def router(con: sqlite3.Connection, db_path: Path | str) -> APIRouter:
    """`db_path` is here because a re-import backs the file up first, and a
    connection cannot tell you which file it is attached to in a way worth
    trusting."""
    r = APIRouter(prefix="/api")

    @r.post("/import")
    def import_workbook(body: dict = Body(...)) -> dict:
        from ..importer import read_companies

        path = body.get("path")
        if not path or not Path(path).exists():
            raise HTTPException(400, f"no workbook at {path!r}")
        # An unknown field matches no category, so every firm would silently
        # land in tier 3 — 200 wrong tiers, reported as a clean import.
        if body.get("field", DEFAULT_FIELD) not in FIELDS:
            raise HTTPException(400, f"field must be one of {sorted(FIELDS)}")
        # Parse first, then back up, then write: a workbook that turns out to be
        # unreadable must not have cost a backup slot or half an import.
        rows_in = read_companies(path, body.get("field", DEFAULT_FIELD))
        saved = db.backup(db_path)
        with con:                   # all 200 rows land, or none of them do
            for c in rows_in:
                db.upsert_company(con, c)
        return {"imported": len(rows_in),
                "total": db.one(con, "SELECT COUNT(*) n FROM companies")["n"],
                "backup": str(saved) if saved else None}

    @r.post("/backup")
    def backup_now() -> dict:
        """A copy of the database, now, in `backups/` beside it. The same copy
        a re-import takes first, made on request. The oldest are removed past
        the number kept, as they always were."""
        saved = db.backup(db_path)
        if not saved:
            raise HTTPException(409, "there is nothing to back up yet")
        return {"file": str(saved), "folder": str(saved.parent), "kept": BACKUPS_KEPT}

    @r.post("/retier")
    def retier(body: dict = Body(...)) -> dict:
        """Re-suggest tiers for a different field, leaving your overrides alone."""
        field = body.get("field", DEFAULT_FIELD)
        if field not in FIELDS:
            raise HTTPException(400, f"field must be one of {sorted(FIELDS)}")
        changed = 0
        with con:               # a half-retiered list is a list you cannot trust
            for c in db.rows(con, "SELECT * FROM companies WHERE tier_locked = 0"):
                t = suggest_tier(c["name"], c["category"], field)
                if t != c["tier"]:
                    con.execute("UPDATE companies SET tier = ? WHERE id = ?", (t, c["id"]))
                    changed += 1
        return {"field": field, "retiered": changed}

    return r
