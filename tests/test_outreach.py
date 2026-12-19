"""What a draft must never do: invent a fact about you, or misread the firm.

The rules the drafts encode are sourced in docs/OUTREACH.md. These tests are
about the two failures that would make the feature worse than useless — a draft
that quietly fills in a rate you never set, and a draft that pitches a
consulting firm as if it placed people.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffing import outreach
from staffing.api import create_app
from staffing.constants import TIER_CONSULTING, TIER_MEGA, TIER_SPECIALIST
from tests.test_importer_and_api import _workbook

FULL = {"role": "Senior ML Engineer", "years": "6",
        "differentiator": "shipped RAG search over 700k docs",
        "location_pref": "Chicago or remote (US)", "availability": "two weeks from offer",
        "rate": "$80/hr W2", "salary": "$160k"}
FIRM = {"name": "Motion Recruitment", "category": "IT Staffing", "tier": TIER_SPECIALIST}


def test_the_module_self_check_passes():
    outreach.demo()


def test_an_unset_field_is_a_visible_placeholder_and_is_named():
    d = outreach.draft("message", {"role": "Senior ML Engineer"}, FIRM, None)
    assert "[your rate]" in d["text"]           # visible, not silently omitted
    assert "rate" in d["missing"] and "salary" in d["missing"]
    assert "role" not in d["missing"]


def test_a_saved_field_is_never_replaced_by_a_placeholder():
    d = outreach.draft("message", FULL, FIRM, {"name": "Dana Lee"})
    assert d["missing"] == [] and "[" not in d["text"]
    assert "$80/hr W2" in d["text"] and "shipped RAG search over 700k docs" in d["text"]


def test_a_consulting_firm_is_not_told_it_places_people():
    """Tier 4 hires for itself. Pitching it like an agency is the tell that you
    did not look at what the company is."""
    consulting = {**FIRM, "tier": TIER_CONSULTING}
    assert "applying to" in outreach.draft("message", FULL, consulting, None)["text"]
    assert "on your radar" not in outreach.draft("connect", FULL, consulting, None)["text"]
    assert "on your radar" in outreach.draft("connect", FULL, FIRM, None)["text"]


def test_the_connection_note_stays_in_the_band_its_own_guidance_prints():
    """A firm's category can run to 46 characters in this spreadsheet
    ("Finance/Accounting/IT/HR Staffing & Consulting"). Putting it in the note
    pushed it to 206 — a draft that breaks the rule it prints underneath."""
    wordy = {**FIRM, "category": "Finance/Accounting/IT/HR Staffing & Consulting"}
    for tier in (TIER_SPECIALIST, TIER_MEGA, 3, TIER_CONSULTING):
        d = outreach.draft("connect", FULL, {**wordy, "tier": tier}, {"name": "Dana Lee"})
        lo, hi = outreach.NOTE_SWEET_SPOT
        assert lo <= d["chars"] <= hi, (tier, d["chars"])
        assert d["sweet_spot"] is True


def test_a_mega_firm_asks_to_be_routed_rather_than_championed():
    d = outreach.draft("message", FULL, {**FIRM, "tier": TIER_MEGA}, None)
    assert "registered" in d["text"] and "alerts" in d["text"]
    assert "thousands" in d["tier_note"]


def test_the_connection_note_stays_under_linkedins_ceiling():
    for tier in (TIER_SPECIALIST, TIER_MEGA, 3, TIER_CONSULTING):
        d = outreach.draft("connect", FULL, {**FIRM, "tier": tier}, {"name": "Dana Lee"})
        assert d["chars"] <= outreach.NOTE_LIMIT, (tier, d["chars"])
        assert d["limit"] == outreach.NOTE_LIMIT


def test_the_follow_up_says_it_is_the_last_one():
    d = outreach.draft("follow_up", FULL, FIRM, {"name": "Dana Lee"})
    assert "stop here" in d["text"]
    assert any("no second one" in w for w in d["why"])


def test_an_unknown_kind_is_refused():
    with pytest.raises(ValueError):
        outreach.draft("carrier pigeon", FULL, FIRM, None)


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def test_the_draft_route_uses_the_recruiter_already_captured(client):
    """The name is on the task. A draft opening "Hi there" for a recruiter you
    filed last week is the draft you rewrite by hand every time."""
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    client.post("/api/capture", content='{"name":"Dana Lee","company":"Motion Recruitment",'
                                        '"profile_url":"https://linkedin.com/in/dana"}',
                headers={"Content-Type": "text/plain"})
    client.put("/api/profile", json=FULL)

    outreach_task = next(t for t in client.get("/api/tasks").json()
                         if t["kind"] == "outreach" and t["contact_name"] == "Dana Lee")
    d = client.get(f"/api/tasks/{outreach_task['id']}/draft?kind=message").json()
    assert d["text"].startswith("Hi Dana,")
    assert d["contact"] == "Dana Lee" and d["company"] == "Motion Recruitment"
    assert d["missing"] == []


def test_a_task_with_nobody_on_it_uses_the_firms_one_recruiter_and_never_guesses(client):
    """"Hi there" at a firm whose only recruiter you already have. With two, the
    app cannot know which, and says so by not choosing."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    tid = next(t["id"] for t in client.get("/api/tasks").json()
               if t["kind"] == "outreach" and t["company_id"] == cid)
    assert client.get(f"/api/tasks/{tid}/draft?kind=message").json()["text"].startswith("Hi there")
    client.post("/api/contacts", json={"name": "Dana Lee", "company_id": cid})
    assert client.get(f"/api/tasks/{tid}/draft?kind=message").json()["text"].startswith("Hi Dana")
    client.post("/api/contacts", json={"name": "Sam Roe", "company_id": cid})
    assert client.get(f"/api/tasks/{tid}/draft?kind=message").json()["text"].startswith("Hi there")


def test_the_draft_route_refuses_a_kind_it_does_not_have(client):
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids})
    tid = client.get("/api/tasks").json()[0]["id"]
    assert client.get(f"/api/tasks/{tid}/draft?kind=telegram").status_code == 400
    assert client.get("/api/tasks/9999/draft").status_code == 404
