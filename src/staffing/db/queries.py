"""Every query about your job search. Nothing else in the repo writes SQL.

Owns no schema and no connection — those are in `schema.py`. If you are adding a
column, you are in the wrong file.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any

from ..constants import FOLLOW_UP_DAYS, KEEP_WARM_DAYS, TASK_KINDS
from ..firmlists import name_key
from ..settings import DEFAULTS as SETTINGS_DEFAULTS
from .schema import PROFILE_FIELDS

# A bracket left in a resume: "[X]%", "[N]". The same pattern as
# `ats.PLACEHOLDER_RE`; db cannot import upward to share it.
PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{1,12}\]")


@contextmanager
def _held(con: sqlite3.Connection):
    """The connection's own lock, for the span of execute **and** the fetch.

    `LockedConnection` locks each statement, which is what stops two threads
    misusing the module at once. The rows come back through a cursor afterwards
    though, so a read is two calls and both belong inside one lock. Every read
    in the app goes through the two functions below, so this is the whole of it.

    Falls back to a no-op for a plain `sqlite3.Connection`, which is what the
    older tests build directly.
    """
    lock = getattr(con, "lock", None)
    if lock is None:
        yield
        return
    with lock:
        yield


def rows(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict[str, Any]]:
    with _held(con):
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con: sqlite3.Connection, sql: str, args: tuple = ()) -> dict[str, Any] | None:
    with _held(con):
        r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def upsert_company(con: sqlite3.Connection, c: dict[str, Any]) -> int:
    """Insert a company, or refresh the spreadsheet-owned fields of an existing one.

    Your own columns — tier once locked, priority, status, notes — are never
    overwritten by a re-import. Re-importing a corrected spreadsheet must not
    wipe the week of triage you did on top of it.
    """
    existing = one(con, "SELECT id, tier_locked FROM companies WHERE name = ?", (c["name"],))
    if existing:
        fields = ["category", "hq", "website", "linkedin", "founded", "confidence", "verified"]
        sets = ", ".join(f"{f} = ?" for f in fields)
        args = [c.get(f, "") for f in fields]
        if not existing["tier_locked"] and c.get("tier"):
            sets += ", tier = ?"
            args.append(c["tier"])
        args.append(existing["id"])
        con.execute(f"UPDATE companies SET {sets} WHERE id = ?", args)
        return existing["id"]
    cur = con.execute(
        """INSERT INTO companies (name, category, hq, website, linkedin, founded,
                                  confidence, verified, tier)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (c["name"], c.get("category", ""), c.get("hq", ""), c.get("website", ""),
         c.get("linkedin", ""), c.get("founded", ""), c.get("confidence", ""),
         int(c.get("verified", 0)), c.get("tier")),
    )
    return int(cur.lastrowid)


def add_discovered_company(con: sqlite3.Connection, c: dict[str, Any], tier: int) -> str:
    """A company found by something outside the spreadsheet. Returns what happened.

    Deliberately **not** `upsert_company`: that one refreshes the
    spreadsheet-owned columns, blanking category, hq and website for anything the
    caller does not have — which a discovery tool never does. So an existing
    company is left alone entirely, except that a board it did not have may be
    filled in. Discovery proposes; it does not edit.

    A new row arrives **unverified and unstarted**: it can be suggested like any
    other unverified firm, and nothing enters your week without you saying so.
    """
    existing = one(con, "SELECT * FROM companies WHERE LOWER(name) = LOWER(?)", (c["name"],))
    if existing:
        if c.get("board_type") and not existing["board_type"]:
            con.execute("UPDATE companies SET board_type = ?, board_slug = ? WHERE id = ?",
                        (c["board_type"], c["board_slug"], existing["id"]))
            return "board filled in"
        return "already known"
    con.execute(
        """INSERT INTO companies (name, category, tier, verified, board_type, board_slug, notes)
           VALUES (?, '', ?, 0, ?, ?, ?)""",
        (c["name"], tier, c.get("board_type", ""), c.get("board_slug", ""), c.get("notes", "")))
    return "added"


