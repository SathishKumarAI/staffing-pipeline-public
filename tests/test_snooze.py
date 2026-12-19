"""Putting a task off: what moves, what is recorded, and what is refused."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        db.upsert_company(con, {"name": "Acme Staffing", "category": "IT Staffing", "tier": 1})
        con.commit()
        cid = c.get("/api/companies").json()[0]["id"]
        c.post("/api/queue/start", json={"company_ids": [cid]})
        c.cid = cid
        yield c


def day(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


def test_a_snoozed_task_moves_its_date_and_says_so_in_the_firms_history(client):
    """A snooze that only moved the date would make "late" and "deliberately
    later" look the same in the record, which is the thing it exists to split."""
    t = client.get("/api/tasks").json()[0]
    r = client.post(f"/api/tasks/{t['id']}/snooze", json={"until": day(7)})
    assert r.status_code == 200
    assert r.json()["due_date"] == day(7)
    assert r.json()["done_at"] is None
    log = client.get(f"/api/interactions?company_id={client.cid}").json()
    put_off = [i for i in log if i["channel"] == "system" and day(7) in i["body"]]
    assert len(put_off) == 1


@pytest.mark.parametrize("until", ["", "next week", day(0), day(-3), day(31)])
def test_a_snooze_to_no_day_today_the_past_or_too_far_is_refused(client, until):
    """Refused, never clamped: a date quietly changed to another date is wrong
    data presented as right."""
    t = client.get("/api/tasks").json()[0]
    assert client.post(f"/api/tasks/{t['id']}/snooze", json={"until": until}).status_code == 400
    assert client.get("/api/tasks").json()[0]["due_date"] == t["due_date"]


def test_a_finished_or_unknown_task_cannot_be_snoozed(client):
    t = client.get("/api/tasks").json()[0]
    client.post(f"/api/tasks/{t['id']}/done")
    assert client.post(f"/api/tasks/{t['id']}/snooze", json={"until": day(3)}).status_code == 409
    assert client.post("/api/tasks/999999/snooze", json={"until": day(3)}).status_code == 404
