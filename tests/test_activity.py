"""The activity log: what gets an entry, what an entry may hold, and its levels."""

import json

import pytest
from fastapi.testclient import TestClient

from staffing import activity
from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db"), raise_server_exceptions=False) as c:
        c.logfile = tmp_path / "logs" / "activity.log"
        yield c


def test_a_change_is_logged_and_a_read_is_not(client):
    client.get("/api/stats")
    client.get("/api/profile")
    assert client.get("/api/activity").json()["total"] == 0
    client.put("/api/profile", json={"role": "ML Engineer"})
    row = client.get("/api/activity").json()["rows"][0]
    assert (row["level"], row["area"]) == ("info", "profile")
    assert (row["method"], row["status"]) == ("PUT", 200)
    assert row["what"] == "Saved My materials" and row["at"].endswith("+00:00")
    # reading the log is not an entry in the log
    assert client.get("/api/activity").json()["total"] == 1


def test_what_you_typed_never_reaches_the_log(client):
    """A body holds a resume, an address, a rate. The log is the file that gets
    attached to a bug report."""
    secret = "SECRET-RATE-9431"
    client.put("/api/profile", json={"rate": secret, "resume_text": secret})
    client.get(f"/api/roles?sort={secret}")                 # a 400, and a query string
    client.post("/api/resume/match", json={"job_text": secret})
    assert secret not in json.dumps(client.get("/api/activity").json())
    assert secret not in client.logfile.read_text(encoding="utf-8")


def test_a_refusal_is_a_warning_with_its_reason_and_a_failed_read_is_logged(client):
    assert client.post("/api/roles/refresh/999", json={"terms": "ai"}).status_code == 404
    assert client.get("/api/roles/999").status_code == 404
    rows = client.get("/api/activity?level=warn").json()["rows"]
    assert [r["method"] for r in rows] == ["GET", "POST"]
    assert rows[1]["what"] == "Read one firm's job board: refused (no such company)"
    said = activity.describe("search", 400, "unknown sort 'x y'; one of a")
    assert said == "Search: refused (unknown sort '...'; one of a)"


def test_a_request_turned_away_at_the_door_is_logged(client):
    client.post("/api/roles/employers", headers={"Origin": "https://evil.example"})
    row = client.get("/api/activity").json()["rows"][0]
    assert row["status"] == 403 and row["level"] == "warn" and "door" in row["what"]


def test_the_file_holds_the_same_entries_one_json_object_a_line(client):
    client.put("/api/profile", json={"role": "x"})
    client.post("/api/roles/refresh/999", json={"terms": "ai"})
    lines = [json.loads(ln) for ln in client.logfile.read_text(encoding="utf-8").splitlines()]
    assert [(e["level"], e["status"]) for e in lines] == [("info", 200), ("warn", 404)]
    assert set(lines[0]) == {"at", "level", "area", "method", "path", "status", "ms", "what"}


def test_filters_and_an_unknown_level(client):
    client.put("/api/profile", json={"role": "x"})
    client.post("/api/roles/refresh/999", json={"terms": "ai"})
    got = client.get("/api/activity").json()
    assert got["levels"] == {"info": 1, "warn": 1} and got["areas"] == ["profile", "roles"]
    assert client.get("/api/activity?area=roles").json()["total"] == 1
    assert client.get("/api/activity?q=materials").json()["total"] == 1
    assert client.get("/api/activity?level=loud").status_code == 400


def test_levels_and_a_route_with_no_sentence_of_its_own():
    assert [activity.level_of(s) for s in (200, 204, 400, 409, 500, 502)] == \
        ["info", "info", "warn", "warn", "error", "error"]
    assert activity.describe("some_new_route", 200) == "Some new route"
    assert activity.area_of("/api/tasks/4/done") == "tasks" and activity.area_of("/x") == "app"