def add_task(con: sqlite3.Connection, company_id: int, kind: str,
             due: date | None = None, contact_id: int | None = None,
             notes: str = "") -> int:
    """Create one task. Due date defaults to the kind's own offset."""
    if due is None:
        offset = TASK_KINDS.get(kind, ("", 0))[1]
        due = date.today() + timedelta(days=offset)
    cur = con.execute(
        """INSERT INTO tasks (company_id, contact_id, kind, due_date, notes, created_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (company_id, contact_id, kind, due.isoformat(), notes, date.today().isoformat()),
    )
    return int(cur.lastrowid)


def complete_task(con: sqlite3.Connection, task_id: int, follow_up: bool = True) -> dict | None:
    """Mark a task done and, for outreach, schedule the single allowed chase.

    The guide's rule is one follow-up and then stop, so a completed `follow_up`
    never spawns another — that is what keeps this from becoming a nag machine.
    """
    t = one(con, "SELECT * FROM tasks WHERE id = ?", (task_id,))
    if not t or t["done_at"]:
        return t
    con.execute("UPDATE tasks SET done_at = ? WHERE id = ?", (date.today().isoformat(), task_id))
    # Finishing outreach or a follow-up IS contact made, so it logs as outbound
    # and starts the clock on their silence. Research and applying are work you
    # did at your desk; they are history, not contact, hence 'system'.
    reached_out = t["kind"] in ("outreach", "follow_up", "keep_warm")
    # The channel is read from the person: an address and no profile link means
    # the note went by email. It used to say LinkedIn for everyone, and 497 of
    # the 503 people on file have an email and no profile.
    who = one(con, "SELECT email, profile_url FROM contacts WHERE id = ?",
              (t["contact_id"],)) if t["contact_id"] else None
    if who is None:
        # A task made by Start names nobody. A firm with exactly one active
        # recruiter has one person the note can have gone to: the same rule
        # the draft uses to name them.
        only = rows(con, "SELECT email, profile_url FROM contacts WHERE company_id = ? "
                         "AND dropped_at = ''", (t["company_id"],))
        who = only[0] if len(only) == 1 else None
    by_email = bool(who and who["email"] and not who["profile_url"])
    # A task made from a role carries "title  https://…" in its note; the
    # history line names the role, without the address.
    about = (t["notes"] or "").split("  http")[0].strip()
    add_interaction(
        con, t["company_id"],
        channel=("email" if by_email else "linkedin") if reached_out else "system",
        direction="out" if reached_out else "-",
        body=f"{TASK_KINDS.get(t['kind'], (t['kind'],))[0]} — done"
             + (f": {about}" if about else ""),
        contact_id=t["contact_id"], commit=False,
    )
    # The stage follows the work, forward only. Seven firms sat 116 days in a
    # column named "Not Started" with tasks open against them.
    moved = {"apply": ("Applied", ("Not Started",)),
             "outreach": ("Recruiter Contacted", ("Not Started", "Applied"))}.get(t["kind"])
    if moved:
        firm = one(con, "SELECT status FROM companies WHERE id = ?", (t["company_id"],))
        if firm and firm["status"] in moved[1]:
            con.execute("UPDATE companies SET status = ? WHERE id = ?",
                        (moved[0], t["company_id"]))
            # The same "A → B" row a hand move writes: the funnel reads it.
            add_interaction(con, t["company_id"], "system", "-",
                            f"{firm['status']} → {moved[0]}", commit=False)
    nxt = None
    if follow_up and t["kind"] == "outreach":
        nxt = add_task(con, t["company_id"], "follow_up",
                       due=date.today() + timedelta(days=FOLLOW_UP_DAYS),
                       contact_id=t["contact_id"])
    con.commit()
    return one(con, "SELECT * FROM tasks WHERE id = ?", (nxt or task_id,))


CHANNELS = ["linkedin", "email", "phone", "meeting", "portal", "system"]
DIRECTIONS = ["out", "in", "-"]


def add_interaction(con: sqlite3.Connection, company_id: int | None, channel: str,
                    direction: str, body: str, at: str = "",
                    contact_id: int | None = None, commit: bool = True) -> int:
    """Record one touch. `at` defaults to today but is the caller's to set.

    `commit=False` is for callers already inside a `with con:` block — a status
    change and its log entry must land together or the board lies about how long
    a company has been sitting where it is.
    """
    if channel not in CHANNELS:
        raise ValueError(f"channel must be one of {CHANNELS}")
    if direction not in DIRECTIONS:
        raise ValueError(f"direction must be one of {DIRECTIONS}")
    cur = con.execute(
        """INSERT INTO interactions (company_id, contact_id, at, channel, direction,
                                     body, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (company_id, contact_id, at or date.today().isoformat(), channel, direction,
         body, date.today().isoformat()),
    )
    if commit:
        con.commit()
    return int(cur.lastrowid)


def timeline(con: sqlite3.Connection, company_id: int | None = None,
             contact_id: int | None = None, limit: int = 200) -> list[dict]:
    """One company's or one person's history, newest first.

    Ordered by `at` then `id`: several entries logged for the same day keep the
    order they were written, rather than shuffling on every read.
    """
    sql = """SELECT i.*, p.name AS contact_name, c.name AS company_name
             FROM interactions i
             LEFT JOIN contacts p ON p.id = i.contact_id
             LEFT JOIN companies c ON c.id = i.company_id
             WHERE 1=1"""
    args: list = []
    if company_id is not None:
        sql += " AND i.company_id = ?"
        args.append(company_id)
    if contact_id is not None:
        sql += " AND i.contact_id = ?"
        args.append(contact_id)
    args.append(limit)
    return rows(con, sql + " ORDER BY i.at DESC, i.id DESC LIMIT ?", tuple(args))


def gone_quiet(con: sqlite3.Connection, days: int = FOLLOW_UP_DAYS) -> list[dict]:
    """In play, you wrote, and nothing came back — for longer than a follow-up cycle.

    Not the same as overdue: overdue means a task you set yourself is late. This
    is the firm's silence, which no task list can show because there may be
    nothing left queued at all. `system` rows are excluded from `last_out` —
    the app writing "status changed" is not you making contact.
    """
    today = date.today()
    out = []
    for c in rows(con, """
            SELECT c.*,
                   (SELECT MAX(at) FROM interactions i
                     WHERE i.company_id = c.id AND i.direction = 'out'
                       AND i.channel != 'system')                     AS last_out,
                   (SELECT MAX(at) FROM interactions i
                     WHERE i.company_id = c.id AND i.direction = 'in') AS last_in
            FROM companies c
            WHERE (c.started_at IS NOT NULL OR c.status != 'Not Started')
              AND c.status != 'Closed'
            ORDER BY c.tier, c.name"""):
        if not c["last_out"]:
            continue                                  # never wrote; not silence
        if c["last_in"] and c["last_in"] >= c["last_out"]:
            continue                                  # they answered
        quiet = (today - date.fromisoformat(c["last_out"])).days
        if quiet >= days:
            out.append({**c, "quiet_days": quiet})
    return sorted(out, key=lambda c: -c["quiet_days"])


def board(con: sqlite3.Connection, quiet_days: int = FOLLOW_UP_DAYS) -> list[dict]:
    """Companies in play, each with how long it has sat where it is.

    **In play only** — started, or moved off "Not Started". That is 8 of 200
    today; rendering all 200 would be a wall with one full column, not a board.

    `days_in_stage` counts from the last logged status change, falling back to
    when the company was started, then to its first sight. A company whose
    status you have never moved is not "0 days in stage" — it has been sitting
    there since you started it, which is the number that should worry you.
    """
    today = date.today()
    out = []
    quiet_ids = {c["id"] for c in gone_quiet(con, quiet_days)}
    for c in rows(con, """
            SELECT c.*,
                   (SELECT MAX(at) FROM interactions i
                     WHERE i.company_id = c.id AND i.channel = 'system'
                       AND i.body LIKE '%→%')                            AS staged_at,
                   (SELECT MAX(at) FROM interactions i
                     WHERE i.company_id = c.id AND i.direction != '-')    AS last_touch,
                   -- Who you know there: the first active recruiter filed, and
                   -- how many in all. Active only, like every other count about
                   -- recruiters; a card must not name somebody you dropped.
                   (SELECT p.name FROM contacts p
                     WHERE p.company_id = c.id AND p.dropped_at = ''
                     ORDER BY p.id LIMIT 1)                               AS contact_name,
                   (SELECT COUNT(*) FROM contacts p
                     WHERE p.company_id = c.id AND p.dropped_at = '')     AS contacts_n
            FROM companies c
            WHERE c.started_at IS NOT NULL OR c.status != 'Not Started'
            ORDER BY c.tier, c.name"""):
        since = c["staged_at"] or c["started_at"]
        out.append({**c,
                    "days_in_stage": (today - date.fromisoformat(since)).days if since else None,
                    "quiet": c["id"] in quiet_ids})
    return out


def excluded_categories(con: sqlite3.Connection) -> list[dict]:
    """Categories you do not work, with how many rows each covers.

    Counted live rather than stored: the count moves every time the spreadsheet
    is re-imported, and a stale number here would understate what an exclusion
    is actually hiding from your week.
    """
    return rows(con, """SELECT e.*,
                          (SELECT COUNT(*) FROM companies c
                            WHERE LOWER(TRIM(c.category)) = LOWER(TRIM(e.category)))  AS companies,
                          (SELECT COUNT(*) FROM companies c
                            WHERE LOWER(TRIM(c.category)) = LOWER(TRIM(e.category))
                              AND (c.started_at IS NOT NULL OR c.status != 'Not Started'))
                                                                                      AS in_play
                        FROM exclusions e ORDER BY e.category""")


def exclude_category(con: sqlite3.Connection, category: str, reason: str = "") -> dict:
    """Stop suggesting a category. Changes no company row — that is the point."""
    con.execute("INSERT OR REPLACE INTO exclusions (category, at, reason) VALUES (?, ?, ?)",
                (category.strip(), date.today().isoformat(), reason))
    con.commit()
    return one(con, "SELECT * FROM exclusions WHERE category = ?", (category.strip(),)) or {}


def restore_category(con: sqlite3.Connection, category: str) -> int:
    cur = con.execute("DELETE FROM exclusions WHERE LOWER(TRIM(category)) = LOWER(TRIM(?))",
                      (category,))
    con.commit()
    return cur.rowcount


RESEARCH_TTL_HOURS = 24
# Not a URL and never shown: the row that says "this search ran and found
# nothing", so that answer can be cached like any other.
SEARCH_RECEIPT = "search:"


def save_research(con: sqlite3.Connection, company_id: int, items: list[dict],
                  contact_id: int | None = None, query: str = "") -> int:
    """File what a lookup returned. Re-fetching refreshes a row; it never unpins one.

    `retrieved_at` is a timestamp, not a date: it drives a 24-hour cache and
    the "as of" line in the panel, and a day-resolution value would make a
    lookup taken this morning look as fresh as one taken last night.
    """
    now = datetime.now().isoformat(timespec="seconds")
    # A search that found nothing still has to leave a receipt, or the panel
    # re-fetches on every open for exactly the firms nobody is writing about —
    # which is most of them. `research_items` hides these; only the cache reads
    # them. Same three-state thinking as `companies.board_checked`.
    if not items and query:
        items = [{"url": SEARCH_RECEIPT + query, "query": query}]
    for it in items:
        con.execute(
            """INSERT INTO research (company_id, contact_id, source_url, title, publisher,
                                     query, published_at, retrieved_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(company_id, source_url) DO UPDATE SET
                   title = excluded.title, publisher = excluded.publisher,
                   query = excluded.query, published_at = excluded.published_at,
                   retrieved_at = excluded.retrieved_at""",
            (company_id, contact_id, it["url"], it.get("title", ""), it.get("publisher", ""),
             it.get("query", ""), it.get("published_at", ""), now))
    con.commit()
    return len(items)


def research_items(con: sqlite3.Connection, company_id: int | None = None,
                   contact_id: int | None = None, pinned_only: bool = False,
                   limit: int = 60) -> list[dict]:
    """Stored items, newest publication first. Undated items sort last rather
    than as today — see `published_at` in the schema."""
    sql = f"SELECT * FROM research WHERE source_url NOT LIKE '{SEARCH_RECEIPT}%'"
    args: list = []
    if company_id is not None:
        sql += " AND company_id = ?"
        args.append(company_id)
    if contact_id is not None:
        sql += " AND contact_id = ?"
        args.append(contact_id)
    if pinned_only:
        sql += " AND pinned = 1"
    args.append(limit)
    return rows(con, sql + " ORDER BY published_at = '', published_at DESC, id DESC LIMIT ?",
                tuple(args))


def research_checked_at(con: sqlite3.Connection, company_id: int, query: str) -> str:
    """When this exact search last ran, receipts included — so "as of" still has
    a time to show for a search that found nothing."""
    last = one(con, """SELECT MAX(retrieved_at) AS at FROM research
                       WHERE company_id = ? AND query = ?""", (company_id, query))
    return (last or {}).get("at") or ""


def fresh_research(con: sqlite3.Connection, company_id: int, query: str,
                   hours: int = RESEARCH_TTL_HOURS) -> list[dict] | None:
    """What is already stored for this exact search, if it was fetched recently.

    None means "go and look"; a list — including an empty one — means the last
    lookup is still good. Re-opening a panel must not re-fetch.
    """
    at = research_checked_at(con, company_id, query)
    if not at or datetime.fromisoformat(at) < datetime.now() - timedelta(hours=hours):
        return None
    return [r for r in research_items(con, company_id=company_id) if r["query"] == query]


def set_pin(con: sqlite3.Connection, rid: int, pinned: bool) -> dict | None:
    con.execute("UPDATE research SET pinned = ? WHERE id = ?", (int(pinned), rid))
    con.commit()
    return one(con, "SELECT * FROM research WHERE id = ?", (rid,))


def open_tasks(con: sqlite3.Connection, through: date | None = None) -> list[dict]:
    """Everything not done, oldest due first — optionally only what is due by a date."""
    sql = """SELECT t.*, c.name AS company, c.tier, c.category, c.website, c.linkedin,
                    p.name AS contact_name, p.profile_url, p.email AS contact_email
             FROM tasks t
             JOIN companies c ON c.id = t.company_id
             LEFT JOIN contacts p ON p.id = t.contact_id
             WHERE t.done_at IS NULL"""
    args: tuple = ()
    if through:
        sql += " AND t.due_date <= ?"
        args = (through.isoformat(),)
    return rows(con, sql + " ORDER BY t.due_date, c.tier", args)


def get_profile(con: sqlite3.Connection) -> dict[str, Any]:
    """Your materials, always as a full row — the UI should never have to ask
    whether the record exists yet."""
    row = one(con, "SELECT * FROM profile WHERE id = 1")
    if row:
        # The resume's words ride along, so every caller that counts what is
        # ready counts the same thing.
        return {**row, "resume_text": get_resume(con)}
    # OR IGNORE, not a bare INSERT: "look, then create" is two statements, and
    # two requests arriving together both looked and both created. The Draft
    # button fires its two fetches with one Promise.all, so on a database whose
    # profile row did not exist yet — every new install — the second insert
    # raised UNIQUE constraint failed: profile.id and the click 500'd.
    con.execute("INSERT OR IGNORE INTO profile (id, updated_at) VALUES (1, ?)",
                (date.today().isoformat(),))
    con.commit()
    return {**(one(con, "SELECT * FROM profile WHERE id = 1") or {}), "resume_text": ""}


def save_profile(con: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    get_profile(con)                      # make sure row 1 is there
    fields = {k: v for k, v in body.items() if k in PROFILE_FIELDS}
    if fields:
        if "references_ready" in fields:
            fields["references_ready"] = int(bool(fields["references_ready"]))
        sets = ", ".join(f"{k} = ?" for k in fields)
        con.execute(f"UPDATE profile SET {sets}, updated_at = ? WHERE id = 1",
                    (*fields.values(), date.today().isoformat()))
        con.commit()
    return get_profile(con)


def get_resume(con: sqlite3.Connection) -> str:
    row = one(con, "SELECT text FROM resume WHERE id = 1")
    return row["text"] if row else ""


def save_resume(con: sqlite3.Connection, text: str) -> None:
    # One statement, so two saves arriving together cannot both insert.
    con.execute("INSERT INTO resume (id, text, updated_at) VALUES (1, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET text = excluded.text, "
                "updated_at = excluded.updated_at", (text, date.today().isoformat()))
    con.commit()


def save_job_post(con: sqlite3.Connection, text: str) -> None:
    title = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")[:80]
    con.execute("INSERT OR IGNORE INTO job_posts (title, text, saved_at) VALUES (?, ?, ?)",
                (title, text, date.today().isoformat()))
    con.commit()


def job_posts(con: sqlite3.Connection) -> list[dict[str, Any]]:
    return rows(con, "SELECT id, title, saved_at FROM job_posts ORDER BY id DESC LIMIT 30")


def submissions(con: sqlite3.Connection, company_id: int) -> list[dict[str, Any]]:
    """A firm's submissions, newest first, each with the OTHER firms that sent
    you to the same client. That list is the whole point of the table."""
    out = rows(con, "SELECT * FROM submissions WHERE company_id = ? ORDER BY day DESC, id DESC",
               (company_id,))
    for s in out:
        s["resume"] = (one(con, "SELECT resume FROM submission_resume WHERE "
                                "submission_id = ?", (s["id"],)) or {}).get("resume", "")
        s["offer"] = one(con, "SELECT pay, basis, terms, benefits FROM offers "
                              "WHERE submission_id = ?", (s["id"],))
        s["also_at"] = [x["name"] for x in rows(
            con, "SELECT DISTINCT c.name FROM submissions o JOIN companies c "
                 "ON c.id = o.company_id WHERE LOWER(o.client) = LOWER(?) AND o.company_id != ?",
            (s["client"], company_id))]
    return out


def link_post(con: sqlite3.Connection, text: str, company_id: int) -> None:
    """Tie the kept job post with this exact text to a firm."""
    post = one(con, "SELECT id FROM job_posts WHERE text = ?", (text,))
    if post:
        con.execute("INSERT OR REPLACE INTO post_links (post_id, company_id) VALUES (?, ?)",
                    (post["id"], company_id))
        con.commit()


def get_settings(con: sqlite3.Connection) -> dict[str, Any]:
    """Every setting: the saved value, or its default."""
    saved = {r["key"]: json.loads(r["value"]) for r in rows(con, "SELECT key, value FROM settings")}
    return {k: saved.get(k, d) for k, d in SETTINGS_DEFAULTS.items()}


def save_settings(con: sqlite3.Connection, changes: dict[str, Any]) -> None:
    """Store values already checked by `settings.check`, in one transaction."""
    with con:
        con.executemany("INSERT INTO settings (key, value) VALUES (?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                        [(k, json.dumps(v)) for k, v in changes.items()])


def firm_marks(con: sqlite3.Connection, name: str) -> dict[str, Any]:
    """What the outside lists say about one firm: the day you followed it on
    LinkedIn, the majors it employed on OPT, and how many majors it hires from."""
    key = name_key(name)
    got = rows(con, "SELECT source, major, at FROM firm_lists WHERE name_key = ? "
                    "ORDER BY source, major", (key,)) if key else []
    follows = [r["at"] for r in got if r["source"] == "follows"]
    return {"follows": follows[0] if follows else "",
            "opt": sorted({r["major"] for r in got if r["source"] == "opt"}),
            "majors": len({r["major"] for r in got if r["source"] == "by_major"})}


def firm_posts(con: sqlite3.Connection, company_id: int) -> list[dict[str, Any]]:
    return rows(con, "SELECT p.id, p.title, p.saved_at FROM post_links l JOIN job_posts p "
                     "ON p.id = l.post_id WHERE l.company_id = ? ORDER BY p.id DESC",
                (company_id,))


def queue_keep_warm(con: sqlite3.Connection, today: date | None = None) -> int:
    """One keep-in-touch task for each recruiter who replied and then went quiet.

    The rule, all of it: the recruiter is active and at a firm, has written to
    you at least once (`in`), has had no touch in either direction for
    KEEP_WARM_DAYS, has no open keep-in-touch task, and is not switched off.
    A recruiter who never answered gets none: that is the follow-up's job, and
    it runs once. Returns how many tasks it added.
    """
    today = today or date.today()
    cutoff = (today - timedelta(days=KEEP_WARM_DAYS)).isoformat()
    # One transaction for the look and the create. Two requests for Today at
    # once each saw the recruiter as due and each added a task: the
    # look-then-create race this file has met before. `with con:` holds the
    # lock from the SELECT to the commit.
    with con:
        return _queue_keep_warm(con, today, cutoff)


def _queue_keep_warm(con: sqlite3.Connection, today: date, cutoff: str) -> int:
    due = rows(con, """
        SELECT p.id, p.company_id FROM contacts p
        WHERE p.dropped_at = '' AND p.company_id IS NOT NULL
          AND p.id NOT IN (SELECT contact_id FROM keep_warm_off)
          AND EXISTS (SELECT 1 FROM interactions i WHERE i.contact_id = p.id
                      AND i.direction = 'in' AND i.channel != 'system')
          AND (SELECT MAX(i.at) FROM interactions i WHERE i.contact_id = p.id
               AND i.channel != 'system') <= ?
          AND NOT EXISTS (SELECT 1 FROM tasks t WHERE t.contact_id = p.id
                          AND t.kind = 'keep_warm' AND t.done_at IS NULL)""", (cutoff,))
    for p in due:
        add_task(con, p["company_id"], "keep_warm", due=today, contact_id=p["id"])
    return len(due)


def profile_gaps(p: dict[str, Any]) -> list[str]:
    """What is still missing before a first outreach — the guide's "fix your
    materials once, not after the tenth rejection"."""
    return [step["label"] for step in profile_checklist(p) if not step["done"]]


def profile_checklist(p: dict[str, Any]) -> list[dict[str, Any]]:
    """Every material, in the order a recruiter asks, and whether you have it.
    `profile_gaps` is the not-done half of this list; keep them one list."""
    want = {"blurb": "an about-me blurb", "role": "the role you are targeting",
            # The first message reads it; without it "ready" showed over a draft
            # that still said [where you can work].
            "location_pref": "where you can work",
            "availability": "your availability", "rate": "your rate",
            "salary": "your salary expectation", "resume_path": "a tailored resume"}
    steps = [{"field": field, "label": label, "done": bool((p.get(field) or "").strip())}
             for field, label in want.items()]
    # A resume that still holds "[X]%" is not ready, whatever its path says.
    holes = PLACEHOLDER_RE.findall(p.get("resume_text") or "")
    if holes:
        resume = next(s for s in steps if s["field"] == "resume_path")
        resume["done"] = False
        resume["label"] = f"a tailored resume with no {holes[0]} left in it"
    steps.append({"field": "references_ready", "label": "references ready to send",
                  "done": bool(p.get("references_ready"))})
    return steps

