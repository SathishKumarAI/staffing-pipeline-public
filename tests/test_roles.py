"""Roles: what a refresh keeps, what a dead board does, and what search returns."""

import pytest
from fastapi.testclient import TestClient

from staffing import db, postings
from staffing.api import create_app
from staffing.employers import EMPLOYERS
from staffing.routes import roles


def _jobs(*titles):
    return [{"title": t, "url": f"https://x.test/{i}", "location": "Remote", "posted": "",
             "description": f"About {t}. We use RAG."} for i, t in enumerate(titles)]


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        db.upsert_company(con, {"name": "Acme", "category": "IT Staffing", "tier": 1})
        con.execute("UPDATE companies SET board_type = 'greenhouse', board_slug = 'acme'")
        con.commit()
        c.cid = c.get("/api/companies").json()[0]["id"]
        c.board = _jobs("AI Engineer", "Retail Maintainer", "Senior ML Engineer")
        # Patched where it is READ: roles.py imported the name.
        monkeypatch.setattr(roles, "fetch_postings", lambda *a, **k: c.board)
        yield c


def test_a_refresh_keeps_whole_word_title_matches_only(client):
    r = client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"}).json()
    assert (r["on_board"], r["kept"], r["new"]) == (3, 2, 2)
    titles = [x["title"] for x in client.get("/api/roles").json()["roles"]]
    assert sorted(titles) == ["AI Engineer", "Senior ML Engineer"]     # not "Retail Maintainer"


def test_skip_words_drop_a_title_the_keep_words_matched(client):
    """"ai" keeps "AI Intern" and "AI Sales Lead"; the skip words are how they go."""
    client.board = _jobs("AI Engineer", "AI Intern", "AI Sales Lead")
    r = client.post(f"/api/roles/refresh/{client.cid}",
                    json={"terms": "ai", "skip": "intern, sales"}).json()
    assert r["kept"] == 1
    got = client.get("/api/roles").json()
    assert [x["title"] for x in got["roles"]] == ["AI Engineer"]
    assert got["last_read"] == got["today"]


def test_a_second_refresh_adds_nothing_and_a_role_gone_from_the_board_is_closed(client):
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})
    client.board = _jobs("AI Engineer")
    r = client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"}).json()
    assert (r["kept"], r["new"]) == (1, 1)          # same day, so still first seen today
    assert [x["title"] for x in client.get("/api/roles").json()["roles"]] == ["AI Engineer"]


def test_a_dead_board_is_a_502_and_leaves_the_kept_roles_alone(client, monkeypatch):
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})

    def dead(*a, **k):
        raise OSError("timed out")
    monkeypatch.setattr(roles, "fetch_postings", dead)
    assert client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai"}).status_code == 502
    assert client.get("/api/roles").json()["kept"] == 2


def test_an_unknown_board_type_is_refused_and_closes_nothing(client):
    """It used to answer 200 and close every kept role of the firm."""
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})
    client.patch(f"/api/companies/{client.cid}", json={"board_type": "greenhous"})
    r = client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})
    assert r.status_code == 400 and "greenhous" in r.json()["detail"]
    assert client.get("/api/roles").json()["kept"] == 2


def test_a_role_whose_url_is_not_https_is_not_kept(client):
    client.board = _jobs("AI Engineer")
    client.board[0]["url"] = "javascript:alert(1)"
    assert client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai"}).json()["kept"] == 0


def test_refusals(client):
    assert client.post(f"/api/roles/refresh/{client.cid}", json={"terms": " "}).status_code == 400
    assert client.post("/api/roles/refresh/999", json={"terms": "ai"}).status_code == 404
    assert client.get("/api/roles?sort=salary").status_code == 400
    assert client.get("/api/roles/999").status_code == 404


def test_search_reads_the_description_and_a_role_carries_it(client):
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})
    hit = client.get("/api/roles?q=rag acme").json()
    assert hit["total"] == 2
    assert client.get("/api/roles?q=kubernetes").json()["total"] == 0
    # from a word's start: "ngineer" is inside "Engineer" and must not match
    assert client.get("/api/roles?q=ngineer").json()["total"] == 0
    assert client.get("/api/roles?q=engin").json()["total"] == 2
    assert "We use RAG" in client.get(f"/api/roles/{hit['roles'][0]['id']}").json()["description"]


