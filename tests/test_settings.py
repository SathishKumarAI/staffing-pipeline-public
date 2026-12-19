"""Your settings: the defaults, a refused value, and the level reaching a board read."""

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.routes import roles


@pytest.fixture
def client(tmp_path, monkeypatch):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        c.con = db.connect(tmp_path / "t.db")
        yield c


def test_a_new_database_starts_light_entry_and_mid_and_not_yet_asked(client):
    s = client.get("/api/settings").json()
    assert s["values"]["theme"] == "light" and s["values"]["level"] == "entry_mid"
    assert s["values"]["asked"] is False
    assert set(s["choices"]) == {"level", "degree", "visa", "theme", "motion", "density"}
    assert s["values"]["density"] == "comfortable"


def test_density_is_one_of_two_words_and_anything_else_is_a_400(client):
    assert client.put("/api/settings", json={"density": "compact"}).status_code == 200
    assert client.put("/api/settings", json={"density": "tiny"}).status_code == 400
    assert client.get("/api/settings").json()["values"]["density"] == "compact"


def test_a_bad_value_is_a_400_and_nothing_of_that_request_is_stored(client):
    r = client.put("/api/settings", json={"theme": "dark", "level": "senoir"})
    assert r.status_code == 400 and "level" in r.json()["detail"]
    assert client.get("/api/settings").json()["values"]["theme"] == "light"
    assert client.put("/api/settings", json={"made_up": 1}).status_code == 400


def test_a_saved_value_holds_and_its_type_is_kept(client):
    v = client.put("/api/settings", json={"week_goal": 12, "plan_hours": 2.5,
                                          "asked": True}).json()["values"]
    assert (v["week_goal"], v["plan_hours"], v["asked"]) == (12, 2.5, True)
    assert client.get("/api/plan").json()["hours"] == 2.5     # Your day reads it


def test_the_level_you_choose_decides_what_a_board_read_keeps(client, monkeypatch):
    db.upsert_company(client.con, {"name": "Acme", "category": "IT", "tier": 1})
    client.con.execute("UPDATE companies SET board_type = 'greenhouse', board_slug = 'acme'")
    client.con.commit()
    cid = client.get("/api/companies").json()[0]["id"]
    board = [{"title": t, "url": f"https://x.test/{i}", "location": "", "posted": "",
              "description": ""} for i, t in enumerate(
                  ("Staff ML Engineer", "ML Engineer", "Junior ML Engineer"))]
    monkeypatch.setattr(roles, "fetch_postings", lambda *a, **k: board)

    def kept(level):
        client.put("/api/settings", json={"level": level})
        client.post(f"/api/roles/refresh/{cid}", json={"terms": "ml"})
        return sorted(x["title"] for x in client.get("/api/roles").json()["roles"])

    assert kept("entry_mid") == ["Junior ML Engineer", "ML Engineer"]
    assert kept("mid_senior") == ["ML Engineer"]       # no junior, and Staff is above it
    assert kept("any") == ["Junior ML Engineer", "ML Engineer", "Staff ML Engineer"]
