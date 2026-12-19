"""The shape of the database, and how a file is opened and moved forward.

Owns `SCHEMA`, `MIGRATIONS`, backups, and `connect()`. Owns no query about your
job search — those are in `queries.py`.

The one rule worth reading twice: `connect()` runs `executescript(SCHEMA)`
BEFORE `migrate()`, and `CREATE TABLE IF NOT EXISTS` reaches a database that
already exists. So a new TABLE belongs in SCHEMA alone, and MIGRATIONS is for
what that cannot do to a table already there — a new column, a dropped
constraint, a rebuild.
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from ..constants import APP_DIR, BACKUPS_KEPT, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    category    TEXT DEFAULT '',
    hq          TEXT DEFAULT '',
    website     TEXT DEFAULT '',
    linkedin    TEXT DEFAULT '',
    founded     TEXT DEFAULT '',
    confidence  TEXT DEFAULT '',
    verified    INTEGER DEFAULT 0,     -- the spreadsheet's green/yellow split
    tier        INTEGER,               -- suggested on import, yours to override
    tier_locked INTEGER DEFAULT 0,     -- 1 once you set it by hand
    priority    INTEGER DEFAULT 0,     -- your 1-3 hand score
    status      TEXT DEFAULT 'Not Started',
    board_type  TEXT DEFAULT '',       -- greenhouse | lever | ashby | smartrecruiters
    board_slug  TEXT DEFAULT '',
    -- The day their careers page was read, whatever it turned up. Three states,
    -- one column: '' is "nobody has looked", a date with no board_type is
    -- "looked, they name none", a date with one is "found". Two states would
    -- make "we did not look" and "they have no board" identical, which is the
    -- same lie in a different place.
    board_checked TEXT DEFAULT '',
    notes       TEXT DEFAULT '',
    started_at  TEXT                   -- when this company entered the weekly queue
);

CREATE TABLE IF NOT EXISTS contacts (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER REFERENCES companies(id) ON DELETE SET NULL,
    name        TEXT NOT NULL,
    title       TEXT DEFAULT '',
    -- Uniqueness lives in idx_contacts_url below, not here: an inline UNIQUE
    -- would also apply to '', letting only one contact ever lack a URL.
    profile_url TEXT DEFAULT '',
    location    TEXT DEFAULT '',
    email       TEXT DEFAULT '',
    phone       TEXT DEFAULT '',
    -- Not their calendar: a booking link they published. You cannot read
    -- somebody else's calendar and this app will not pretend to.
    scheduling_link TEXT DEFAULT '',
    company_raw TEXT DEFAULT '',       -- what LinkedIn said, before matching
    source      TEXT DEFAULT 'manual', -- manual | bookmarklet | crm-import
    notes       TEXT DEFAULT '',
    created_at  TEXT NOT NULL,
    -- Dropped: a recruiter you have decided not to work with. Not a delete,
    -- and not an edit to anything else about them. The row keeps its address,
    -- its number, its contact_points, its history and its tasks, exactly as
    -- they were, so restoring hands all of it back — the same reason an
    -- exclusion is a filter on `companies` rather than a change to one, and the
    -- same reason a bounced address is marked instead of removed.
    --
    -- Deleting them instead would lose the one thing worth keeping: that you
    -- already looked at this person and said no. Without it you meet the same
    -- address again in six weeks and write to it again.
    dropped_at  TEXT DEFAULT '',       -- '' is active; a date is dropped
    drop_reason TEXT DEFAULT '',       -- one of constants.DROP_REASONS
    drop_note   TEXT DEFAULT ''        -- your words, optional
);

CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER REFERENCES companies(id) ON DELETE CASCADE,
    contact_id  INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    kind        TEXT NOT NULL,
    due_date    TEXT NOT NULL,
    done_at     TEXT,
    notes       TEXT DEFAULT '',
    created_at  TEXT NOT NULL
);

-- Guide section 7: the answers recruiters ask for in the first two minutes.
-- One row, because there is one of you. Inconsistent answers across firms cost
-- you credibility, so they live in one place and get pasted from here.
CREATE TABLE IF NOT EXISTS profile (
    id            INTEGER PRIMARY KEY CHECK (id = 1),
    blurb         TEXT DEFAULT '',   -- the 2-3 sentence "about me"
    role          TEXT DEFAULT '',   -- what you are targeting
    years         TEXT DEFAULT '',
    differentiator TEXT DEFAULT '',
    location_pref TEXT DEFAULT '',   -- city / remote / hybrid
    availability  TEXT DEFAULT '',   -- "two weeks from offer", a date, "immediate"
    rate          TEXT DEFAULT '',   -- contract rate, written down once
    salary        TEXT DEFAULT '',   -- full-time expectation, same reason
    resume_path   TEXT DEFAULT '',   -- the tailored resume for this field
    references_ready INTEGER DEFAULT 0,
    updated_at    TEXT DEFAULT ''
);

-- The resume's words, pasted, for the keyword check on My materials. A file
-- path cannot be compared with a job post; text can. Its own table and not a
-- profile column: a column needs a migration, and that migration raised
-- "duplicate column" on a database old enough to have no profile table yet.
CREATE TABLE IF NOT EXISTS resume (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    text       TEXT DEFAULT '',
    updated_at TEXT DEFAULT ''
);

-- Job posts you checked your resume against, kept so one can be checked again
-- after the resume changes. The same text twice is one row.
CREATE TABLE IF NOT EXISTS job_posts (
    id       INTEGER PRIMARY KEY,
    title    TEXT DEFAULT '',     -- its first line, to tell them apart
    text     TEXT NOT NULL UNIQUE,
    saved_at TEXT DEFAULT ''
);

-- Open roles read from the firms' own job boards, kept so they can be searched
-- and so a role can be told from one seen last week. A cache of what the boards
-- publish: `open` goes to 0 when a refresh no longer finds the role.
CREATE TABLE IF NOT EXISTS roles (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title       TEXT NOT NULL,
    location    TEXT DEFAULT '',
    url         TEXT NOT NULL UNIQUE,
    description TEXT DEFAULT '',
    posted      TEXT DEFAULT '',     -- as the board states it
    first_seen  TEXT DEFAULT '',     -- the day a refresh first found it
    last_seen   TEXT DEFAULT '',
    open        INTEGER DEFAULT 1
);

-- Which task was made from which role, so a role cannot be queued twice and
-- the Roles list can say "applying" or "applied". Its own table: `roles` and
-- `tasks` both exist in databases already, and a new column on either is a
-- migration that an older database can fail.
CREATE TABLE IF NOT EXISTS role_tasks (
    role_id INTEGER PRIMARY KEY REFERENCES roles(id) ON DELETE CASCADE,
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE
);

-- Every change made through the API, for reading later. What is in a row and
-- what is deliberately not (no body, no query string) is in `activity.py`.
CREATE TABLE IF NOT EXISTS activity (
    id     INTEGER PRIMARY KEY,
    at     TEXT NOT NULL,        -- UTC, ISO 8601
    level  TEXT NOT NULL,        -- info | warn | error
    area   TEXT NOT NULL,        -- the part of the app: tasks, roles, profile
    method TEXT NOT NULL,
    path   TEXT NOT NULL,
    status INTEGER NOT NULL,
    ms     INTEGER NOT NULL,
    what   TEXT NOT NULL         -- one sentence
);
CREATE INDEX IF NOT EXISTS idx_activity_level ON activity(level);

-- Where a firm sent you. One row per client per firm. Why it is a table
-- and what the double-submission check can and cannot prove is in
-- `routes/submissions.py`.
CREATE TABLE IF NOT EXISTS submissions (
    id         INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    client     TEXT NOT NULL,
    role       TEXT DEFAULT '',
    rate       TEXT DEFAULT '',
    day        TEXT NOT NULL,
    outcome    TEXT DEFAULT ''      -- '' | interview | rejected | offer | withdrawn
);

-- Which firm a kept job post belongs to. A link table, not a column on
-- `job_posts`, which exists in databases already.
CREATE TABLE IF NOT EXISTS post_links (
    post_id    INTEGER PRIMARY KEY REFERENCES job_posts(id) ON DELETE CASCADE,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE
);

-- A recruiter you asked the app not to queue keep-in-touch tasks for. A row is
-- "off"; no row is "on", so restoring is deleting one row and nothing else.
CREATE TABLE IF NOT EXISTS keep_warm_off (
    contact_id INTEGER PRIMARY KEY REFERENCES contacts(id) ON DELETE CASCADE
);

-- The terms of an offer, one per submission whose outcome is `offer`.
CREATE TABLE IF NOT EXISTS offers (
    submission_id INTEGER PRIMARY KEY REFERENCES submissions(id) ON DELETE CASCADE,
    pay      REAL NOT NULL,        -- dollars: per hour, or per year
    basis    TEXT NOT NULL,        -- hourly | salary
    terms    TEXT DEFAULT '',      -- W2 | C2C | 1099 | full time
    benefits TEXT DEFAULT ''
);

-- What a contact is to you, when they are not a recruiter. No row means
-- recruiter, which is what all of them were before this table.
CREATE TABLE IF NOT EXISTS contact_kinds (
    contact_id INTEGER PRIMARY KEY REFERENCES contacts(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL
);

-- Which resume file went with a submission. Three versions of a resume and
-- no note of which one a client holds is a question in an interview.
CREATE TABLE IF NOT EXISTS submission_resume (
    submission_id INTEGER PRIMARY KEY REFERENCES submissions(id) ON DELETE CASCADE,
    resume        TEXT NOT NULL
);

-- A job you are going for. Its own record, because a task hangs on a firm and
-- two roles at one firm were one line. Never deleted: `closed` is a stage.
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role_id     INTEGER REFERENCES roles(id) ON DELETE SET NULL,   -- when it came from Roles
    title       TEXT NOT NULL,
    url         TEXT DEFAULT '',     -- https only: it becomes a link
    description TEXT DEFAULT '',
    stage       TEXT NOT NULL DEFAULT 'saved',   -- constants.JOB_STAGES
    resume      TEXT DEFAULT '',     -- the file that went
    notes       TEXT DEFAULT '',
    saved_at    TEXT NOT NULL,
    applied_at  TEXT DEFAULT ''      -- written once, the first time it is applied
);

-- One interview round of a job: the day, the kind, who, and what you wrote after.
CREATE TABLE IF NOT EXISTS job_rounds (
    id     INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    day    TEXT NOT NULL,
    kind   TEXT NOT NULL,            -- constants.ROUND_KINDS
    who    TEXT DEFAULT '',
    notes  TEXT DEFAULT ''
);

-- Every touch, in both directions. A task says what you meant to do; this says
-- what actually happened, which is the only way to answer "have they gone quiet".
CREATE TABLE IF NOT EXISTS interactions (
    id          INTEGER PRIMARY KEY,
    company_id  INTEGER REFERENCES companies(id) ON DELETE CASCADE,
    contact_id  INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    -- The day it HAPPENED, which is yours to set: you log Tuesday's call on
    -- Thursday. `created_at` is when the row was written. Folding the two into
    -- one field makes every "quiet for N days" number wrong by the lag.
    at          TEXT NOT NULL,
    channel     TEXT NOT NULL,     -- linkedin | email | phone | meeting | portal | system
    -- 'out' is you, 'in' is them, '-' is the app writing its own history.
    -- Without this column there is no difference between "I wrote to them
    -- eleven days ago" and "we spoke eleven days ago", and only one is a
    -- reason to follow up.
    direction   TEXT NOT NULL,
    body        TEXT DEFAULT '',
    created_at  TEXT NOT NULL
);

-- Categories you do not work. A filter on what gets SUGGESTED, never a change to
-- a company row: excluding is not triage, so un-excluding restores the firm with
-- your tier, priority, status and notes exactly as they were. Category rather
-- than company, because the next re-import brings new firms in the same
-- category and they must be excluded too.
CREATE TABLE IF NOT EXISTS exclusions (
    category TEXT PRIMARY KEY,      -- matched case-insensitively, as shown in the table
    at       TEXT NOT NULL,
    reason   TEXT DEFAULT ''
);

-- What was published about a firm, exactly as published: title, publisher, date,
-- link. No summary and no sentiment — a generated "here is what is going on at
-- Acme" is a fact you did not read, in a message to the people who would know.
-- Every other way to reach one person. A recruiter does not have "an email":
-- they have a work address and a personal one, a desk line and a mobile, and
-- when they move firms the work address dies and the mobile does not. A single
-- column cannot hold that, and overwriting it loses the one that still works.
--
-- The PRIMARY email and phone stay on `contacts`, because the list, the
-- filters, the sorts and the export all read them and a join for the common
-- case buys nothing. This table holds the others.
--
-- `status` is the point of the whole thing: an address that bounced is not the
-- same as one you have not tried, and deleting it means you will find it again
-- in six months and try it again. Keep it, mark it, move on.
CREATE TABLE IF NOT EXISTS contact_points (
    id         INTEGER PRIMARY KEY,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,              -- email | phone | linkedin | booking | other
    value      TEXT NOT NULL,
    label      TEXT DEFAULT '',            -- work, personal, mobile, direct, old firm…
    status     TEXT NOT NULL DEFAULT 'current',   -- current | old | bounced
    notes      TEXT DEFAULT '',
    added_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_points_contact ON contact_points(contact_id, kind);
-- One person cannot hold the same address twice. Values are normalised before
-- they get here, so this is a real duplicate rather than a formatting one.
CREATE UNIQUE INDEX IF NOT EXISTS idx_points_unique
    ON contact_points(contact_id, kind, value);

-- `pinned` is the only judgement in the table, and it is yours.
CREATE TABLE IF NOT EXISTS research (
    id           INTEGER PRIMARY KEY,
    company_id   INTEGER REFERENCES companies(id) ON DELETE CASCADE,
    contact_id   INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    source_url   TEXT NOT NULL,
    title        TEXT DEFAULT '',
    publisher    TEXT DEFAULT '',
    query        TEXT DEFAULT '',      -- the search that found it; shown on person rows
    published_at TEXT DEFAULT '',      -- what the feed said; '' when it said nothing
    retrieved_at TEXT NOT NULL,        -- drives the 24h cache and "as of" in the UI
    pinned       INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(done_at, due_date);
CREATE UNIQUE INDEX IF NOT EXISTS idx_research_target
    ON research(company_id, source_url);
CREATE INDEX IF NOT EXISTS idx_interactions_company ON interactions(company_id, at);
CREATE INDEX IF NOT EXISTS idx_interactions_contact ON interactions(contact_id, at);
CREATE INDEX IF NOT EXISTS idx_contacts_company ON contacts(company_id);
-- One row per real LinkedIn profile, any number with no URL at all.
CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_url
    ON contacts(profile_url) WHERE profile_url != '';

-- Lists of firms from outside the workbook (`firmlists.py`): LinkedIn's Company
-- Follows export, and the employers-by-major workbook. Marks, never edits: a
-- firm is matched by `name_key` when it is shown, and nothing writes to
-- `companies` from here. `staffing lists` replaces one source's rows at a time.
CREATE TABLE IF NOT EXISTS firm_lists (
    source   TEXT NOT NULL,     -- follows | opt | by_major
    name     TEXT NOT NULL,     -- as the list spells it
    name_key TEXT NOT NULL,     -- firmlists.name_key(name)
    major    TEXT DEFAULT '',
    at       TEXT DEFAULT ''    -- the day you followed, as LinkedIn wrote it
);
CREATE INDEX IF NOT EXISTS idx_firm_lists_key ON firm_lists(name_key, source);

-- Your settings (`settings.py` holds the keys, defaults and checks). One row per
-- key you changed; a key with no row is its default. JSON, so a number stays one.
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Your note for one day (`routes/journal.py`). What got done that day is not
-- stored here: it is read from tasks, interactions and jobs, so it cannot drift.
-- The Status screen's checklist items you ticked (ids from web/checklist.json).
CREATE TABLE IF NOT EXISTS checklist_done (
    item TEXT PRIMARY KEY,
    at   TEXT NOT NULL
);

-- People you are building connections with (`routes/connections.py`): alumni,
-- informational interviews, referrals. No firm needed; a follow-up is next_on.
CREATE TABLE IF NOT EXISTS connections (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    how         TEXT NOT NULL DEFAULT 'other',
    company     TEXT NOT NULL DEFAULT '',
    profile_url TEXT NOT NULL DEFAULT '',
    met_on      TEXT NOT NULL DEFAULT '',
    next_on     TEXT NOT NULL DEFAULT '',
    learned     TEXT NOT NULL DEFAULT '',
    done        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL
);

-- One practice answer (`routes/practice.py`): the skill or question it answers,
-- and what you wrote. Kept as written; the Journal counts them by day.
CREATE TABLE IF NOT EXISTS practice (
    id         INTEGER PRIMARY KEY,
    day        TEXT NOT NULL,
    skill      TEXT NOT NULL DEFAULT '',
    question   TEXT NOT NULL DEFAULT '',
    answer     TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS journal (
    day        TEXT PRIMARY KEY,    -- YYYY-MM-DD, today or earlier
    note       TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
"""

