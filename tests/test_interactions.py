"""The log, and the two questions it exists to answer.

Named for the failure each catches, not the function it calls.
"""

from __future__ import annotations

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
        for name in ("Acme Staffing", "Beta Recruiting"):
            db.upsert_company(con, {"name": name, "category": "IT Staffing", "tier": 1})
        con.commit()
        c.con = con
        yield c


def days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def test_a_database_predating_the_log_gains_it_on_open(tmp_path):
    """The table arrives through SCHEMA, not MIGRATIONS.

    Written as a migration first, which raised "table interactions already
    exists" on every start: `connect()` runs SCHEMA before `migrate()`, and
    SCHEMA's `CREATE TABLE IF NOT EXISTS` already reaches an existing database.
    A new table belongs in SCHEMA alone; MIGRATIONS is for what IF NOT EXISTS
    cannot do — a column, a constraint, a rebuild.
    """
    import sqlite3

    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE companies (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE,
            category TEXT DEFAULT '', hq TEXT DEFAULT '', website TEXT DEFAULT '',
            linkedin TEXT DEFAULT '', founded TEXT DEFAULT '', confidence TEXT DEFAULT '',
            verified INTEGER DEFAULT 0, tier INTEGER, tier_locked INTEGER DEFAULT 0,
            priority INTEGER DEFAULT 0, status TEXT DEFAULT 'Not Started',
            board_type TEXT DEFAULT '', board_slug TEXT DEFAULT '', notes TEXT DEFAULT '',
            started_at TEXT);
        INSERT INTO companies (id, name, tier) VALUES (1, 'Motion Recruitment', 1);
    """)
    old.commit()
    old.close()

    con = db.connect(path)                        # must not raise
    assert db.rows(con, "SELECT * FROM interactions") == []
    assert db.one(con, "SELECT COUNT(*) n FROM companies")["n"] == 1


def test_status_change_writes_one_interaction(client):
    """Without this the board cannot say how long a firm has sat where it is,
    and 'days in this stage' quietly becomes 'days since we imported you'."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.patch(f"/api/companies/{cid}", json={"status": "Applied"})

    log = client.get(f"/api/interactions?company_id={cid}").json()
    assert len(log) == 1
    assert log[0]["body"] == "Not Started → Applied"
    assert log[0]["channel"] == "system"
    assert log[0]["direction"] == "-"

    # Re-sending the status it already has is not a change and must not log.
    client.patch(f"/api/companies/{cid}", json={"status": "Applied"})
    assert len(client.get(f"/api/interactions?company_id={cid}").json()) == 1


def test_editing_a_note_does_not_log_a_status_change(client):
    """Only the status column is history. A typo fix in notes is not."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.patch(f"/api/companies/{cid}", json={"notes": "called reception"})
    assert client.get(f"/api/interactions?company_id={cid}").json() == []


def test_gone_quiet_ignores_firms_that_replied(client):
    """The whole point. Chasing someone who already answered is the fastest way
    to look like the automated outreach this tool refuses to be."""
    a, b = client.get("/api/companies").json()
    client.post("/api/queue/start", json={"company_ids": [a["id"], b["id"]]})
    for cid in (a["id"], b["id"]):
        client.post("/api/interactions", json={
            "company_id": cid, "channel": "linkedin", "direction": "out",
            "body": "sent a note", "at": days_ago(11)})
    # only b heard back
    client.post("/api/interactions", json={
        "company_id": b["id"], "channel": "email", "direction": "in",
        "body": "thanks, sending roles", "at": days_ago(9)})

    quiet = client.get("/api/today").json()["quiet"]
    assert [c["id"] for c in quiet] == [a["id"]]
    assert quiet[0]["quiet_days"] == 11


def test_gone_quiet_uses_at_not_created_at(client):
    """You log Tuesday's call on Thursday. If the clock ran on the row's write
    time, back-dated history would read as fresh contact and hide the silence."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    client.post("/api/interactions", json={
        "company_id": cid, "channel": "email", "direction": "out",
        "body": "logged late", "at": days_ago(20)})       # written today, happened then
    quiet = client.get("/api/today").json()["quiet"]
    assert quiet and quiet[0]["quiet_days"] == 20


def test_a_system_row_is_not_contact_made(client):
    """Starting a company and filing a recruiter are the app's own history. If
    they counted as outreach, a firm you never wrote to would start a silence
    clock and appear on Today as though it had ignored you."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    db.add_interaction(client.con, cid, "system", "-", "recruiter filed: Dana Lee",
                       at=days_ago(30))
    assert client.get("/api/today").json()["quiet"] == []
    # and it may not be forged through the API either
    r = client.post("/api/interactions", json={
        "company_id": cid, "channel": "system", "direction": "-", "body": "sneaky"})
    assert r.status_code == 400


def test_finishing_outreach_logs_it_as_contact_made(client):
    """Ticking 'send the recruiter a note' IS the moment contact happened. If it
    logged as system, Today could never notice that firm going quiet."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    outreach = next(t for t in client.get("/api/tasks").json() if t["kind"] == "outreach")
    client.post(f"/api/tasks/{outreach['id']}/done")

    log = client.get(f"/api/interactions?company_id={cid}").json()
    sent = [i for i in log if i["direction"] == "out"]
    assert len(sent) == 1 and sent[0]["channel"] == "linkedin"
    # research/apply are desk work, not contact
    assert all(i["direction"] == "-" for i in log if "Verify" in i["body"])


