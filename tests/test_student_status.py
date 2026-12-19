"""The Status screen: dates from your settings, the items for your stage, ticks."""

import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app
from staffing.constants import WEB_DIR


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        yield c


def test_every_checklist_item_names_a_source_and_a_known_stage():
    book = json.loads((WEB_DIR / "checklist.json").read_text(encoding="utf-8"))
    stages = {"all", "f1", "cpt", "opt", "stem_opt", "h1b"}
    ids = [i["id"] for i in book["items"]]
    assert len(ids) == len(set(ids))
    for i in book["items"]:
        assert i["source"] in book["sources"], i["id"]
        assert set(i["stages"]) <= stages, i["id"]
        assert set(i.get("degrees", [])) <= {"none", "bachelors", "masters", "phd", "postgrad"}
        src = book["sources"][i["source"]]
        assert src["url"].startswith("https://") or i["source"] == "app", i["id"]


def test_an_f1_student_sees_their_opt_window_from_the_program_end_date(client):
    end = date.today() + timedelta(days=40)
    client.put("/api/settings", json={"visa": "f1", "program_end": end.isoformat()})
    s = client.get("/api/status").json()
    rows = {r["what"]: r for r in s["rows"]}
    assert rows["OPT filing window opens"]["date"] == (end - timedelta(days=90)).isoformat()
    assert rows["OPT filing window closes"]["date"] == (end + timedelta(days=60)).isoformat()
    assert any("window is open" in w for w in s["warnings"])
    assert "f1-window" in [i["id"] for i in s["items"]]
    assert "stem-150" not in [i["id"] for i in s["items"]]


def test_on_opt_the_days_left_count_down_and_warn_near_the_end(client):
    client.put("/api/settings", json={"visa": "opt", "unemployed_days": 75})
    s = client.get("/api/status").json()
    assert (s["limit"], s["left"]) == (90, 15) and s["warnings"]


def test_a_tick_is_kept_and_an_unknown_item_is_a_404(client):
    assert client.put("/api/status/items/app-journal", json={"done": True}).status_code == 200
    done = {i["id"]: i["done"] for i in client.get("/api/status").json()["items"]}
    assert done["app-journal"] == date.today().isoformat()
    assert client.put("/api/status/items/made-up", json={"done": True}).status_code == 404
    assert client.put("/api/status/items/app-journal", json={"done": "yes"}).status_code == 400
    client.put("/api/status/items/app-journal", json={"done": False})
    done = {i["id"]: i["done"] for i in client.get("/api/status").json()["items"]}
    assert done["app-journal"] == ""


def test_a_bad_date_setting_is_refused(client):
    assert client.put("/api/settings", json={"program_end": "05/15/2027"}).status_code == 400


def test_degree_items_show_for_a_masters_on_opt_and_not_for_a_bachelors(client):
    ids = lambda: [i["id"] for i in client.get("/api/status").json()["items"]]  # noqa: E731
    client.put("/api/settings", json={"visa": "opt", "degree": "masters"})
    assert "degree-opt" in ids() and "degree-stem-again" in ids()
    client.put("/api/settings", json={"degree": "bachelors"})
    assert "degree-opt" not in ids()


def test_someone_not_on_f1_sees_no_date_boxes(client):
    client.put("/api/settings", json={"visa": "citizen"})
    assert client.get("/api/status").json()["student"] is False
