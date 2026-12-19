"""The journal: what a day shows, a note that holds, and the streak."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.routes.journal import streak


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        c.con = db.connect(tmp_path / "t.db")
        yield c


def test_a_day_shows_finished_tasks_and_logged_contacts_but_not_the_apps_own_history(client):
    con = client.con
    db.upsert_company(con, {"name": "Acme", "category": "IT", "tier": 1})
    cid = db.one(con, "SELECT id FROM companies")["id"]
    tid = db.add_task(con, cid, "research")
    db.complete_task(con, tid)
    today = date.today().isoformat()
    db.add_interaction(con, cid, "email", "out", "Sent the note", today)
    db.add_interaction(con, cid, "system", "-", "Not Started -> Applied", today)
    con.commit()
    day = client.get(f"/api/journal/{today}").json()
    assert [t["company"] for t in day["done"]] == ["Acme"]
    assert [i["channel"] for i in day["logged"]] == ["email"]
    listed = client.get("/api/journal").json()
    assert listed["days"][0] == {"day": today, "done": 1, "logged": 1, "applied": 0,
                                 "practised": 0, "note": 0}
    assert listed["streak"] == 1


def test_a_note_holds_and_a_day_after_today_is_refused(client):
    today = date.today().isoformat()
    assert client.put(f"/api/journal/{today}", json={"note": " learned STAR "}).status_code == 200
    assert client.get(f"/api/journal/{today}").json()["note"] == "learned STAR"
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    assert client.put(f"/api/journal/{tomorrow}", json={"note": "x"}).status_code == 400
    assert client.get("/api/journal/12-18-2026").status_code == 400
    assert client.put(f"/api/journal/{today}", json={"note": 5}).status_code == 400


def test_the_streak_counts_back_from_today_or_from_yesterday_when_today_is_empty():
    t = date(2026, 12, 18)
    days = lambda *back: {(t - timedelta(days=b)).isoformat() for b in back}  # noqa: E731
    assert streak(days(0, 1, 2), t) == 3
    assert streak(days(1, 2), t) == 2            # today not started yet: not broken
    assert streak(days(0, 2, 3), t) == 1         # a gap breaks it
    assert streak(set(), t) == 0
