"""The activity log: every change made through the API, kept for later reading.

Owns: what one entry holds, the two places it is written (the `activity`
table and a rotating file beside the database), and the words that describe it.
Does not own: when an entry is written (`api.py` calls `record` once per
request) or how it is shown (`routes/activity.py`, `web/js/views/activity.js`).

What is logged, and what is not:

- Every request that can change something (POST, PUT, PATCH, DELETE), any
  request that failed (4xx, 5xx), and any request refused at the door. A
  successful GET is not logged: it changes nothing, and the page makes dozens.
- The method, the path with no query string, the status, how long it took, a
  level and one sentence. A refusal's reason is kept with quoted values
  removed. **Never a request body, a query string or a response.** Bodies
  hold a resume, a recruiter's address, a rate. A log is the file that gets
  attached to a bug report.

Levels are the usual three, by status: `info` under 400, `warn` 400 to 499
(a refusal the caller caused), `error` 500 and up (a fault of ours).

Two copies on purpose. The table is what the screen filters. The file is
plain JSON lines that still open when the database does not: one object per
line, UTC time first, rotated at 1 MB, five old files kept.
"""

from __future__ import annotations

import contextlib
import json
import logging
import re
import sqlite3
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

LEVELS = ("info", "warn", "error")
QUOTED_RE = re.compile(r"'[^']*'|\"[^\"]*\"")
KEEP_ROWS = 20_000          # the table; the file rotates by size on its own
FILE_BYTES = 1_000_000
FILE_BACKUPS = 5

# The sentence for a route, by the name of the function that handles it. A
# route with no entry falls back to its function name with spaces, so a new
# route is logged readably before anyone remembers this table.
WHAT = {
    "write_profile": "Saved My materials",
    "resume_match": "Checked the resume against a job post",
    "resume_read_file": "Read the resume file",
    "finish_task": "Marked a task done",
    "snooze_task": "Put a task off",
    "create_task": "Added a task",
    "start_companies": "Started firms for the week",
    "update_company": "Changed a firm",
    "add_company": "Added a firm by hand",
    "add_submission": "Recorded a submission to a client",
    "set_offer": "Saved an offer's terms",
    "set_kind": "Set what a contact is to you",
    "backup_now": "Backed the database up",
    "read_reply": "Read a pasted reply",
    "keep_warm": "Switched keep-in-touch tasks for a recruiter",
    "set_outcome": "Set a submission's outcome",
    "set_board": "Set a firm's job board",
    "log_interaction": "Logged a touch in a firm's history",
    "delete_interaction": "Removed a history line",
    "add_contact": "Added a recruiter",
    "update_contact": "Changed a recruiter",
    "drop_contact": "Dropped a recruiter",
    "restore_contact": "Restored a recruiter",
    "capture_profile": "Saved a recruiter from the bookmark button",
    "add_employers": "Added the listed employers",
    "refresh": "Read one firm's job board",
    "role_task": "Added an Apply task from a role",
    "retier": "Worked out every firm's tier again",
    "add_exclusion": "Excluded a category",
    "read_paste": "Read pasted text",
    "read_any": "Read pasted text",
    "compare": "Compared pay rates",
    "resume_suggest": "Asked the local model for resume wording",
    "add_job": "Tracked a job",
    "update_job": "Changed a tracked job",
    "add_round": "Added an interview round",
    "update_round": "Changed an interview round",
    "daily_read": "Read the job boards on the daily schedule",
    "build_handbook": "Built the handbook from every doc",
    "save_settings": "Changed your settings",
    "save_journal": "Wrote in the journal",
    "tick_item": "Ticked or unticked a checklist item",
    "save_practice": "Saved a practice answer",
    "add_connection": "Added a connection",
    "change_connection": "Changed a connection",
    "import_linkedin": "Read or imported a LinkedIn data download",
}


def level_of(status: int) -> str:
    return "error" if status >= 500 else "warn" if status >= 400 else "info"


def area_of(path: str) -> str:
    """`/api/roles/refresh/12` is about `roles`. Anything else is `app`."""
    parts = path.strip("/").split("/")
    return parts[1] if len(parts) > 1 and parts[0] == "api" else "app"


def describe(endpoint: str, status: int, detail: str = "") -> str:
    what = WHAT.get(endpoint) or (endpoint.replace("_", " ").capitalize() if endpoint
                                  else "Request")
    if status < 400:
        return what
    # The reason is the server's own sentence, but a refusal often quotes the
    # value it refused ("unknown sort 'x'"), and that value is something you
    # typed. Anything in quotes is taken out; the test for this found it.
    reason = QUOTED_RE.sub("'...'", detail)[:160]
    return f"{what}: refused" + (f" ({reason})" if reason else "")


_loggers: dict[str, logging.Logger] = {}


def file_logger(db_path: Path | str) -> logging.Logger:
    """One rotating JSON-lines file per database, in `logs/` beside it."""
    folder = Path(db_path).resolve().parent / "logs"
    key = str(folder)
    if key not in _loggers:
        folder.mkdir(parents=True, exist_ok=True)
        log = logging.getLogger(f"staffing.activity.{len(_loggers)}")
        log.setLevel(logging.INFO)
        log.propagate = False       # the terminal already shows every request
        handler = RotatingFileHandler(folder / "activity.log", maxBytes=FILE_BYTES,
                                      backupCount=FILE_BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
        _loggers[key] = log
    return _loggers[key]


def record(con: sqlite3.Connection, log: logging.Logger, *, method: str, path: str,
           status: int, ms: int, endpoint: str = "", detail: str = "") -> dict[str, Any]:
    """Write one entry to both places. Never raises: a log that can fail a
    request is worse than no log."""
    entry = {
        "at": datetime.now(UTC).isoformat(timespec="seconds"),
        "level": level_of(status), "area": area_of(path), "method": method, "path": path,
        "status": status, "ms": ms, "what": describe(endpoint, status, detail),
    }
    with contextlib.suppress(Exception):        # a full disk must not fail the request
        log.log({"info": logging.INFO, "warn": logging.WARNING,
                 "error": logging.ERROR}[entry["level"]], json.dumps(entry))
    with contextlib.suppress(sqlite3.Error), con:
        con.execute("INSERT INTO activity (at, level, area, method, path, status, ms, what) "
                    "VALUES (:at, :level, :area, :method, :path, :status, :ms, :what)", entry)
    return entry


def prune(con: sqlite3.Connection) -> None:
    """Once, at start: keep the newest rows. The file keeps its own history."""
    with con:
        con.execute("DELETE FROM activity WHERE id <= "
                    "(SELECT MAX(id) FROM activity) - ?", (KEEP_ROWS,))
