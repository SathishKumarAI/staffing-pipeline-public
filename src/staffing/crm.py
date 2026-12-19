"""The imported recruiter CRM: reading it, never writing it.

`scripts/crm_ingest.py` resolves the pasted exports into one row per person and
writes `~/.staffing-pipeline/crm-import.db`. This module is the only thing that
reads it, and it opens the file **read-only**.

Three reasons it is a separate database rather than more rows in `pipeline.db`:

- **Scale.** 7,470 people, of whom 6,800 are a bare email address with no name.
  Poured into `contacts` they would bury the recruiters you actually captured,
  and `weekly_picks` would be choosing between them.
- **Provenance.** Every field here records which file it came from, and some
  are marked `derived:email-domain`. `contacts` has no such column and should
  not grow one for data that arrived by a different door.
- **It is rebuildable.** Delete it and run the script again. `pipeline.db` is
  the opposite: it holds the week of triage that cannot be regenerated.

Absent is a normal state. Every function here answers with `available: False`
and the command that builds it, the same way `/api/llm` answers when no model
is listening — a screen that says "nothing here" and a screen that says "you
have not built this yet" must never render the same.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .constants import CRM_DB_PATH


def build_hint() -> str:
    """Read at call time, like the path itself — see `_path`."""
    return f"python scripts/crm_ingest.py --src docs/logs_dirs --out {CRM_DB_PATH}"


def _path(path: Path | str | None) -> Path:
    """Resolve the database location when asked, never at import.

    `def stats(path=CRM_DB_PATH)` freezes the value into the function object the
    moment the module is imported, so anything that later changes
    `crm.CRM_DB_PATH` — a test, or a future --crm-db flag — is silently ignored.
    Same family as the re-export trap in CLAUDE.md: patch the name where it is
    READ, and make sure the code reads it somewhere that can be patched.
    """
    from . import demo

    if path is None and demo.on():      # the demo has no import; never read the owner's
        return Path(CRM_DB_PATH).with_name("no-crm-in-the-demo.db")
    return Path(path) if path is not None else Path(CRM_DB_PATH)

# What the screen can sort by. An allow-list, not the raw parameter: the value
# is interpolated into SQL because SQLite will not bind an ORDER BY column.
SORTS = {
    "completeness": "completeness DESC, sightings_n DESC, name",
    "name": "name = '' , name",
    "company": "company = '' , company, name",
    "posts": "sightings_n DESC, completeness DESC",
    "rows": "rows_merged DESC, completeness DESC",
}


def _connect(path: Path | str | None = None) -> sqlite3.Connection | None:
    path = _path(path)
    if not path.is_file():
        return None
    # mode=ro, not just "do not write": this file is one command away from
    # being rebuilt, and a half-written row from here would be silent.
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def _rows(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def stats(path: Path | str | None = None) -> dict[str, Any]:
    """The counts the screen leads with, plus why a record is or is not usable."""
    con = _connect(path)
    if con is None:
        return {"available": False, "hint": build_hint(), "path": str(_path(path))}
    with con:
        n = con.execute("SELECT COUNT(*) FROM people").fetchone()[0]
        one = lambda w: con.execute(f"SELECT COUNT(*) FROM people WHERE {w}").fetchone()[0]  # noqa: E731
        out = {
            "available": True,
            "people": n,
            "rows_read": con.execute(
                "SELECT COALESCE(SUM(rows_merged), 0) FROM people").fetchone()[0],
            "sightings": con.execute("SELECT COUNT(*) FROM sightings").fetchone()[0],
            "conflicts": con.execute("SELECT COUNT(*) FROM conflicts").fetchone()[0],
            # The tiers are the honest headline. "7,470 contacts" would be a
            # lie by omission when 6,800 of them are an address and nothing else.
            "workable": one("name != '' AND company != '' AND (email != '' OR phone != '')"),
            "recruiters": one(TIERS["recruiters"]),
            "named": one("name != ''"),
            "with_phone": one("phone != ''"),
            "with_linkedin": one("linkedin != ''"),
            "email_only": one("name = '' AND email != ''"),
            "shared_mailbox": one("shared_mailbox = 1"),
            "posted": one("sightings_n > 0"),
            "suspect": one("suspect != ''"),
            "impersonation": one("suspect = 'high'"),
        }
        out["flags"] = _rows(con, """
            SELECT flag, severity, COUNT(*) AS n FROM flags
            GROUP BY flag, severity
            ORDER BY CASE severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, n DESC""")
        out["top_companies"] = _rows(con, """
            SELECT company, COUNT(*) AS people, SUM(sightings_n) AS posts
            FROM people WHERE company != ''
            GROUP BY company_key ORDER BY people DESC, company LIMIT 12""")
        out["months"] = _rows(con, """
            SELECT substr(seen_at, 1, 7) AS month, COUNT(*) AS n FROM sightings
            WHERE seen_at LIKE '____-__%' GROUP BY month ORDER BY month DESC LIMIT 12""")
        out["derived_company"] = con.execute(
            "SELECT COUNT(*) FROM provenance WHERE field = 'company' "
            "AND source LIKE 'derived%'").fetchone()[0]
    con.close()
    return out


# A title that says the person finds people for a living. Not "%sourc%": that
# matches "Human Resources" and "Resource Manager".
RECRUITER_WORDS = ("recruit", "talent", "sourcer", "sourcing", "staffing")
RECRUITER_TITLE = "(" + " OR ".join(f"lower(title) LIKE '%{w}%'" for w in RECRUITER_WORDS) + ")"


def is_recruiter_title(title: str) -> bool:
    """The same test as RECRUITER_TITLE, for a title outside the database."""
    t = (title or "").lower()
    return any(w in t for w in RECRUITER_WORDS)

# The list's filters. A name not here is refused by the route, never ignored:
# an ignored one answers with everyone and reads as a filter that matched all.
TIERS = {
    "workable": "name != '' AND company != '' AND (email != '' OR phone != '')",
    # 1,296 on 2026-12-18, most from LinkedIn's Connections export: people you
    # are already connected to, with a profile and no address.
    "recruiters": f"name != '' AND {RECRUITER_TITLE} "
                  "AND (linkedin != '' OR email != '' OR phone != '')",
    "named": "name != ''",
    "phone": "phone != ''",
    "linkedin": "linkedin != ''",
    "posted": "sightings_n > 0",
    "conflicted": "id IN (SELECT person_id FROM conflicts)",
    "suspect": "suspect != ''",
    "impersonation": "suspect = 'high'",
    "email_only": "name = '' AND email != ''",
}


def people(q: str = "", tier: str = "", sort: str = "completeness",
           limit: int = 200, path: Path | str | None = None) -> dict[str, Any]:
    """A page of the list. `tier` is what makes the screen usable at 7,470 rows."""
    con = _connect(path)
    if con is None:
        return {"available": False, "hint": build_hint(), "people": [], "total": 0}
    where, args = ["1 = 1"], []
    if q:
        where.append("(name LIKE ? OR company LIKE ? OR email LIKE ? OR title LIKE ?)")
        args += [f"%{q}%"] * 4
    if tier:
        where.append(TIERS[tier])
    sql_where = " AND ".join(where)
    order = SORTS.get(sort, SORTS["completeness"])
    with con:
        total = con.execute(f"SELECT COUNT(*) FROM people WHERE {sql_where}",
                            tuple(args)).fetchone()[0]
        rows = _rows(con, f"""SELECT id, name, title, company, email, phone, phone_alt,
                                     linkedin, website, status, notes, sightings_n,
                                     rows_merged, sources, completeness, shared_mailbox,
                                     suspect, flag_count
                              FROM people WHERE {sql_where}
                              ORDER BY {order} LIMIT ?""", (*args, max(1, min(limit, 1000))))
    con.close()
    return {"available": True, "people": rows, "total": total,
            "showing": len(rows), "tiers": sorted(TIERS)}


def person(pid: int, path: Path | str | None = None) -> dict[str, Any] | None:
    """One person, with the three things that make the record auditable: where
    each field came from, what was seen of them, and what the sources disagreed
    about."""
    con = _connect(path)
    if con is None:
        return None
    with con:
        row = con.execute("SELECT * FROM people WHERE id = ?", (pid,)).fetchone()
        if row is None:
            con.close()
            return None
        out = dict(row)
        out["flags"] = _rows(con, "SELECT flag, severity, detail FROM flags "
                                  "WHERE person_id = ? ORDER BY "
                                  "CASE severity WHEN 'high' THEN 0 "
                                  "WHEN 'medium' THEN 1 ELSE 2 END", (pid,))
        out["provenance"] = _rows(con, "SELECT field, source FROM provenance "
                                       "WHERE person_id = ? ORDER BY field", (pid,))
        out["conflicts"] = _rows(con, "SELECT field, kept, kept_from, dropped, dropped_from "
                                      "FROM conflicts WHERE person_id = ? ORDER BY field", (pid,))
        out["sightings"] = _rows(con, """SELECT role, location, rate, job_type, work_model,
                                                client, seen_at, source_url, source
                                         FROM sightings WHERE person_id = ?
                                         ORDER BY seen_at DESC LIMIT 50""", (pid,))
    con.close()
    return out


def sightings(pid: int, path: Path | str | None = None) -> list[dict[str, Any]]:
    """Every posting this person was seen on, unlimited and unordered.

    `person()` caps at 50 for the screen and orders by `seen_at` as TEXT, which
    puts an Excel serial ("45996.5") above an ISO date. Writing history needs
    all of them, and puts them in order itself.
    """
    con = _connect(path)
    if con is None:
        return []
    with con:
        out = _rows(con, """SELECT role, location, rate, job_type, seen_at, source
                            FROM sightings WHERE person_id = ?""", (pid,))
    con.close()
    return out


# The columns a CSV is actually for: contacting somebody, and knowing how much
# to trust the row before you do. Provenance and sightings stay in the database
# — a spreadsheet cannot hold one-to-many without becoming the mess this import
# was built to resolve.
EXPORT_COLUMNS = ["name", "title", "company", "email", "phone", "phone_alt",
                  "linkedin", "website", "status", "notes", "sightings_n",
                  "rows_merged", "sources", "completeness", "suspect", "flags"]


def export_rows(q: str = "", tier: str = "", sort: str = "completeness",
                path: Path | str | None = None) -> list[list[str]]:
    """The current filter, as rows for a CSV — header first.

    Exports **what is on screen**, filter and all. An export that silently
    ships all 7,470 when the screen shows 517 is how a bare mailing list ends
    up somewhere it should not be.
    """
    r = people(q=q, tier=tier, sort=sort, limit=1000, path=path)
    if not r.get("available"):
        return [EXPORT_COLUMNS]
    con = _connect(path)
    flags: dict[int, str] = {}
    if con is not None:
        with con:
            for row in con.execute("SELECT person_id, flag, severity FROM flags"):
                flags.setdefault(row[0], "")
                flags[row[0]] += f"{row[2]}:{row[1]} "
        con.close()
    out = [EXPORT_COLUMNS]
    for p in r["people"]:
        p = {**p, "flags": flags.get(p["id"], "").strip()}
        out.append([str(p.get(c, "")) for c in EXPORT_COLUMNS])
    return out
