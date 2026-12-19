# `src/staffing/db/` — storage

| Change | File |
|---|---|
| A new table, a new column, a migration, backups, opening a file | `schema.py` |
| The connection lock (`LockedConnection`) | `schema.py` |
| A query more than one caller needs: companies, tasks, contacts, interactions, research, profile, resume, keep-in-touch | `queries.py` (a route's own SQL sits in its file under `routes/`) |
| What the rest of the app imports | `__init__.py` (re-exports only) |

## The rules worth reading twice

**A new COLUMN is appended to `MIGRATIONS`; a new TABLE goes in `SCHEMA` alone.**
`connect()` runs `executescript(SCHEMA)` **before** `migrate()`, and
`CREATE TABLE IF NOT EXISTS` does reach a database that already exists — so a
new table lands and a new column never will. Putting one table in both raised
"table already exists" on every start. An entry's **index is the `user_version`
already recorded** in databases that ran it: append only, never edit or reorder.
A rebuild needs foreign keys off, because `DROP TABLE` fires the parent's
`ON DELETE` actions and would blank `tasks.contact_id`.

**One `sqlite3.Connection` is shared across the thread pool, and that needs our
own lock.** Serialized SQLite says nothing about the Python module's state: two
threads on one Connection raise `InterfaceError: bad parameter or other API
misuse`, which cost 1 pair in 15 on the Draft button. `LockedConnection` takes a
re-entrant lock per statement and holds it across a whole `with con:`; `rows()`
and `one()` hold it across execute **and** fetch. Never hold it across a network
wait. Any look-then-create is a race under it — `get_profile()` needed
`INSERT OR IGNORE`, and it only ever failed on a brand-new database.

**Patch a name where it is READ, not where it is re-exported.** `__init__.py`
re-exports `MIGRATIONS`, but `migrate()` closes over the list in `schema.py`, so
`monkeypatch.setattr(db, "MIGRATIONS", …)` changes only the alias and the
migration silently never runs.

**Anything touching the schema is proved against a COPY of the real database**
before it is believed: counts, tier mix, `PRAGMA integrity_check` and
`PRAGMA foreign_key_check` before and after. The unit tests use two-row
fixtures; they cannot tell you a migration is safe for the file that matters.
