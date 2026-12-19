"""A job is its own record. Each test is named for what it stops."""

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
        c.con = con
        c.cid = c.get("/api/companies").json()[0]["id"]
        yield c


def add(client, **over):
    return client.post("/api/jobs", json={"company_id": client.cid, "title": "ML Engineer",
                                          **over})


def test_two_roles_at_one_firm_are_two_records(client):
    assert add(client).status_code == 200
    assert add(client, title="Data Scientist").status_code == 200
    jobs = client.get("/api/jobs").json()["jobs"]
    assert sorted(j["title"] for j in jobs) == ["Data Scientist", "ML Engineer"]
    assert {j["stage"] for j in jobs} == {"saved"}
    assert client.get(f"/api/companies/{client.cid}").json()["started_at"]   # the firm is in play


def test_the_same_job_twice_is_refused_and_a_closed_one_can_be_tracked_again(client):
    first = add(client).json()
    assert add(client, title="ml engineer").status_code == 409
    client.patch(f"/api/jobs/{first['id']}", json={"stage": "closed"})
    assert add(client).status_code == 200


def test_a_link_that_is_not_https_is_refused_not_dropped(client):
    assert add(client, url="javascript:alert(1)").status_code == 400
    assert add(client, url="http://acme.test/job").status_code == 400
    assert add(client, url="https://acme.test/job").json()["url"] == "https://acme.test/job"


def test_a_job_needs_a_title_a_firm_and_a_known_stage(client):
    assert add(client, title="  ").status_code == 400
    assert client.post("/api/jobs", json={"company_id": 999, "title": "x"}).status_code == 404
    job = add(client).json()
    assert client.patch(f"/api/jobs/{job['id']}", json={"stage": "ghosted"}).status_code == 400
    assert client.patch(f"/api/jobs/{job['id']}", json={}).status_code == 400
    assert client.patch("/api/jobs/999", json={"stage": "applied"}).status_code == 404


def test_applying_moves_the_firm_forward_and_the_day_is_written_once(client):
    job = add(client).json()
    got = client.patch(f"/api/jobs/{job['id']}", json={"stage": "applied", "resume": "cv-ml.pdf"})
    assert got.json()["applied_at"] == date.today().isoformat()
    assert got.json()["resume"] == "cv-ml.pdf"
    assert client.get(f"/api/companies/{client.cid}").json()["status"] == "Applied"
    client.con.execute("UPDATE jobs SET applied_at = '2026-01-05'")
    client.con.commit()
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "saved"})
    again = client.patch(f"/api/jobs/{job['id']}", json={"stage": "applied"}).json()
    assert again["applied_at"] == "2026-01-05"
    # Forward only: the firm does not go back when the job does.
    client.patch(f"/api/companies/{client.cid}", json={"status": "Interview"})
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "saved"})
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "applied"})
    assert client.get(f"/api/companies/{client.cid}").json()["status"] == "Interview"


def test_a_round_moves_the_job_to_interviewing_and_keeps_what_you_wrote_after(client):
    job = add(client).json()
    day = (date.today() + timedelta(days=3)).isoformat()
    got = client.post(f"/api/jobs/{job['id']}/rounds",
                      json={"day": day, "kind": "technical", "who": "Sam Roe"}).json()
    assert got["stage"] == "interviewing"
    assert [(r["day"], r["kind"], r["who"]) for r in got["rounds"]] == [
        (day, "technical", "Sam Roe")]
    assert client.get(f"/api/companies/{client.cid}").json()["status"] == "Interview"
    rid = got["rounds"][0]["id"]
    after = client.patch(f"/api/rounds/{rid}", json={"notes": "Asked about RAG evaluation."})
    assert after.json()["rounds"][0]["notes"] == "Asked about RAG evaluation."
    # A round on a job already at an offer does not pull it back.
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "offer"})
    again = client.post(f"/api/jobs/{job['id']}/rounds", json={"kind": "final"}).json()
    assert again["stage"] == "offer" and len(again["rounds"]) == 2


def test_a_round_with_an_unknown_kind_or_a_bad_day_is_refused(client):
    job = add(client).json()
    url = f"/api/jobs/{job['id']}/rounds"
    assert client.post(url, json={"kind": "chat"}).status_code == 400
    assert client.post(url, json={"kind": "phone", "day": "tuesday"}).status_code == 400
    assert client.patch("/api/rounds/999", json={"notes": "x"}).status_code == 404
    assert client.get("/api/jobs").json()["jobs"][0]["rounds"] == []


def test_a_kept_role_becomes_a_job_once(client):
    client.con.execute("INSERT INTO roles (company_id, title, url, description) VALUES "
                       "(?, 'Applied Scientist', 'https://acme.test/r/1', 'Python and SQL.')",
                       (client.cid,))
    client.con.commit()
    rid = client.con.execute("SELECT id FROM roles").fetchone()[0]
    job = client.post("/api/jobs", json={"role_id": rid}).json()
    assert (job["title"], job["url"], job["description"]) == (
        "Applied Scientist", "https://acme.test/r/1", "Python and SQL.")
    assert client.post("/api/jobs", json={"role_id": rid}).status_code == 409
    assert client.post("/api/jobs", json={"role_id": 999}).status_code == 404


def test_the_firms_record_lists_its_jobs_and_its_history_says_what_moved(client):
    job = add(client).json()
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "applied"})
    rec = client.get(f"/api/companies/{client.cid}").json()
    assert [(j["title"], j["stage"]) for j in rec["jobs"]] == [("ML Engineer", "applied")]
    said = [x["body"] for x in client.get(f"/api/interactions?company_id={client.cid}").json()]
    assert "Tracking a job: ML Engineer" in said
    assert "ML Engineer: saved to applied" in said


def test_the_week_counts_an_application_once(client):
    """An Apply task finished and a job marked applied are both applications.
    A job that came from a role whose Apply task was also finished is one."""
    assert client.get("/api/today").json()["week"]["applied"] == 0
    job = add(client).json()
    client.patch(f"/api/jobs/{job['id']}", json={"stage": "applied"})
    assert client.get("/api/today").json()["week"]["applied"] == 1
    client.con.execute("INSERT INTO roles (company_id, title, url) VALUES "
                       "(?, 'Applied Scientist', 'https://acme.test/r/1')", (client.cid,))
    client.con.commit()
    rid = client.con.execute("SELECT id FROM roles").fetchone()[0]
    task = client.post(f"/api/roles/{rid}/task").json()["task_id"]
    client.post(f"/api/tasks/{task}/done")
    from_role = client.post("/api/jobs", json={"role_id": rid}).json()
    client.patch(f"/api/jobs/{from_role['id']}", json={"stage": "applied"})
    assert client.get("/api/today").json()["week"]["applied"] == 2
    # Last week's is not this week's.
    client.con.execute("UPDATE jobs SET applied_at = '2026-01-05' WHERE id = ?", (job["id"],))
    client.con.commit()
    assert client.get("/api/today").json()["week"]["applied"] == 1