def test_adding_the_listed_employers_twice_adds_them_once(client):
    before = client.get("/api/roles/sources").json()
    assert before["to_add"] == len(EMPLOYERS) and len(before["sources"]) == 1
    assert client.post("/api/roles/employers").json() == {"added": len(EMPLOYERS)}
    assert client.post("/api/roles/employers").json() == {"already known": len(EMPLOYERS)}
    after = client.get("/api/roles/sources").json()
    assert after["to_add"] == 0 and len(after["sources"]) == len(EMPLOYERS) + 1
    assert len({(k, s) for _, k, s in EMPLOYERS}) == len(EMPLOYERS)
    # a re-tier leaves them direct employers, and they read as checked
    client.post("/api/retier", json={"field": "it"})
    stripe = next(c for c in client.get("/api/companies").json() if c["name"] == "Stripe")
    assert (stripe["tier"], stripe["verified"]) == (4, 1)


def test_a_role_becomes_one_apply_task_and_starts_its_firm(client):
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai, ml"})
    rid = client.get("/api/roles?q=ai").json()["roles"][0]["id"]
    assert client.get("/api/stats").json()["in_play"] == 0
    made = client.post(f"/api/roles/{rid}/task").json()
    task = next(t for t in client.get("/api/tasks").json() if t["id"] == made["task_id"])
    assert task["kind"] == "apply"
    assert "AI Engineer" in task["notes"] and "https://" in task["notes"]
    assert client.post(f"/api/roles/{rid}/task").status_code == 409        # once
    assert client.post("/api/roles/999/task").status_code == 404
    assert client.get("/api/stats").json()["in_play"] == 1
    assert client.get(f"/api/roles/{rid}").json()["task_id"] == made["task_id"]
    client.post(f"/api/tasks/{made['task_id']}/done")
    assert client.get(f"/api/roles/{rid}").json()["applied_at"]


def test_a_blank_description_is_fetched_once_for_the_board_that_needs_it(client, monkeypatch):
    client.board = [{"title": "AI Engineer", "url": "https://x.test/9", "location": "",
                     "posted": "", "description": ""}]
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ai"})
    rid = client.get("/api/roles").json()["roles"][0]["id"]
    calls = []

    def one_posting(kind, slug, url):
        calls.append(url)
        return "Job Description\nBuild RAG."
    monkeypatch.setattr(roles, "fetch_description", one_posting)
    assert client.get(f"/api/roles/{rid}").json()["description"].endswith("Build RAG.")
    assert client.get(f"/api/roles/{rid}").json()["description"].endswith("Build RAG.")
    assert calls == ["https://x.test/9"]            # kept after the first read

    def dead(*a):
        raise OSError("down")
    client.board = [{"title": "ML Engineer", "url": "https://x.test/10", "location": "",
                     "posted": "", "description": ""}]
    client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ml"})
    monkeypatch.setattr(roles, "fetch_description", dead)
    other = client.get("/api/roles").json()["roles"][0]["id"]
    assert client.get(f"/api/roles/{other}").json()["description"] == ""   # blank, not a 500


def test_only_smartrecruiters_makes_the_extra_request():
    assert postings.fetch_description("greenhouse", "acme", "https://x.test/1") == ""
    assert postings.fetch_description("smartrecruiters", "acme", "https://x.test/1?next=2") == ""


def test_a_description_is_plain_text_whatever_the_board_sent():
    escaped = ("&lt;p&gt;Build &amp;amp; ship&lt;/p&gt;"
               "&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;")
    out = postings._normalise("greenhouse", {"jobs": [
        {"title": "T", "absolute_url": "u", "content": escaped}]}, content=True)
    assert out[0]["description"] == "Build & ship\n- Python"
    assert "description" not in postings._normalise("greenhouse", {"jobs": [
        {"title": "T", "absolute_url": "u", "content": escaped}]})[0]


def test_a_title_above_your_level_is_never_kept_whatever_words_you_typed(client):
    """Entry and mid only (owner, 2026-12-18): 175 of 854 kept titles said Staff.
    Whole words, so a staffing firm's "Staffing Coordinator, ML" is not dropped."""
    client.board = _jobs("Staff ML Engineer", "Principal AI Scientist", "ML Engineer II",
                         "Senior ML Engineer", "ML Staffing Analyst")
    r = client.post(f"/api/roles/refresh/{client.cid}", json={"terms": "ml, ai"}).json()
    titles = sorted(x["title"] for x in client.get("/api/roles").json()["roles"])
    assert titles == ["ML Engineer II", "ML Staffing Analyst", "Senior ML Engineer"]
    assert r["kept"] == 3
