"""A firm added by hand, from a recruiter whose firm is not in the sheet."""

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db"), raise_server_exceptions=False) as c:
        yield c


def test_a_firm_is_added_by_name_once_and_a_blank_name_is_refused(client):
    made = client.post("/api/companies", json={"name": "  Nityo   Infotech "}).json()
    assert (made["name"], made["result"]) == ("Nityo Infotech", "added")
    assert (made["verified"], made["status"], made["started_at"]) == (0, "Not Started", None)
    again = client.post("/api/companies", json={"name": "nityo infotech"}).json()
    assert again["result"] == "already known" and again["id"] == made["id"]
    assert client.post("/api/companies", json={"name": "  "}).status_code == 400
    assert client.post("/api/companies", json={"name": "x" * 121}).status_code == 400


def test_a_recruiter_put_at_the_new_firm_can_be_queued_and_named_in_a_draft(client):
    """The point of adding it: a task, and a draft that names them."""
    person = client.post("/api/contacts", json={"name": "Dana Lee", "company": "Nityo Infotech",
                                                "email": "dana@nityo.test"}).json()
    assert person["company_id"] is None                       # no such firm yet
    firm = client.post("/api/companies", json={"name": "Nityo Infotech"}).json()
    client.patch(f"/api/contacts/{person['id']}", json={"company_id": firm["id"]})
    client.post("/api/queue/start", json={"company_ids": [firm["id"]]})
    task = next(t for t in client.get("/api/tasks").json() if t["kind"] == "outreach")
    d = client.get(f"/api/tasks/{task['id']}/draft?kind=email").json()
    assert d["text"].startswith("Hi Dana") and d["subject"]


def test_the_tier_of_a_hand_added_firm_comes_from_its_name(client):
    assert client.post("/api/companies", json={"name": "Deloitte"}).json()["tier"] == 4
    assert client.post("/api/companies", json={"name": "Randstad"}).json()["tier"] == 2
    assert client.post("/api/companies", json={"name": "Nityo"}).json()["tier"] == 3
