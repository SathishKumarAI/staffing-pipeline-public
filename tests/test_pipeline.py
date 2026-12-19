"""Storage, capture matching, and the follow-up rule that keeps this humane."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from staffing import db
from staffing.constants import FOLLOW_UP_DAYS
from staffing.contacts import capture, match_company


@pytest.fixture()
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    for name, cat, tier in [("Aston Carter", "IT Staffing", 1),
                            ("Robert Half", "Finance/Accounting Staffing", 2),
                            ("Brooksource", "Regional Multi-Specialty Staffing", 3)]:
        db.upsert_company(c, {"name": name, "category": cat, "tier": tier, "verified": 1})
    c.commit()
    return c


def test_reimport_keeps_your_triage(con):
    """A corrected spreadsheet must not wipe the tier and status you set by hand."""
    cid = db.one(con, "SELECT id FROM companies WHERE name = 'Aston Carter'")["id"]
    con.execute("UPDATE companies SET tier = 3, tier_locked = 1, status = 'Applied', "
                "priority = 3 WHERE id = ?", (cid,))
    con.commit()

    db.upsert_company(con, {"name": "Aston Carter", "category": "IT Staffing",
                            "hq": "Hanover, MD", "tier": 1, "verified": 1})
    con.commit()
    row = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
    assert (row["tier"], row["status"], row["priority"]) == (3, "Applied", 3)
    assert row["hq"] == "Hanover, MD"      # spreadsheet-owned fields still refresh


def test_company_matching_survives_linkedin_decoration(con):
    assert match_company(con, "Aston Carter")["name"] == "Aston Carter"
    assert match_company(con, "Aston Carter, Inc. · Full-time")["name"] == "Aston Carter"
    assert match_company(con, "Robert Half Technology")["name"] == "Robert Half"
    assert match_company(con, "Some Firm Nobody Listed") is None


def test_an_email_domain_matches_a_firm_by_its_website_exactly(con):
    """496 of 505 filed recruiters read 'unmatched', and the address is the
    richest thing most of them carry. Exact host only - never fuzzy - and never
    against what somebody typed."""
    con.execute("UPDATE companies SET website = 'https://www.vsoftconsulting.com/' "
                "WHERE name = 'Brooksource'")
    con.commit()
    m = lambda raw, email: (match_company(con, raw, email) or {}).get("name")  # noqa: E731
    # The ingest derives "Vsoftconsulting" from the address; no name pass sees it.
    assert m("Vsoftconsulting", "ramesh@vsoftconsulting.com") == "Brooksource"
    assert m("", "ramesh@us.vsoftconsulting.com") == "Brooksource"      # a subdomain
    # A typed firm that is not the domain wins: the row must not disagree with itself.
    assert m("Acme Staffing", "ramesh@vsoftconsulting.com") is None
    # Not a suffix match: notvsoftconsulting.com is somebody else.
    assert m("", "x@notvsoftconsulting.com") is None
    assert m("", "dana@gmail.com") is None
    # The name pass still comes first.
    assert m("Aston Carter", "ramesh@vsoftconsulting.com") == "Aston Carter"


def test_capture_queues_outreach_and_dedupes(con):
    p = {"name": "Dana Lee", "title": "Technical Recruiter at Aston Carter",
         "company": "Aston Carter", "profile_url": "https://linkedin.com/in/dana-lee/?x=1"}
    first = capture(con, p)
    assert first["created"] and first["company"]["name"] == "Aston Carter"
    assert first["task_id"]

    again = capture(con, p)
    assert not again["created"] and again["task_id"] is None      # no second outreach
    assert db.one(con, "SELECT COUNT(*) n FROM contacts")["n"] == 1
    assert db.one(con, "SELECT COUNT(*) n FROM tasks WHERE kind='outreach'")["n"] == 1


def test_unmatched_recruiter_is_still_kept(con):
    out = capture(con, {"name": "Sam Fox", "company": "Nowhere Talent",
                        "profile_url": "https://linkedin.com/in/sam-fox"})
    assert out["created"] and out["company"] is None and out["task_id"] is None
    assert db.one(con, "SELECT company_id FROM contacts WHERE name='Sam Fox'")["company_id"] is None


def test_outreach_schedules_exactly_one_follow_up(con):
    cid = db.one(con, "SELECT id FROM companies WHERE name = 'Brooksource'")["id"]
    tid = db.add_task(con, cid, "outreach")
    con.commit()

    nxt = db.complete_task(con, tid)
    assert nxt["kind"] == "follow_up"
    assert nxt["due_date"] == (date.today() + timedelta(days=FOLLOW_UP_DAYS)).isoformat()

    # completing the follow-up must NOT breed another one — one chase, then stop
    db.complete_task(con, nxt["id"])
    assert db.one(con, "SELECT COUNT(*) n FROM tasks WHERE done_at IS NULL")["n"] == 0


def test_open_tasks_can_be_windowed_by_due_date(con):
    cid = db.one(con, "SELECT id FROM companies WHERE name = 'Brooksource'")["id"]
    db.add_task(con, cid, "apply", due=date.today())
    db.add_task(con, cid, "follow_up", due=date.today() + timedelta(days=30))
    con.commit()
    assert len(db.open_tasks(con)) == 2
    assert len(db.open_tasks(con, through=date.today() + timedelta(days=7))) == 1


def test_capture_names_the_pending_outreach_instead_of_adding_a_second(con):
    """A queued company already has an unnamed outreach task; capturing the
    recruiter should fill in the name, not queue writing to the firm twice."""
    cid = db.one(con, "SELECT id FROM companies WHERE name = 'Aston Carter'")["id"]
    queued = db.add_task(con, cid, "outreach")
    con.commit()

    out = capture(con, {"name": "Dana Lee", "company": "Aston Carter",
                        "profile_url": "https://linkedin.com/in/dana-lee"})
    assert out["task_id"] == queued
    assert db.one(con, "SELECT COUNT(*) n FROM tasks WHERE kind='outreach'")["n"] == 1
    assert db.one(con, "SELECT contact_id FROM tasks WHERE id = ?",
                  (queued,))["contact_id"] == out["contact_id"]
