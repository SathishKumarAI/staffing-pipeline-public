"""Strategy: the week's counts agree with the other screens, and the plan follows the answers."""

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        yield c


def week(client):
    return {w["key"]: w for w in client.get("/api/strategy").json()["week"]}


def test_a_new_database_counts_zero_and_has_no_applications_target(client):
    w = week(client)
    assert all(x["n"] == 0 for x in w.values())
    assert w["applications"]["target"] is None and w["practice"]["target"] == 5


def test_practice_and_a_connection_this_week_are_counted(client):
    client.post("/api/practice", json={"question": "Why?", "answer": "Because."})
    client.post("/api/connections", json={"name": "Ana"})
    w = week(client)
    assert (w["practice"]["n"], w["connections"]["n"]) == (1, 1)


def test_the_plan_follows_your_answers(client):
    client.put("/api/settings", json={"level": "entry", "week_goal": 12, "visa": "opt",
                                      "unemployed_days": 30})
    s = client.get("/api/strategy").json()
    text = " ".join(s["plan"])
    assert "entry level only" in text and "12 applications" in text and "about 3" in text
    assert "60 of 90 unemployment days left" in text and s["student"] is True
    client.put("/api/settings", json={"visa": "citizen", "week_goal": 0})
    s = client.get("/api/strategy").json()
    assert s["student"] is False and "Set a weekly applications goal" in " ".join(s["plan"])