PROFILE_FIELDS = ["blurb", "role", "years", "differentiator", "location_pref",
                  "availability", "rate", "salary", "resume_path", "references_ready"]

# Schema changes made AFTER a database already exists in the wild. Append only.
#
# SCHEMA above builds a *fresh* database at the current shape. It cannot update
# an existing one: `CREATE TABLE IF NOT EXISTS` does nothing at all to a table
# that is already there, so a new COLUMN added to `companies` would never reach
# the database holding your 200 real rows — it would simply start raising
# "no such column" on every query. That is what this list is for:
#
#     MIGRATIONS = ["ALTER TABLE companies ADD COLUMN owner TEXT DEFAULT ''"]
#
# The index of an entry IS the `user_version` recorded in every database that
# has run it, so never edit, reorder or delete a shipped entry — only append.
# Each runs inside `executescript`, so several statements per entry are fine.
MIGRATIONS: list[str] = [
    # 1. `profile_url TEXT DEFAULT '' UNIQUE` means only ONE contact may ever
    #    have no URL, because '' collides with ''. That is fine while every
    #    capture carries a LinkedIn URL and wrong the moment one does not — and
    #    a capture from a search side panel legitimately has none. SQLite cannot
    #    drop an inline constraint, so the table is rebuilt and the uniqueness
    #    moved to a partial index that ignores the empty string.
    """
    CREATE TABLE contacts_rebuilt (
        id          INTEGER PRIMARY KEY,
        company_id  INTEGER REFERENCES companies(id) ON DELETE SET NULL,
        name        TEXT NOT NULL,
        title       TEXT DEFAULT '',
        profile_url TEXT DEFAULT '',
        location    TEXT DEFAULT '',
        company_raw TEXT DEFAULT '',
        source      TEXT DEFAULT 'manual',
        notes       TEXT DEFAULT '',
        created_at  TEXT NOT NULL
    );
    INSERT INTO contacts_rebuilt (id, company_id, name, title, profile_url, location,
                                  company_raw, source, notes, created_at)
        SELECT id, company_id, name, title, profile_url, location,
               company_raw, source, notes, created_at FROM contacts;
    DROP TABLE contacts;
    ALTER TABLE contacts_rebuilt RENAME TO contacts;
    CREATE UNIQUE INDEX idx_contacts_url ON contacts(profile_url) WHERE profile_url != '';
    CREATE INDEX idx_contacts_company ON contacts(company_id);
    """,
    # 2. The careers-page scan needs to distinguish "nobody has looked at this
    #    firm" from "we looked and they name no board". A new COLUMN is exactly
    #    what SCHEMA cannot deliver to the database that already holds the 200
    #    rows, so it belongs here — unlike the `research` TABLE beside it, which
    #    `CREATE TABLE IF NOT EXISTS` does reach.
    "ALTER TABLE companies ADD COLUMN board_checked TEXT DEFAULT ''",
    # 3. A contact had a LinkedIn URL and nothing else you could reach them by.
    #    Every real source of recruiters — an email signature, a job post, the
    #    imported spreadsheets — carries an address and usually a phone, and
    #    they had nowhere to go, so they were being thrown away at the door.
    #    `scheduling_link` is the honest version of "their calendar": you cannot
    #    read somebody's calendar, but they publish a booking link and it is
    #    worth keeping next to them.
    """
    ALTER TABLE contacts ADD COLUMN email TEXT DEFAULT '';
    ALTER TABLE contacts ADD COLUMN phone TEXT DEFAULT '';
    ALTER TABLE contacts ADD COLUMN scheduling_link TEXT DEFAULT '';
    CREATE INDEX IF NOT EXISTS idx_contacts_email ON contacts(email) WHERE email != '';
    """,
    # 4. Dropping a recruiter. Three COLUMNS on a table that already holds 505
    #    real rows, which is exactly what SCHEMA above cannot deliver — it only
    #    ever reaches a database being created. Every existing row defaults to
    #    dropped_at = '', which is the active state, so this migration changes
    #    nothing about anybody until you drop someone.
    #
    #    The index is partial, on the dropped rows only: the common query is
    #    "everyone who is NOT dropped", which reads the whole table anyway, and
    #    an index over 505 rows that are almost all '' would earn nothing.
    """
    ALTER TABLE contacts ADD COLUMN dropped_at TEXT DEFAULT '';
    ALTER TABLE contacts ADD COLUMN drop_reason TEXT DEFAULT '';
    ALTER TABLE contacts ADD COLUMN drop_note TEXT DEFAULT '';
    CREATE INDEX IF NOT EXISTS idx_contacts_dropped
        ON contacts(dropped_at) WHERE dropped_at != '';
    """,
    # 5 (2026-12-12): `ALTER TABLE profile ADD COLUMN resume_text` shipped in
    #    this slot and was taken out the same day: the resume became its own
    #    table, `resume`, because an old database may lack `profile` (CLAUDE.md,
    #    "A column on a table that old databases may lack"). The owner's file
    #    had already run it: user_version 5, with an unused profile.resume_text.
    #    With this slot gone the list held 4, and the NEXT migration, index 5,
    #    would have been skipped on that one file alone, silently. Found
    #    2026-12-18 by counting the real database. The slot stays and does
    #    nothing. Never reuse it.
    "SELECT 1",
    # A new *table* does NOT belong here — see below.
]

