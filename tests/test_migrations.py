"""What must be true when the schema changes under a database that has your data in it.

The failure this catches is silent: `CREATE TABLE IF NOT EXISTS` does nothing to
an existing table, so without a migration runner a newly added column simply
never arrives, and the first query using it dies with "no such column" against
the only copy of your job search.
"""

from __future__ import annotations

import sqlite3

import pytest

from staffing import db

# Patched where it is READ, not where it is re-exported: `migrate()` closes over
# the list in db/schema.py, so setting `db.MIGRATIONS` changes only the alias in
# db/__init__.py and the migration never runs.
from staffing.db import schema

SHIPPED = len(db.MIGRATIONS)
NEXT = "ALTER TABLE companies ADD COLUMN owner TEXT DEFAULT ''"


@pytest.fixture
def dbfile(tmp_path):
    return tmp_path / "pipeline.db"


@pytest.fixture
def one_more(monkeypatch):
    """Pretend the next release appended a migration to the shipped list."""
    monkeypatch.setattr(schema, "MIGRATIONS", [*schema.MIGRATIONS, NEXT])


def test_a_fresh_database_is_stamped_current_and_skips_the_migrations(dbfile, monkeypatch):
    # SCHEMA already builds the current shape, so replaying migrations on top of
    # a new file would fail on "duplicate column name".
    monkeypatch.setattr(schema, "MIGRATIONS", [*schema.MIGRATIONS, NEXT])
    con = db.connect(dbfile)
    assert con.execute("PRAGMA user_version").fetchone()[0] == SHIPPED + 1
    assert not (dbfile.parent / "backups").exists()   # nothing existed to save


def test_an_existing_database_gains_the_new_column_and_keeps_its_rows(dbfile, monkeypatch):
    con = db.connect(dbfile)                          # stamped at today's version
    con.execute("INSERT INTO companies (name, tier) VALUES ('Aston Carter', 1)")
    con.commit()
    con.close()

    monkeypatch.setattr(schema, "MIGRATIONS", [*schema.MIGRATIONS, NEXT])
    con = db.connect(dbfile)

    row = db.one(con, "SELECT name, tier, owner FROM companies")
    assert row == {"name": "Aston Carter", "tier": 1, "owner": ""}
    assert con.execute("PRAGMA user_version").fetchone()[0] == SHIPPED + 1

    copies = list((dbfile.parent / "backups").glob("pipeline-*.db"))
    assert len(copies) == 1
    # the copy is a real database still holding the row, not a torn file, and it
    # is the state from *before* the migration — which is the point of taking it
    saved = sqlite3.connect(copies[0])
    assert saved.execute("SELECT name FROM companies").fetchone()[0] == "Aston Carter"
    assert [c[1] for c in saved.execute("PRAGMA table_info(companies)")].count("owner") == 0
    saved.close()


def test_reopening_does_not_migrate_or_back_up_twice(dbfile, one_more):
    db.connect(dbfile).close()                        # fresh: stamped, no backup
    db.connect(dbfile).close()                        # already current: no-op
    db.connect(dbfile).close()
    assert not (dbfile.parent / "backups").exists()


def test_backups_are_pruned_to_the_limit(dbfile):
    db.connect(dbfile).close()
    kept = []
    for i in range(5):
        # same-second stamps would collide, so name them apart by hand
        made = db.backup(dbfile, keep=3)
        made = made.rename(made.with_name(f"pipeline-2026081{i}-000000.db"))
        kept.append(made)
    db.backup(dbfile, keep=3)
    left = sorted(p.name for p in (dbfile.parent / "backups").glob("pipeline-*.db"))
    assert len(left) == 3
    assert kept[0].name not in left and kept[1].name not in left   # oldest went first


def test_backing_up_a_database_that_does_not_exist_yet_is_not_an_error(tmp_path):
    assert db.backup(tmp_path / "nothing.db") is None


def test_a_database_ahead_of_the_code_refuses_to_start(dbfile):
    """The owner's file sat at version 5 while the list held 4 (2026-12-18): the
    next migration appended would have been skipped on that file alone."""
    con = db.connect(dbfile)
    con.execute(f"PRAGMA user_version = {SHIPPED + 1}")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError, match="a migration was removed"):
        db.connect(dbfile)
