"""A machine opinion, and every way it is not allowed to become a fact.

Nothing here talks to a model. `scoring._chat` is patched where it is READ — in
`staffing.scoring` — and the "nothing is running" case is forced the same way,
because that is the case the whole feature has to survive.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffing import db, scoring
from staffing.api import create_app

ANSWER = '{"scores": [{"n": 1, "score": 8, "why": "ML role, matches their years"}, ' \
         '{"n": 2, "score": 3, "why": "sales role, not their field"}]}'

JOBS = [{"title": "Senior ML Engineer", "url": "https://x/1", "location": "Remote"},
        {"title": "Account Executive", "url": "https://x/2", "location": "London"}]

FULL_PROFILE = {"role": "Senior ML Engineer", "years": "6",
                "differentiator": "shipped RAG search over 700k docs",
                "location_pref": "Chicago or remote", "availability": "two weeks",
                "rate": "$80/hr", "salary": "$160k", "blurb": "b", "resume_path": "r.pdf",
                "references_ready": 1}


@pytest.fixture
def client(tmp_path, monkeypatch):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        db.upsert_company(con, {"name": "Acme Staffing", "category": "IT Staffing", "tier": 3})
        con.execute("""UPDATE companies SET board_type = 'greenhouse', board_slug = 'acme',
                       priority = 2""")
        con.commit()
        c.con = con
        c.cid = db.one(con, "SELECT id FROM companies")["id"]
        monkeypatch.setattr("staffing.routes.companies.fetch_postings", lambda *a, **k: JOBS)
        yield c


def ready(monkeypatch, answer=ANSWER):
    monkeypatch.setattr(scoring, "status", lambda: {
        "configured": True, "url": "http://127.0.0.1:11434/v1", "model": "llama3.1:8b",
        "models": ["llama3.1:8b"], "detail": ""})
    monkeypatch.setattr(scoring, "_chat", lambda model, prompt, timeout=180.0: answer)


def test_every_route_still_works_with_no_model_running(client, monkeypatch):
    """The condition the whole branch was allowed under: a missing model must
    change nothing else in the tool."""
    monkeypatch.setattr(scoring, "_get", lambda path, timeout=5.0: (_ for _ in ()).throw(
        OSError("connection refused")))

    status = client.get("/api/llm").json()
    assert status["configured"] is False and "no local model server" in status["detail"]

    for path in ("/api/companies", "/api/queue", "/api/board", "/api/stats", "/api/today"):
        assert client.get(path).status_code == 200, path

    r = client.post(f"/api/companies/{client.cid}/score")
    assert r.status_code == 503 and "no local model server" in r.json()["detail"]


def test_a_score_never_changes_the_company(client, monkeypatch):
    """A tier is a rule you can read. A number you cannot audit must not move it."""
    ready(monkeypatch)
    db.save_profile(client.con, FULL_PROFILE)
    before = dict(db.one(client.con, "SELECT * FROM companies WHERE id = ?", (client.cid,)))

    r = client.post(f"/api/companies/{client.cid}/score").json()
    assert [j["score"] for j in r["roles"]] == [8, 3]

    after = dict(db.one(client.con, "SELECT * FROM companies WHERE id = ?", (client.cid,)))
    assert after == before
    assert (after["tier"], after["priority"]) == (3, 2)


def test_the_score_arrives_with_the_inputs_it_read(client, monkeypatch):
    """"7/10" on its own is unfalsifiable. Beside its inputs, you can see when it
    scored you on a blank profile."""
    ready(monkeypatch)
    db.save_profile(client.con, {"role": "Senior ML Engineer", "years": "6"})
    r = client.post(f"/api/companies/{client.cid}/score").json()
    assert r["inputs"] == ["role", "years"]
    assert "a tailored resume" in r["missing"] and "your rate" in r["missing"]
    assert r["model"] == "llama3.1:8b"


def test_an_empty_profile_is_refused_rather_than_scored(client, monkeypatch):
    """A number produced against nothing is the model rating its own imagination."""
    ready(monkeypatch)
    r = client.post(f"/api/companies/{client.cid}/score")
    assert r.status_code == 400 and "nothing to score a role against" in r.json()["detail"]


def test_a_model_that_does_not_answer_in_json_is_an_error_not_a_number(client, monkeypatch):
    """The fabricated-score failure, which is the board-slug rule again."""
    ready(monkeypatch, answer="I think the first one looks like a solid 8 out of 10!")
    db.save_profile(client.con, FULL_PROFILE)
    r = client.post(f"/api/companies/{client.cid}/score")
    assert r.status_code == 400 and "did not answer in JSON" in r.json()["detail"]


def test_a_role_the_model_skipped_says_so(client, monkeypatch):
    """Silently dropping a role would make "not scored" and "scored badly" the
    same thing."""
    ready(monkeypatch, answer='{"scores": [{"n": 1, "score": 8, "why": "fits"}]}')
    db.save_profile(client.con, FULL_PROFILE)
    roles = client.post(f"/api/companies/{client.cid}/score").json()["roles"]
    assert roles[1]["score"] is None and "skipped" in roles[1]["why"]


def test_a_repeated_index_does_not_overwrite_another_roles_score(client, monkeypatch):
    """Measured, not imagined: llama3.1:8b returned 42 rows for 40 roles. The
    first answer per role wins, and a row for a role never sent is dropped."""
    ready(monkeypatch, answer='{"scores": [{"n": 1, "score": 8, "why": "first"}, '
                              '{"n": 1, "score": 2, "why": "second"}, '
                              '{"n": 5, "score": 9, "why": "a role that was never sent"}]}')
    db.save_profile(client.con, FULL_PROFILE)
    roles = client.post(f"/api/companies/{client.cid}/score").json()["roles"]
    assert (roles[0]["score"], roles[0]["why"]) == (8, "first")
    assert roles[1]["score"] is None


def test_roles_beyond_the_cap_are_reported_not_silently_dropped(client, monkeypatch):
    """A cap nobody is told about reads as "these are all the roles"."""
    ready(monkeypatch)
    db.save_profile(client.con, FULL_PROFILE)
    monkeypatch.setattr("staffing.routes.companies.fetch_postings",
                        lambda *a, **k: JOBS * 30)          # 60 roles, cap is 40
    r = client.post(f"/api/companies/{client.cid}/score").json()
    assert len(r["roles"]) == scoring.MAX_ROLES and r["not_scored"] == 20


def test_a_dead_board_does_not_read_as_nothing_worth_scoring(client, monkeypatch):
    ready(monkeypatch)
    db.save_profile(client.con, FULL_PROFILE)
    monkeypatch.setattr("staffing.routes.companies.fetch_postings",
                        lambda *a, **k: (_ for _ in ()).throw(OSError("board down")))
    r = client.post(f"/api/companies/{client.cid}/score")
    assert r.status_code == 502 and "unreachable" in r.json()["detail"]


def test_scoring_checks_itself():
    scoring.demo()