# `interactions` (2026-08-20) was written as migration 2 first, and that was
# wrong in a way worth recording. `connect()` runs `executescript(SCHEMA)` before
# `migrate()`, and SCHEMA's `CREATE TABLE IF NOT EXISTS` DOES reach a database
# that already exists — so by the time the migration ran, the table was there and
# the plain `CREATE TABLE` raised "table interactions already exists" on every
# start. `tests/test_contact_identity.py` caught it against a version-0 database,
# which is what the real one still is.
#
# So: a new TABLE goes in SCHEMA alone. MIGRATIONS is for what
# `CREATE TABLE IF NOT EXISTS` cannot do to an existing table — a new COLUMN, a
# dropped constraint, a rebuild.


def backup(path: Path | str = DB_PATH, keep: int = BACKUPS_KEPT) -> Path | None:
    """Copy the database aside before anything that rewrites it. Returns the copy.

    Uses SQLite's own backup API rather than copying the file: a plain copy taken
    while the server is mid-write is a torn database, which is worse than no
    backup because it looks like one. Returns None when there is nothing to save
    yet.
    """
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return None
    into = path.parent / "backups"
    into.mkdir(parents=True, exist_ok=True)
    dest = into / f"{path.stem}-{datetime.now():%Y%m%d-%H%M%S}.db"
    src = sqlite3.connect(path)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    # Names sort chronologically because the stamp is fixed-width, so the oldest
    # are simply the front of the list.
    for old in sorted(into.glob(f"{path.stem}-*.db"))[:-keep]:
        old.unlink()
    return dest