def test_a_reply_logged_on_a_recruiter_counts_for_their_firm_and_ends_the_follow_up(client):
    """It carried no firm, so the firm stayed "gone quiet" and the follow-up
    stayed due, its draft still saying you never heard back."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    person = client.post("/api/contacts", json={"name": "Dana Lee", "company_id": cid,
                                                "email": "dana@acme.test"}).json()
    outreach = next(t for t in client.get("/api/tasks").json() if t["kind"] == "outreach")
    client.post(f"/api/tasks/{outreach['id']}/done")
    assert any(t["kind"] == "follow_up" for t in client.get("/api/tasks").json())

    row = client.post("/api/interactions", json={
        "contact_id": person["id"], "channel": "email", "direction": "in",
        "body": "Happy to talk Thursday"}).json()
    assert row["company_id"] == cid
    assert not any(t["kind"] == "follow_up" for t in client.get("/api/tasks").json())
    said = [i["body"] for i in client.get(f"/api/interactions?company_id={cid}").json()]
    assert "They replied, so the follow-up was closed" in said


def test_the_stage_follows_finished_work_forward_only(client):
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    status = lambda: next(c for c in client.get("/api/companies").json()      # noqa: E731
                          if c["id"] == cid)["status"]
    tasks = {t["kind"]: t["id"] for t in client.get("/api/tasks").json()}
    client.post(f"/api/tasks/{tasks['research']}/done")
    assert status() == "Not Started"                  # checking the firm is not a stage
    client.post(f"/api/tasks/{tasks['outreach']}/done")
    assert status() == "Recruiter Contacted"
    client.post(f"/api/tasks/{tasks['apply']}/done")
    assert status() == "Recruiter Contacted"          # never back to Applied
    said = [i["body"] for i in client.get(f"/api/interactions?company_id={cid}").json()]
    assert "Not Started \u2192 Recruiter Contacted" in said


def test_an_unknown_channel_is_refused(client):
    """A free-text channel column becomes six spellings of 'phone' and no
    filter can ever work again."""
    cid = client.get("/api/companies").json()[0]["id"]
    r = client.post("/api/interactions", json={
        "company_id": cid, "channel": "carrier pigeon", "direction": "out", "body": "hi"})
    assert r.status_code == 400
    assert "channel must be one of" in r.json()["detail"]


def test_manual_contact_queues_no_task(client):
    """capture() queues outreach because you have not met them yet. Adding
    someone you already spoke to must not tell you to introduce yourself."""
    cid = client.get("/api/companies").json()[0]["id"]
    r = client.post("/api/contacts", json={
        "name": "Dana Lee", "company_id": cid, "title": "Recruiter"})
    assert r.status_code == 200
    assert client.get("/api/tasks").json() == []


def test_manual_contact_rejects_a_search_url(client):
    """The identity bug, coming back through a new door: a search URL is the
    same string for every person on the page, so storing it as a key files the
    second recruiter on top of the first."""
    r = client.post("/api/contacts", json={
        "name": "Dana Lee",
        "profile_url": "https://www.linkedin.com/search/results/people/?keywords=recruiter"})
    assert r.status_code == 400
    assert client.get("/api/contacts").json() == []


def test_two_manual_contacts_may_have_no_url(client):
    """Migration 1 made this legal; nothing above the database may make it
    illegal again. Someone met at a meetup has no profile link."""
    for name in ("Dana Lee", "Sam Ortiz"):
        assert client.post("/api/contacts", json={"name": name}).status_code == 200
    assert len(client.get("/api/contacts").json()) == 2


def test_deleting_a_contact_keeps_its_tasks(client):
    """ON DELETE SET NULL is asserted in the schema; this checks it. The work
    was still done — the task must survive with no name on it."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    pid = client.post("/api/contacts", json={"name": "Dana Lee", "company_id": cid}).json()["id"]
    tid = next(t for t in client.get("/api/tasks").json() if t["kind"] == "outreach")["id"]
    client.con.execute("UPDATE tasks SET contact_id = ? WHERE id = ?", (pid, tid))
    client.con.commit()

    assert client.delete(f"/api/contacts/{pid}").json()["tasks_kept"] == 1
    task = db.one(client.con, "SELECT * FROM tasks WHERE id = ?", (tid,))
    assert task is not None and task["contact_id"] is None


def test_today_separates_overdue_from_due_from_soon(client):
    """One list of 'due' work hides the difference between late and imminent,
    which is the only thing that decides what you open first."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    tasks = client.get("/api/tasks").json()
    client.con.execute("UPDATE tasks SET due_date = ? WHERE id = ?",
                       (days_ago(3), tasks[0]["id"]))
    client.con.commit()

    t = client.get("/api/today").json()
    assert [x["id"] for x in t["overdue"]] == [tasks[0]["id"]]
    assert all(x["due_date"] == t["date"] for x in t["today"])
    assert all(x["due_date"] > t["date"] for x in t["soon"])
