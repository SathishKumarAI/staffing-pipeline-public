"""Submissions, tasks with a day, closing a firm, an exclusion by word, fit."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.routes import roles
from staffing.tiers import is_excluded


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        for name, cat in (("Acme Staffing", "IT Staffing"), ("Beta Recruiting", "IT Staffing"),
                          ("Care Co", "Healthcare / Nursing Staffing")):
            db.upsert_company(con, {"name": name, "category": cat, "tier": 1})
        con.commit()
        c.ids = {x["name"]: x["id"] for x in c.get("/api/companies").json()}
        yield c


def test_a_second_firm_sending_you_to_the_same_client_is_refused_until_you_say_so(client):
    """A client that gets a person twice often drops them. The moment to learn
    it is before you say yes to the second recruiter."""
    a, b = client.ids["Acme Staffing"], client.ids["Beta Recruiting"]
    first = client.post(f"/api/companies/{a}/submissions",
                        json={"client": "Globex", "role": "ML Engineer", "rate": "$80/hr"})
    assert first.status_code == 200 and first.json()["client"] == "Globex"
    clash = client.post(f"/api/companies/{b}/submissions", json={"client": "  globex "})
    assert clash.status_code == 409 and "Acme Staffing" in clash.json()["detail"]
    ok = client.post(f"/api/companies/{b}/submissions", json={"client": "globex", "confirm": True})
    assert ok.status_code == 200
    rec = client.get(f"/api/companies/{a}").json()
    assert rec["submissions"][0]["also_at"] == ["Beta Recruiting"]
    assert rec["status"] == "Submitted to Client"                 # the stage followed
    assert client.post(f"/api/companies/{a}/submissions", json={"client": " "}).status_code == 400
    assert client.post("/api/companies/999/submissions", json={"client": "x"}).status_code == 404


def test_an_outcome_is_from_a_list(client):
    a = client.ids["Acme Staffing"]
    sid = client.post(f"/api/companies/{a}/submissions", json={"client": "Globex"}).json()["id"]
    done = client.patch(f"/api/submissions/{sid}", json={"outcome": "interview"}).json()
    assert done["outcome"] == "interview"
    assert client.patch(f"/api/submissions/{sid}", json={"outcome": "maybe"}).status_code == 400
    assert client.patch("/api/submissions/999", json={"outcome": ""}).status_code == 404


def test_a_task_takes_the_day_you_give_and_refuses_one_out_of_range(client):
    a = client.ids["Acme Staffing"]
    day = (date.today() + timedelta(days=3)).isoformat()
    t = client.post("/api/tasks", json={"company_id": a, "kind": "interview", "due": day,
                                        "notes": "with Priya, on site"}).json()
    assert (t["kind"], t["due_date"], t["notes"]) == ("interview", day, "with Priya, on site")
    past = (date.today() - timedelta(days=1)).isoformat()
    for bad in (past, "2031-01-01", "Thursday"):
        r = client.post("/api/tasks", json={"company_id": a, "kind": "call", "due": bad})
        assert r.status_code == 400, bad
    assert client.post("/api/tasks", json={"company_id": a, "kind": "lunch"}).status_code == 400


def test_closing_a_firm_closes_its_open_tasks(client):
    a = client.ids["Acme Staffing"]
    client.post("/api/queue/start", json={"company_ids": [a]})
    assert any(t["company_id"] == a for t in client.get("/api/tasks").json())
    client.patch(f"/api/companies/{a}", json={"status": "Closed"})
    assert not any(t["company_id"] == a for t in client.get("/api/tasks").json())
    said = [i["body"] for i in client.get(f"/api/interactions?company_id={a}").json()]
    assert any(s.startswith("Closed, so 3 open task(s)") for s in said), said


def test_one_word_excludes_every_category_that_holds_it_as_a_word(client):
    assert is_excluded("Healthcare / Nursing Staffing", {"healthcare"})
    assert not is_excluded("Hospitality Staffing", {"it"})          # letters inside a word
    assert is_excluded("IT Staffing", {"it staffing"})              # a whole category still works
    before = {c["name"] for c in client.get("/api/queue").json()["suggested"]}
    assert "Care Co" in before
    client.post("/api/exclusions", json={"category": "healthcare"})
    q = client.get("/api/queue").json()
    assert "Care Co" not in {c["name"] for c in q["suggested"]}
    assert q["excluded"][0]["companies"] == 1
    # a filter, never an edit
    care = next(c for c in client.get("/api/companies").json() if c["name"] == "Care Co")
    assert care["category"] == "Healthcare / Nursing Staffing"


def test_roles_can_be_ranked_by_fit_and_that_needs_a_resume(client, monkeypatch):
    a = client.ids["Acme Staffing"]
    client.patch(f"/api/companies/{a}", json={"board_type": "greenhouse", "board_slug": "acme"})
    jobs = [{"title": "ML Engineer", "url": "https://x.test/1", "location": "", "posted": "",
             "description": "We need Kubernetes, Terraform and Golang."},
            {"title": "AI Engineer", "url": "https://x.test/2", "location": "", "posted": "",
             "description": "We need Python, PyTorch and SQL."}]
    monkeypatch.setattr(roles, "fetch_postings", lambda *x, **k: jobs)
    client.post(f"/api/roles/refresh/{a}", json={"terms": "ai, ml"})
    assert client.get("/api/roles?sort=fit").status_code == 400          # no resume yet
    client.put("/api/profile", json={"resume_text": "Python, PyTorch and SQL."})
    ranked = client.get("/api/roles?sort=fit").json()["roles"]
    assert [r["title"] for r in ranked] == ["AI Engineer", "ML Engineer"]
    assert ranked[0]["fit"]["percent"] == 100 and ranked[1]["fit"]["percent"] == 0


def test_a_check_can_be_kept_under_a_firm(client):
    a = client.ids["Acme Staffing"]
    client.put("/api/profile", json={"resume_text": "Python"})
    client.post("/api/resume/match", json={"job_text": "ML Engineer\nPython and SQL",
                                           "company_id": a})
    client.post("/api/resume/match", json={"job_text": "Another post, Python"})
    posts = client.get(f"/api/companies/{a}").json()["posts"]
    assert [p["title"] for p in posts] == ["ML Engineer"]
    r = client.post("/api/resume/match", json={"job_text": "x Python", "company_id": 999})
    assert r.status_code == 404