def migrate(con: sqlite3.Connection, path: Path | str | None = None) -> int:
    """Bring an existing database up to the current schema. Returns its version.

    Backs up first, and only when there is actually work to do — a no-op start
    must not spend a backup slot on every launch.
    """
    at = con.execute("PRAGMA user_version").fetchone()[0]
    if at > len(MIGRATIONS):
        # A file ahead of this code ran a migration this code does not have.
        # Carrying on would skip the next one appended here; see migration 5.
        raise RuntimeError(f"database is at schema version {at}, this code knows "
                           f"{len(MIGRATIONS)}; a migration was removed from MIGRATIONS")
    if at == len(MIGRATIONS):
        return at
    if path is not None:
        backup(path)
    # SQLite's documented table-rebuild procedure. Foreign keys must be off:
    # DROP TABLE fires the parent's ON DELETE actions, so dropping `contacts`
    # with them on would run ON DELETE SET NULL and blank the contact off every
    # task on the way past.
    con.execute("PRAGMA foreign_keys = OFF")
    try:
        for version, sql in enumerate(MIGRATIONS[at:], start=at + 1):
            con.executescript(sql)
            # PRAGMA takes no placeholder; `version` is an int from enumerate.
            con.execute(f"PRAGMA user_version = {version}")
        con.commit()
        broken = con.execute("PRAGMA foreign_key_check").fetchall()
        if broken:
            raise RuntimeError(
                f"migration left {len(broken)} broken references; the database before it "
                f"is in the backups folder beside it")
    finally:
        con.execute("PRAGMA foreign_keys = ON")
    return len(MIGRATIONS)


