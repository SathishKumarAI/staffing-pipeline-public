"""Categories you do not work: they change what is suggested, and nothing else.

The whole risk in this feature is that "I don't do healthcare" quietly becomes an
edit to 40 company rows. It must not: an exclusion is a filter over the week, so
restoring it gives back the tier, priority, status and notes you had, and work
you already started never moves.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.tiers import weekly_picks

ROWS = [
    {"name": "Acme IT", "category": "IT Staffing", "tier": 1},
    {"name": "Beta IT", "category": "IT Staffing", "tier": 1},
    {"name": "Mercy Health Staffing", "category": "Healthcare Staffing", "tier": 3},
    {"name": "St Jude Nursing", "category": "Healthcare Staffing", "tier": 3},
]


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        for row in ROWS:
            db.upsert_company(con, row)
        con.commit()
        c.con = con
        yield c


def names(picks):
    return {c["name"] for c in picks}


def test_an_excluded_category_cannot_be_suggested(client):
    """The one thing the feature is for."""
    before = client.get("/api/queue").json()
    assert "Mercy Health Staffing" in names(before["suggested"])

    client.post("/api/exclusions", json={"category": "Healthcare Staffing"})

    after = client.get("/api/queue").json()
    assert names(after["suggested"]) == {"Acme IT", "Beta IT"}
    assert [e["category"] for e in after["excluded"]] == ["Healthcare Staffing"]
    assert after["excluded"][0]["companies"] == 2


def test_case_and_spacing_do_not_smuggle_a_category_back_in(client):
    """The category came off a spreadsheet, so it arrives with whatever casing
    and padding the spreadsheet had."""
    client.post("/api/exclusions", json={"category": "  healthcare STAFFING "})
    assert names(client.get("/api/queue").json()["suggested"]) == {"Acme IT", "Beta IT"}
    assert client.delete("/api/exclusions/Healthcare%20Staffing").status_code == 200


def test_restoring_gives_the_firms_back_with_your_triage_intact(client):
    """Excluding must not be triage. If it edited rows, this is where you would
    find out — a month later, with your priorities gone."""
    cid = [c for c in client.get("/api/companies").json()
           if c["name"] == "Mercy Health Staffing"][0]["id"]
    client.patch(f"/api/companies/{cid}", json={"priority": 3, "tier": 2,
                                                "notes": "worth a call in Q4"})
    before = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (cid,))

    client.post("/api/exclusions", json={"category": "Healthcare Staffing"})
    during = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (cid,))
    assert dict(during) == dict(before), "excluding edited a company row"

    client.delete("/api/exclusions/Healthcare Staffing")
    after = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (cid,))
    assert dict(after) == dict(before)
    assert (after["priority"], after["tier"], after["tier_locked"], after["notes"]) \
        == (3, 2, 1, "worth a call in Q4")
    assert "Mercy Health Staffing" in names(client.get("/api/queue").json()["suggested"])


def test_excluding_never_hides_work_already_started(client):
    """An exclusion decides what you pick up next, never what you already picked
    up. A started firm vanishing off the board would be losing real work to a
    preference."""
    cid = [c for c in client.get("/api/companies").json()
           if c["name"] == "St Jude Nursing"][0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    client.post("/api/exclusions", json={"category": "Healthcare Staffing"})

    board = client.get("/api/board").json()
    assert cid in [c["id"] for col in board["cards"].values() for c in col]
    assert [t["company"] for t in client.get("/api/tasks").json()].count("St Jude Nursing") == 3
    assert client.get("/api/queue").json()["excluded"][0]["in_play"] == 1


def test_an_excluded_company_still_appears_in_the_table(client):
    """You have to be able to see what you ruled out, or restoring it is guesswork."""
    client.post("/api/exclusions", json={"category": "Healthcare Staffing"})
    assert len(client.get("/api/companies").json()) == 4


def test_weekly_picks_takes_the_exclusions_as_an_argument():
    """The filter lives in the one function that decides what you should pick up,
    so a second caller cannot forget it by writing its own SQL."""
    pool = [{"id": i, "name": r["name"], "category": r["category"], "tier": r["tier"],
             "status": "Not Started", "verified": 1} for i, r in enumerate(ROWS, 1)]
    assert len(weekly_picks(pool, 7)) == 4
    assert names(weekly_picks(pool, 7, excluded={"healthcare staffing"})) == {"Acme IT", "Beta IT"}


def test_restoring_something_that_was_not_excluded_says_so(client):
    """A no-op that reports success is how you end up believing a category is
    back when it never left."""
    assert client.delete("/api/exclusions/Legal").status_code == 404
