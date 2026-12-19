"""The numbers screen, and the short list of things asking for you.

Two rules worth pinning. Every figure on Insights must be corroborated by the
screen it came from — a dashboard nothing else agrees with is the fastest way
to stop trusting all of it. And a notice must be something already true in the
database with somewhere to go, never an invention.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import crm
from staffing.api import create_app
from tests.test_importer_and_api import _workbook


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # No CRM import in these tests unless one is built on purpose.
    monkeypatch.setattr(crm, "CRM_DB_PATH", tmp_path / "absent.db")
    app = create_app(tmp_path / "pipeline.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def test_insights_agree_with_the_screens_they_came_from(client):
    """The same figure, asked for two ways, has to match."""
    i = client.get("/api/insights").json()
    s = client.get("/api/stats").json()
    assert i["companies"] == s["companies"]
    assert i["verified"] == s["verified"]
    assert i["in_play"] == s["in_play"]
    assert i["open_tasks"] == s["open_tasks"]
    assert i["overdue"] == s["overdue"]
    assert sum(t["value"] for t in i["tiers"]) == s["companies"]
    assert sum(x["value"] for x in i["statuses"]) == s["companies"]


def test_the_weekly_series_is_eight_weeks_ending_this_one(client):
    """A chart of "recent" that silently changes length is unreadable."""
    w = client.get("/api/insights").json()["weekly"]
    assert len(w) == 8
    today = date.today()
    assert w[-1]["key"] == (today - timedelta(days=today.weekday())).isoformat()
    assert [x["key"] for x in w] == sorted(x["key"] for x in w)   # oldest first


def test_finishing_a_task_lands_in_this_week(client):
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    tid = client.get("/api/tasks").json()[0]["id"]
    before = client.get("/api/insights").json()["weekly"][-1]["value"]
    client.post(f"/api/tasks/{tid}/done")
    assert client.get("/api/insights").json()["weekly"][-1]["value"] == before + 1


def test_a_notice_names_a_screen_that_can_fix_it(client):
    """A notice you cannot act on is an interruption."""
    n = client.get("/api/notices").json()
    views = {v["view"] for v in n["notices"]}
    assert views and views <= {"today", "review", "me", "crm", "queue", "companies"}
    assert all(v["severity"] in ("high", "medium", "low") for v in n["notices"])
    assert all(v["title"] and v["detail"] for v in n["notices"])


def test_blank_materials_raise_a_notice_and_filling_them_clears_it(client):
    """The one that has been blocking every draft since the first session."""
    titles = lambda: " ".join(x["title"] for x in client.get("/api/notices").json()["notices"])  # noqa: E731
    assert "materials are blank" in titles()
    client.put("/api/profile", json={
        "role": "Senior ML Engineer", "years": "6", "differentiator": "shipped RAG",
        "location_pref": "Chicago", "availability": "two weeks", "rate": "$80/hr",
        "salary": "$160k", "resume_path": "r.pdf", "blurb": "Hello.",
        "references_ready": True})
    assert "materials are blank" not in titles()


def test_notices_are_ordered_worst_first(client):
    n = client.get("/api/notices").json()
    rank = {"high": 0, "medium": 1, "low": 2}
    got = [rank[x["severity"]] for x in n["notices"]]
    assert got == sorted(got)
    assert n["worst"] == (n["notices"][0]["severity"] if n["notices"] else "")


def test_insights_work_with_no_crm_import(client):
    """The import is optional, so the screen must not need it."""
    assert client.get("/api/insights").json()["crm"] == {"available": False}
    assert client.get("/api/insights").status_code == 200


def test_the_funnel_counts_the_furthest_stage_a_firm_was_ever_in(client):
    """Counted from the status log, so it must survive two things a count of
    current statuses gets wrong: a firm that moved BACK still reached where it
    was, and a firm that closed still got as far as it got."""
    a, b = (x["id"] for x in client.get("/api/companies").json()[:2])

    def move(cid, *stages):
        for s in stages:
            assert client.patch(f"/api/companies/{cid}", json={"status": s}).status_code == 200

    move(a, "Applied", "Interview", "Closed")        # closed, but it reached Interview
    move(b, "Call Scheduled", "Applied")             # went back; it still reached the call

    f = client.get("/api/insights").json()["funnel"]
    assert f["in_play"] == 2
    assert {s["label"]: s["value"] for s in f["stages"]} == {
        "Applied": 2, "Recruiter Contacted": 2, "Call Scheduled": 2,
        "Submitted to Client": 1, "Interview": 1, "Offer": 0}

