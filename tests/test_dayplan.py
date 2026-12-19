"""The day plan: what goes first, what is always kept, and what the route refuses."""

from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import dayplan, db
from staffing.api import create_app
from staffing.constants import PLAN_PRACTICE_MINUTES

KINDS = {"research": "Research", "apply": "Apply", "outreach": "Outreach",
         "follow_up": "Follow up", "interview": "Interview"}


def _t(i, kind, firm, tier=1, due="2026-12-18"):
    return {"id": i, "kind": kind, "company_id": firm, "company": f"F{firm}", "tier": tier,
            "due_date": due}


def test_a_firms_outreach_never_comes_before_finding_its_recruiter():
    """On the real database the plan's first six blocks were "write to the
    recruiter" for firms whose research task, "find a named recruiter", was
    still open (2026-12-18)."""
    items = dayplan.order([_t(1, "outreach", 7, due="2026-08-19"),
                           _t(2, "research", 7, due="2026-08-18"),
                           _t(3, "apply", 7, due="2026-08-19")], [], [], KINDS, "2026-12-18")
    assert [i["ref"] for i in items] == [2, 3, 1]


def test_an_interview_and_a_reply_owed_come_before_a_new_role_and_a_new_role_before_old_steps():
    role = {"id": 50, "title": "ML Engineer", "company": "R", "company_id": 9,
            "first_seen": "2026-12-17"}
    items = dayplan.order([_t(1, "research", 3, tier=1), _t(2, "follow_up", 4, tier=3),
                           _t(3, "interview", 5, tier=3)], [role], [], KINDS, "2026-12-18")
    assert [i["ref"] for i in items] == [3, 2, 50, 1]


def test_practice_is_kept_when_the_day_is_full_and_the_rest_is_listed_not_dropped():
    items = dayplan.order([_t(i, "apply", i) for i in range(20)], [], [], KINDS, "2026-12-18")
    p = dayplan.practice(date(2026, 12, 18), ["spark"], ["Why this role?"])
    plan = dayplan.schedule(items, datetime(2026, 12, 18, 9), 2, p)
    assert plan["blocks"][-1]["kind"] == "practice"
    work = [b for b in plan["blocks"] if b["kind"] == "task"]
    assert len(work) + len(plan["later"]) == 20
    assert plan["ends"] <= "11:00"
    assert plan["blocks"][-1]["minutes"] == PLAN_PRACTICE_MINUTES


def test_the_practice_pair_is_fixed_for_a_day_and_changes_the_next():
    skills, qs = ["a", "b", "c"], ["q1", "q2", "q3", "q4"]
    d = date(2026, 12, 18)
    assert dayplan.practice(d, skills, qs) == dayplan.practice(d, skills, qs)
    assert dayplan.practice(d, skills, qs) != dayplan.practice(d + timedelta(days=1), skills, qs)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        c.con = db.connect(tmp_path / "t.db")
        yield c


def test_the_route_refuses_a_start_or_hours_it_cannot_use(client):
    for q in ("start=25:00", "start=nine", "hours=0", "hours=13"):
        assert client.get(f"/api/plan?{q}").status_code == 400, q


def test_an_empty_database_still_plans_practice_from_the_playbook(client):
    p = client.get("/api/plan?start=08:30&hours=2").json()
    assert p["start"] == "08:30"
    assert [b["kind"] for b in p["blocks"]] == ["practice"]
    assert p["blocks"][0]["question"]                    # from web/playbook.json
    assert p["pattern"]["enough"] is False


def test_a_senior_role_comes_after_an_entry_or_mid_role_of_the_same_fit(client):
    con = client.con
    db.upsert_company(con, {"name": "Acme", "category": "IT", "tier": 1})
    cid = db.one(con, "SELECT id FROM companies")["id"]
    today = date.today().isoformat()
    for i, title in enumerate(("Senior ML Engineer", "ML Engineer", "Staff ML Engineer")):
        con.execute("INSERT INTO roles (company_id, title, location, url, description, posted, "
                    "first_seen, last_seen, open) VALUES (?, ?, '', ?, 'python', '', ?, ?, 1)",
                    (cid, title, f"https://x.test/{i}", today, today))
    con.commit()
    got = [b["label"] for b in client.get("/api/plan?hours=4").json()["blocks"]
           if b["kind"] == "role"]
    assert got == ["Apply: ML Engineer at Acme", "Apply: Senior ML Engineer at Acme"]
