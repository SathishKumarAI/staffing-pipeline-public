"""Reading serai's output in: it may add firms, and it may not touch your work.

The records here are shaped exactly like the ones serai's own `company_registry.py`
writes — `company_slug` / `source` / `board_token` / `enabled`, plus the optional
`company_name`, `board_url` and `discovered_at` it carries through.
"""

from __future__ import annotations

import json

import pytest

from staffing import cli, db, serai

ACTIVE = [
    {"company_slug": "acme-staffing", "source": "greenhouse", "board_token": "acmeco",
     "enabled": True, "discovered_at": "2026-08-01T10:00:00+00:00"},
    {"company_slug": "beta-talent", "source": "lever", "board_token": "betatalent",
     "enabled": True, "company_name": "Beta Talent Partners"},
    {"company_slug": "gamma", "source": "workday", "workday_host": "gamma",
     "workday_site": "careers", "enabled": True},
    {"company_slug": "switched-off", "source": "greenhouse", "board_token": "off",
     "enabled": False},
]

DISCOVERED = {
    "greenhouse::deltaco": {"company_slug": "delta-search", "source": "greenhouse",
                            "board_token": "deltaco",
                            "board_url": "https://job-boards.greenhouse.io/deltaco",
                            "status": "pending_company_review"},
}


@pytest.fixture
def files(tmp_path):
    (tmp_path / "active_companies.json").write_text(json.dumps(ACTIVE), encoding="utf-8")
    (tmp_path / "discovered_companies.json").write_text(json.dumps(DISCOVERED), encoding="utf-8")
    return tmp_path


def run(path, db_path, field="it"):
    return cli.main(["--db", str(db_path), "serai", str(path), "--field", field])


def test_both_of_serais_files_are_read(files, tmp_path):
    """The picks file is a list and the candidates file is a dict. Handing this
    the wrong one must not be a silent no-op."""
    picks = serai.read_companies(files / "active_companies.json")
    assert [c["name"] for c in picks] == ["Acme Staffing", "Beta Talent Partners", "Gamma"]
    assert "its picks" in picks[0]["notes"]

    candidates = serai.read_companies(files / "discovered_companies.json")
    assert [c["name"] for c in candidates] == ["Delta Search"]
    assert "not yet reviewed" in candidates[0]["notes"], "a candidate must not read as a pick"


def test_a_file_that_is_not_serais_is_refused(tmp_path):
    """Reading zero companies out of the wrong JSON would report a clean run
    that imported nothing."""
    (tmp_path / "wrong.json").write_text('[{"name": "Acme"}]', encoding="utf-8")
    with pytest.raises(ValueError, match="no serai records"):
        serai.read_companies(tmp_path / "wrong.json")
    (tmp_path / "worse.json").write_text('"just a string"', encoding="utf-8")
    with pytest.raises(ValueError, match="neither serai file"):
        serai.read_companies(tmp_path / "worse.json")


def test_a_board_this_tool_cannot_fetch_is_not_stored_as_one(files, tmp_path):
    """A `board_type` we have no fetcher for would render as "nothing open",
    which is the one thing postings must never say by accident."""
    run(files / "active_companies.json", tmp_path / "t.db")
    con = db.connect(tmp_path / "t.db")
    gamma = db.one(con, "SELECT * FROM companies WHERE name = 'Gamma'")
    assert (gamma["board_type"], gamma["board_slug"]) == ("", "")
    assert "workday" in gamma["notes"] and "cannot fetch" in gamma["notes"]

    acme = db.one(con, "SELECT * FROM companies WHERE name = 'Acme Staffing'")
    assert (acme["board_type"], acme["board_slug"]) == ("greenhouse", "acmeco")


def test_a_company_serai_switched_off_is_not_imported(files, tmp_path):
    run(files / "active_companies.json", tmp_path / "t.db")
    con = db.connect(tmp_path / "t.db")
    assert db.one(con, "SELECT id FROM companies WHERE name LIKE 'Switched%'") is None


def test_discovered_companies_arrive_unverified_and_unstarted(files, tmp_path):
    """Discovery proposes; you accept. Nothing may enter the week by itself."""
    run(files / "active_companies.json", tmp_path / "t.db")
    con = db.connect(tmp_path / "t.db")
    for c in db.rows(con, "SELECT * FROM companies"):
        assert c["verified"] == 0
        assert c["started_at"] is None
        assert c["status"] == "Not Started"
    assert db.rows(con, "SELECT * FROM tasks") == []


def test_import_never_clobbers_the_triage_you_did(files, tmp_path):
    """The guarantee the spreadsheet re-import already gives. `upsert_company`
    would have blanked category and website here, because a discovery tool has
    neither — which is exactly why this does not use it."""
    dbf = tmp_path / "t.db"
    con = db.connect(dbf)
    db.upsert_company(con, {"name": "Acme Staffing", "category": "IT Staffing",
                            "website": "https://acme.example.com", "tier": 1, "verified": 1})
    con.execute("""UPDATE companies SET priority = 3, tier_locked = 1, status = 'Applied',
                   notes = 'spoke to Dana' WHERE name = 'Acme Staffing'""")
    con.commit()
    before = dict(db.one(con, "SELECT * FROM companies WHERE name = 'Acme Staffing'"))
    con.close()

    run(files / "active_companies.json", dbf)

    con = db.connect(dbf)
    after = dict(db.one(con, "SELECT * FROM companies WHERE name = 'Acme Staffing'"))
    # the one thing an import may fill in is a board the row did not have
    assert after.pop("board_type") == "greenhouse" and after.pop("board_slug") == "acmeco"
    before.pop("board_type"), before.pop("board_slug")
    assert after == before
    assert (after["category"], after["website"], after["priority"], after["status"],
            after["notes"], after["verified"]) \
        == ("IT Staffing", "https://acme.example.com", 3, "Applied", "spoke to Dana", 1)


def test_running_it_twice_adds_nothing_the_second_time(files, tmp_path):
    dbf = tmp_path / "t.db"
    run(files / "active_companies.json", dbf)
    con = db.connect(dbf)
    first = len(db.rows(con, "SELECT * FROM companies"))
    con.close()
    run(files / "active_companies.json", dbf)
    con = db.connect(dbf)
    assert len(db.rows(con, "SELECT * FROM companies")) == first


def test_the_reader_checks_itself():
    serai.demo()
