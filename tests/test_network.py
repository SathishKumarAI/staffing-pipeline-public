"""Network: adding a connection, refusing bad values, and a due follow-up in Your day."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        yield c


def test_a_connection_is_added_changed_and_closed(client):
    r = client.post("/api/connections", json={"name": " Ana Diaz ", "how": "alumni",
                                              "company": "Acme"})
    cid = r.json()["id"]
    client.patch(f"/api/connections/{cid}", json={"learned": "Apply through the referral form"})
    got = client.get("/api/connections").json()
    assert got["connections"][0]["name"] == "Ana Diaz" and got["open"] == 1
    assert got["connections"][0]["learned"] == "Apply through the referral form"
    client.patch(f"/api/connections/{cid}", json={"done": True})
    assert client.get("/api/connections").json()["open"] == 0


def test_bad_values_are_refused_and_nothing_is_stored(client):
    for body in ({"name": ""}, {"name": "A", "how": "friend"}, {"name": "A", "met_on": "12/18"},
                 {"name": "A", "profile_url": "javascript:alert(1)"}):
        assert client.post("/api/connections", json=body).status_code == 400, body
    assert client.get("/api/connections").json()["connections"] == []
    assert client.patch("/api/connections/99", json={"done": True}).status_code == 404


def test_a_due_follow_up_is_a_block_in_your_day_and_a_later_one_is_not(client):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    later = (date.today() + timedelta(days=5)).isoformat()
    client.post("/api/connections", json={"name": "Ana", "next_on": yesterday})
    client.post("/api/connections", json={"name": "Raj", "next_on": later})
    labels = [b["label"] for b in client.get("/api/plan?hours=2").json()["blocks"]]
    assert "Follow up with Ana" in labels and "Follow up with Raj" not in labels
    assert client.get("/api/connections").json()["due"] == 1
