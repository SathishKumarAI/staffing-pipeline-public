"""A contact's identity is its LinkedIn URL, so anything else must not become one.

The bug this exists to prevent: LinkedIn's search side panel shows a profile
while the address bar still reads the *search* URL — the same string for every
person on the page. Sent as `profile_url`, the second recruiter captured from
one search would match the first and overwrite them. Silently: one row, wrong
name, and the first recruiter simply gone.
"""

from __future__ import annotations

import sqlite3

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.contacts import profile_url
from tests.test_importer_and_api import _workbook

SEARCH = "https://www.linkedin.com/search/results/people/?keywords=recruiter"


@pytest.mark.parametrize("raw, want", [
    ("https://www.linkedin.com/in/dana-lee", "https://www.linkedin.com/in/dana-lee"),
    ("https://www.linkedin.com/in/dana-lee/", "https://www.linkedin.com/in/dana-lee"),
    ("https://www.linkedin.com/in/dana-lee?trk=x", "https://www.linkedin.com/in/dana-lee"),
    ("https://www.linkedin.com/in/dana-lee/details/experience/",
     "https://www.linkedin.com/in/dana-lee"),
    ("https://www.linkedin.com/in/dana-lee#top", "https://www.linkedin.com/in/dana-lee"),
    # not one person: these must all collapse to "no URL"
    (SEARCH, ""),
    ("https://www.linkedin.com/feed/", ""),
    ("https://www.linkedin.com/company/motion/", ""),
    ("https://www.linkedin.com/in/", ""),
    ("", ""),
    (None, ""),
])
def test_only_a_persons_own_url_survives_as_identity(raw, want):
    assert profile_url(raw) == want


def test_the_same_profile_reached_two_ways_is_one_contact():
    """A tab opened on the experience sub-page and one opened plainly are the
    same person; matching on the raw string would file them twice."""
    assert (profile_url("https://www.linkedin.com/in/dana-lee/details/skills/")
            == profile_url("https://www.linkedin.com/in/dana-lee?originalSubdomain=uk"))


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def _capture(client, name, url):
    return client.post("/api/capture",
                       content=f'{{"name":"{name}","company":"Motion Recruitment",'
                               f'"profile_url":"{url}"}}',
                       headers={"Content-Type": "text/plain"})


def test_two_people_captured_from_one_search_page_stay_two_people(client):
    """The regression. Both carry the search URL; neither may overwrite the other."""
    assert _capture(client, "Dana Lee", SEARCH).status_code == 200
    assert _capture(client, "Sam Ortiz", SEARCH).status_code == 200

    people = client.get("/api/contacts").json()
    assert sorted(p["name"] for p in people) == ["Dana Lee", "Sam Ortiz"]
    assert all(p["profile_url"] == "" for p in people)


def test_the_same_person_captured_twice_is_still_updated_not_duplicated(client):
    _capture(client, "Dana Lee", "https://www.linkedin.com/in/dana-lee")
    r = _capture(client, "Dana R. Lee", "https://www.linkedin.com/in/dana-lee/?trk=nav")
    assert r.json()["created"] is False

    people = client.get("/api/contacts").json()
    assert len(people) == 1 and people[0]["name"] == "Dana R. Lee"


def test_capturing_the_same_person_twice_does_not_queue_a_second_outreach(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    _capture(client, "Dana Lee", "https://www.linkedin.com/in/dana-lee")
    _capture(client, "Dana Lee", "https://www.linkedin.com/in/dana-lee")
    outreach = [t for t in client.get("/api/tasks").json() if t["kind"] == "outreach"]
    assert len(outreach) == 2                       # one per company, not three


def test_the_migration_moves_an_old_database_off_the_unique_empty_string(tmp_path):
    """Databases built before this carry `profile_url TEXT DEFAULT '' UNIQUE`,
    which allows exactly one contact with no URL. Migration 1 rebuilds the table
    and must not blank the contact off the tasks that point at it on the way."""
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
            category TEXT DEFAULT '', hq TEXT DEFAULT '', website TEXT DEFAULT '',
            linkedin TEXT DEFAULT '', founded TEXT DEFAULT '', confidence TEXT DEFAULT '',
            verified INTEGER DEFAULT 0, tier INTEGER, tier_locked INTEGER DEFAULT 0,
            priority INTEGER DEFAULT 0, status TEXT DEFAULT 'Not Started',
            board_type TEXT DEFAULT '', board_slug TEXT DEFAULT '', notes TEXT DEFAULT '',
            started_at TEXT);
        CREATE TABLE contacts (id INTEGER PRIMARY KEY,
            company_id INTEGER REFERENCES companies(id) ON DELETE SET NULL,
            name TEXT NOT NULL, title TEXT DEFAULT '',
            profile_url TEXT DEFAULT '' UNIQUE, location TEXT DEFAULT '',
            company_raw TEXT DEFAULT '', source TEXT DEFAULT 'manual',
            notes TEXT DEFAULT '', created_at TEXT NOT NULL);
        CREATE TABLE tasks (id INTEGER PRIMARY KEY,
            company_id INTEGER REFERENCES companies(id) ON DELETE CASCADE,
            contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
            kind TEXT NOT NULL, due_date TEXT NOT NULL, done_at TEXT,
            notes TEXT DEFAULT '', created_at TEXT NOT NULL);
        INSERT INTO companies (id, name, tier) VALUES (1, 'Motion Recruitment', 1);
        INSERT INTO contacts (id, company_id, name, profile_url, created_at)
            VALUES (1, 1, 'Dana Lee', '', '2026-08-18');
        INSERT INTO tasks (id, company_id, contact_id, kind, due_date, created_at)
            VALUES (1, 1, 1, 'outreach', '2026-08-19', '2026-08-18');
    """)
    con.commit()
    with pytest.raises(sqlite3.IntegrityError):     # the bug, before the fix
        con.execute("INSERT INTO contacts (name, profile_url, created_at) "
                    "VALUES ('Sam Ortiz', '', '2026-08-18')")
    con.close()

    con = db.connect(path)                          # runs migration 1

    assert con.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)
    # the second no-URL contact now fits
    con.execute("INSERT INTO contacts (name, profile_url, created_at) "
                "VALUES ('Sam Ortiz', '', '2026-08-18')")
    con.commit()
    assert db.one(con, "SELECT COUNT(*) n FROM contacts")["n"] == 2
    # and the rebuild did not fire ON DELETE SET NULL across the drop
    assert db.one(con, "SELECT contact_id FROM tasks WHERE id = 1")["contact_id"] == 1
    assert db.one(con, "SELECT name FROM contacts WHERE id = 1")["name"] == "Dana Lee"
    # a real URL is still unique
    con.execute("INSERT INTO contacts (name, profile_url, created_at) "
                "VALUES ('A', 'https://www.linkedin.com/in/x', '2026-08-18')")
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("INSERT INTO contacts (name, profile_url, created_at) "
                    "VALUES ('B', 'https://www.linkedin.com/in/x', '2026-08-18')")
