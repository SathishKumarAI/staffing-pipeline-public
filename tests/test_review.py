"""The Friday view: what moved, and the half that matters — what is stuck.

Stuck is the harder half. A pipeline does not fail loudly; it fails by a company
sitting started for three weeks with nothing ticked, which no list of open tasks
surfaces because the task is not overdue, it is just old.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app
from tests.test_importer_and_api import _workbook


@pytest.fixture()
def dbfile(tmp_path):
    return tmp_path / "api.db"


@pytest.fixture()
def client(tmp_path, dbfile):
    app = create_app(dbfile)
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def test_the_queue_can_be_narrowed_to_one_tier(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})

    everything = client.get("/api/queue").json()
    assert {t["tier"] for t in everything["due"]} == {1, 3}

    t1 = client.get("/api/queue?tier=1").json()
    assert t1["due"] and all(t["tier"] == 1 for t in t1["due"])
    assert all(c["tier"] == 1 for c in t1["suggested"])
    assert len(t1["due"]) < len(everything["due"])


def test_filtering_narrows_the_weighted_picks_rather_than_reweighting(client):
    """Asking for tier 1 must show the tier 1 companies this week *would* have
    suggested. Re-picking within one tier would hand you a week of nothing but
    tier 1, which is the mix the whole tool exists to stop."""
    unfiltered = {c["id"] for c in client.get("/api/queue").json()["suggested"]}
    filtered = {c["id"] for c in client.get("/api/queue?tier=1").json()["suggested"]}
    assert filtered <= unfiltered


def test_finished_work_shows_up_as_moved(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    tid = client.get("/api/tasks").json()[0]["id"]
    client.post(f"/api/tasks/{tid}/done")

    r = client.get("/api/review").json()
    assert len(r["moved"]["tasks_done"]) == 1
    assert len(r["moved"]["companies_started"]) == 2
    assert r["moved"]["tasks_done"][0]["company"]


def test_a_company_started_today_is_this_weeks_work_not_neglect(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    # started an hour ago and nothing ticked is not "stuck" — it is Monday
    assert client.get("/api/review").json()["stuck"]["never_touched"] == []


def test_a_company_open_for_a_month_with_nothing_ticked_is_stuck(client, dbfile):
    import sqlite3

    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})

    con = sqlite3.connect(dbfile)
    con.execute("UPDATE companies SET started_at = ? WHERE id = ?",
                ((date.today() - timedelta(days=30)).isoformat(), ids[0]))
    con.commit()
    con.close()

    stuck = client.get("/api/review").json()["stuck"]["never_touched"]
    assert [c["id"] for c in stuck] == [ids[0]]
    assert stuck[0]["days_open"] == 30


def test_ticking_one_task_clears_that_company_from_never_touched(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    before = client.get("/api/review?days=0").json()["stuck"]["never_touched"]
    assert len(before) == 2

    tid = client.get("/api/tasks").json()[0]["id"]
    done = client.post(f"/api/tasks/{tid}/done").json()
    after = client.get("/api/review?days=0").json()["stuck"]["never_touched"]
    assert len(after) == 1
    assert done["company_id"] not in {c["id"] for c in after}


def test_a_company_in_play_with_no_recruiter_is_named(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    assert len(client.get("/api/review").json()["stuck"]["no_recruiter"]) == 2

    client.post("/api/capture", content='{"name":"Dana Lee","company":"Motion Recruitment",'
                                        '"profile_url":"https://linkedin.com/in/dana"}',
                headers={"Content-Type": "text/plain"})
    left = client.get("/api/review").json()["stuck"]["no_recruiter"]
    assert [c["name"] for c in left] == ["Tiny Regional Staffing"]


def test_a_quiet_week_reports_empty_groups_rather_than_nothing(client):
    """"Nothing stuck" and "we did not look" must not render the same, so the
    keys are always present even when every list is empty."""
    r = client.get("/api/review").json()
    assert set(r["moved"]) == {"tasks_done", "companies_started", "contacts_added"}
    assert set(r["stuck"]) == {"overdue", "never_touched", "no_recruiter"}
    assert all(v == [] for v in r["moved"].values())
    assert all(v == [] for v in r["stuck"].values())