class LockedConnection(sqlite3.Connection):
    """One connection, shared across the API's thread pool, serialised here.

    The comment that used to sit in `connect()` said SQLite's serialized mode
    made the sharing safe and that the per-thread guard was Python's rather
    than the database's. **That was wrong, and it was costing real clicks.**
    Two requests issuing statements on the same `Connection` object at the same
    moment raise `InterfaceError: bad parameter or other API misuse` — the
    file-level locking SQLite does says nothing about the module's own state.

    Measured 2026-09-25: the Draft button fetches its two drafts with one
    `Promise.all`, so it makes exactly this pair of parallel requests, and one
    of every fifteen pairs returned a 500. On screen that is a button that
    usually works — the worst kind of broken.

    The lock is re-entrant and covers issuing statements and the transaction
    block, so `with con:` in one thread cannot interleave with another's. It
    does **not** cover network work: the routes that fetch job boards, news and
    model scores hold no lock while they wait, which is the reason this is here
    rather than a lock around the whole request.

    ponytail: one lock, one connection, fine for one person on loopback — the
    upgrade path is a connection per request, and it only becomes necessary if
    this ever serves more than one person, which `CLAUDE.md` forbids anyway.
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.lock = threading.RLock()

    def execute(self, *a, **kw):                    # noqa: D102
        with self.lock:
            return super().execute(*a, **kw)

    def executemany(self, *a, **kw):                # noqa: D102
        with self.lock:
            return super().executemany(*a, **kw)

    def executescript(self, *a, **kw):              # noqa: D102
        with self.lock:
            return super().executescript(*a, **kw)

    def commit(self) -> None:                       # noqa: D102
        with self.lock:
            super().commit()

    def rollback(self) -> None:                     # noqa: D102
        with self.lock:
            super().rollback()

    def __enter__(self):
        # Held for the whole transaction, not per statement: `with con:` exists
        # so that a multi-write route lands whole or not at all, and a lock
        # released between its statements would let another thread commit in
        # the middle of it.
        self.lock.acquire()
        try:
            return super().__enter__()
        except BaseException:
            self.lock.release()
            raise

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.lock.release()


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    path = Path(path)
    if path.parent != Path("."):
        path.parent.mkdir(parents=True, exist_ok=True)
    # The API answers on a thread pool, so one connection is shared across
    # threads — see LockedConnection for why that needs a lock of our own.
    con = sqlite3.connect(path, check_same_thread=False, factory=LockedConnection)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    fresh = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' "
                        "AND name = 'companies'").fetchone() is None
    con.executescript(SCHEMA)
    if fresh:
        # SCHEMA already built the current shape, so a new database is done —
        # replaying the migrations on top of it would fail on the first
        # "column already exists".
        con.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")
        con.commit()
    else:
        migrate(con, path)
    return con


def ensure_app_dir() -> Path:
    """Where the database and its backups live. Here rather than with the
    queries: it is about the file, not about your job search."""
    APP_DIR.mkdir(parents=True, exist_ok=True)
    return APP_DIR
