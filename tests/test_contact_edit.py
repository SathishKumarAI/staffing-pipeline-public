"""Correcting a recruiter you already filed.

The commonest correction is the firm: the bookmarklet reads whatever LinkedIn's
headline said, and "Motion Recruitment LLC" matches nothing. Until now the row
said `unmatched: …` and there was no way to fix it — `PATCH /api/contacts/{id}`
existed and nothing called it.

Each test is named for the failure it catches.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app
from tests.test_importer_and_api import _workbook


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def _add(client, **kw):
    body = {"name": "Dana Lee", **kw}
    r = client.post("/api/contacts", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_editing_the_company_matches_it_the_same_way_capture_does(client):
    """The point of the feature: a recruiter filed against a name that matched
    nothing gets attached to the real firm, by typing the name rather than an id
    nobody can see."""
    p = _add(client, company="Acme Talent Partners")
    assert p["company_id"] is None

    r = client.patch(f"/api/contacts/{p['id']}", json={"company": "Motion Recruitment"})
    assert r.status_code == 200, r.text
    assert r.json()["company_name"] == "Motion Recruitment"


def test_a_company_that_matches_nothing_is_kept_as_typed_not_blanked(client):
    """`unmatched: Acme` is information. Dropping what you typed would leave the
    row saying nothing at all about which firm the person works for."""
    p = _add(client, company="Motion Recruitment")
    r = client.patch(f"/api/contacts/{p['id']}", json={"company": "Nowhere Staffing"})
    assert r.status_code == 200
    assert r.json()["company_id"] is None
    assert r.json()["company_raw"] == "Nowhere Staffing"


def test_editing_a_contact_queues_no_task(client):
    """Same rule as adding one by hand: you have already spoken to them."""
    p = _add(client, company="Motion Recruitment")
    before = len(client.get("/api/tasks").json())
    client.patch(f"/api/contacts/{p['id']}", json={"name": "Dana R. Lee"})
    assert len(client.get("/api/tasks").json()) == before


def test_edit_refuses_a_search_url_as_identity(client):
    """The 2026-08-18 bug, re-entering through the edit form rather than through
    capture. A search URL is the same string for everyone on the page."""
    p = _add(client)
    r = client.patch(f"/api/contacts/{p['id']}", json={
        "profile_url": "https://www.linkedin.com/search/results/people/?keywords=recruiter"})
    assert r.status_code == 400
    assert "one person" in r.json()["detail"]


def test_edit_onto_another_persons_url_is_refused_with_a_sentence(client):
    """Without the check the partial unique index raises IntegrityError, which
    reaches the page as a 500 with no detail — a silent no-op on screen."""
    _add(client, profile_url="https://www.linkedin.com/in/dana-lee")
    b = _add(client, name="Sam Ortiz")
    r = client.patch(f"/api/contacts/{b['id']}",
                     json={"profile_url": "https://www.linkedin.com/in/dana-lee"})
    assert r.status_code == 409
    assert "already has" in r.json()["detail"]
    # and Sam is unchanged rather than half-written
    sam = [p for p in client.get("/api/contacts").json() if p["id"] == b["id"]][0]
    assert sam["profile_url"] == ""


def test_clearing_a_url_is_allowed_for_more_than_one_contact(client):
    """Migration 1 legalised several contacts with no URL. Editing must not
    re-impose the uniqueness that migration removed."""
    a = _add(client, profile_url="https://www.linkedin.com/in/dana-lee")
    b = _add(client, name="Sam Ortiz", profile_url="https://www.linkedin.com/in/sam-ortiz")
    assert client.patch(f"/api/contacts/{a['id']}", json={"profile_url": ""}).status_code == 200
    assert client.patch(f"/api/contacts/{b['id']}", json={"profile_url": ""}).status_code == 200
    assert [p["profile_url"] for p in client.get("/api/contacts").json()] == ["", ""]


def test_edit_still_refuses_an_empty_name(client):
    p = _add(client)
    assert client.patch(f"/api/contacts/{p['id']}", json={"name": "  "}).status_code == 400
