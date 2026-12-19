"""The daily read: the jobs the app runs by itself, once a day, at a random time.

Owns: what one run does (`run`), when the next one starts (`next_run`), and the
loop that waits for it (`forever`). Does not own reading a board
(`routes/roles.py` `refresh_board`), the employer list (`employers.py`) or the
keep-in-touch rule (`db.queue_keep_warm`). It calls them, so a scheduled run and
a pressed button do the same thing.

What a run does, in order:

1. Fill in the job board of each listed employer (`add_listed_employers`).
   An employer you already have is left alone, except a board it lacked.
2. Read every firm's board, one after another, keeping the roles whose title
   holds one of the words. A board that does not answer is named and its kept
   roles stay; the rest still go.
3. Add the keep-in-touch tasks that are due (`db.queue_keep_warm`).

What it never does: read LinkedIn, Indeed or any page made for people; fetch
firm news or careers pages (`research.py` is one company per click and never
a batch); send anything. Each run writes one line to the activity log.

Why a random time: the boards are read as one person would read them, not at
the top of the hour with everyone else's cron. The window is `DAILY_WINDOW`.
"""

from __future__ import annotations

import random
import sqlite3
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from . import activity, db
from .constants import DAILY_RETRY_MINUTES, DAILY_WINDOW
from .routes.roles import add_listed_employers, refresh_board

NAP_SECONDS = 300       # how often the wait looks at the wall clock


def _words(raw: str) -> list[str]:
    return [t.strip().lower() for t in raw.split(",") if t.strip()]


def run(con: sqlite3.Connection, terms: str, skip: str,
        say: Callable[[str], None] = print) -> dict:
    """One run. Answers what it did; a board that failed is in `failed`, not raised."""
    keep, drop = _words(terms), _words(skip)
    if not keep:
        raise ValueError("give at least one word to look for in a role's title")
    added = add_listed_employers(con)
    sources = db.rows(con, "SELECT id, name FROM companies WHERE board_type != '' "
                           "ORDER BY name")
    kept = new = 0
    failed: list[str] = []
    for i, s in enumerate(sources, 1):
        try:
            r = refresh_board(con, s["id"], keep, drop)
        except Exception as e:      # noqa: BLE001 - one dead board must not stop the rest
            failed.append(s["name"])
            say(f"  {i}/{len(sources)} {s['name']}: {getattr(e, 'detail', e)}")
            continue
        kept, new = kept + r["kept"], new + r["new"]
        say(f"  {i}/{len(sources)} {s['name']}: {r['kept']} kept, {r['new']} new")
    warm = db.queue_keep_warm(con, date.today())
    return {"boards": len(sources), "failed": failed, "kept": kept, "new": new,
            "employers_added": added.get("added", 0), "keep_warm": warm}


def next_run(now: datetime, rng: random.Random, done_today: bool) -> datetime:
    """When the next read starts. One good read a day, and a missed one made up.

    - Read today already: a random minute in tomorrow's window. Picking from
      today's window again ran it twice on 2026-12-16.
    - Not yet, before the window: a random minute in today's window.
    - Not yet, inside the window: a random minute in the next `DAILY_RETRY_MINUTES`.
      This is the make-up after a restart (the 13:31 read on 2026-12-18 was
      skipped when the container restarted at 16:15) and the retry after a
      read where no board answered (DNS was down 2026-12-16 to 2026-12-18).
    - Not yet, after the window: tomorrow. A read at midnight is not "by day".

    The window is local time inside the container: set TZ in compose.yaml.
    """
    start, end = DAILY_WINDOW
    midnight = datetime.combine(now.date(), datetime.min.time())
    opens, closes = midnight + timedelta(hours=start), midnight + timedelta(hours=end)
    if not done_today and now < closes:
        if now < opens:
            return opens + timedelta(minutes=rng.randrange((end - start) * 60))
        left = int((closes - now).total_seconds() // 60)
        return now + timedelta(minutes=1 + rng.randrange(max(1, min(DAILY_RETRY_MINUTES, left))))
    return opens + timedelta(days=1, minutes=rng.randrange((end - start) * 60))


def read_today(db_path: Path | str) -> bool:
    """A board was read today: by this loop, `staffing daily`, or the Refresh
    button. The same fact the Roles screen shows as "Boards last read"."""
    con = db.connect(db_path)
    try:
        last = db.one(con, "SELECT MAX(last_seen) d FROM roles")["d"] or ""
    finally:
        con.close()
    return last == date.today().isoformat()


def once(db_path: Path | str, terms: str, skip: str) -> dict:
    """One run against a database file, logged as one activity entry."""
    con = db.connect(db_path)
    mine = db.get_settings(con)
    terms, skip = terms or mine["role_terms"], skip or mine["role_skip"]
    began = time.perf_counter()
    try:
        out = run(con, terms, skip)
    except Exception as e:
        _log(con, db_path, began, 500, f"{type(e).__name__}: {e}")
        raise
    _log(con, db_path, began, 502 if out["failed"] else 200,
         f"{len(out['failed'])} of {out['boards']} boards did not answer: "
         f"{', '.join(out['failed'])}" if out["failed"] else "")
    con.close()
    return out


def _log(con, db_path, began, status: int, detail: str) -> None:
    activity.record(con, activity.file_logger(db_path), method="RUN",
                    path="/api/roles/daily", status=status,
                    ms=int((time.perf_counter() - began) * 1000),
                    endpoint="daily_read", detail=detail)


def forever(db_path: Path | str, terms: str, skip: str,
            rng: random.Random | None = None) -> None:
    """Wait for the next random time, run, repeat. A failed run is printed and
    the loop goes on: tomorrow's read must not depend on today's."""
    rng = rng or random.Random()
    while True:
        at = next_run(datetime.now(), rng, read_today(db_path))
        print(f"next daily read at {at:%Y-%m-%d %H:%M}", flush=True)
        # Short sleeps against the wall clock: one long sleep does not count
        # the hours the PC was asleep, and the read would start late.
        while (wait := (at - datetime.now()).total_seconds()) > 0:
            time.sleep(min(wait, NAP_SECONDS))
        try:
            out = once(db_path, terms, skip)
            print(f"read {out['boards'] - len(out['failed'])} of {out['boards']} boards: "
                  f"{out['kept']} roles kept, {out['new']} new, "
                  f"{out['keep_warm']} keep-in-touch tasks", flush=True)
        except Exception as e:      # noqa: BLE001 - see the docstring
            print(f"daily read failed: {e}", flush=True)
