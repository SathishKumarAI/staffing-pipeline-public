"""Dropping a recruiter, which must never be a delete.

The rule the whole feature rests on: **a drop is a filter, never an edit.**
Nothing else about the person changes, so restoring hands back the firm, the
address, the number, the contact points and the history exactly as they were —
and the fact that you already decided about this person survives, which is the
one thing deleting them would lose.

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
    r = client.post("/api/contacts", json={"name": "Dana Lee", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_drop_keeps_every_other_field_exactly_as_it_was(client):
    """The failure this catches: a drop that clears, blanks or normalises
    anything else on the row. Restore can only be lossless if the row was
    never touched, so this compares every column but the three drop ones."""
    person = _add(client, email="dana@firm.com", phone="312-555-0143",
                  title="Technical Recruiter", location="Chicago, IL",
                  scheduling_link="https://calendly.com/dana", notes="met at a meetup")
    before = client.get("/api/contacts?q=Dana").json()[0]

    client.post(f"/api/contacts/{person['id']}/drop",
                json={"reason": "moved", "note": "now in Toronto"})
    after = client.get("/api/contacts?filter=dropped").json()[0]

    changed = {k for k in before if before[k] != after.get(k)}
    assert changed == {"dropped_at", "drop_reason", "drop_note"}, changed


def test_a_dropped_recruiter_leaves_the_default_list_and_every_other_filter(client):
    """The failure this catches: hiding them in one query and forgetting the
    rest, so the same person is gone from the list and still on the
    'reachable' tab. Dropping is enforced in one place for exactly this."""
    person = _add(client, email="dana@firm.com", phone="312-555-0143")
    _add(client, name="Sam Reed", email="sam@other.com")

    client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "unhelpful"})

    for f in ("", "email", "phone", "reachable", "unmatched"):
        names = [c["name"] for c in client.get(f"/api/contacts?filter={f}").json()]
        assert "Dana Lee" not in names, f"still visible under filter={f!r}"
    assert [c["name"] for c in client.get("/api/contacts?filter=dropped").json()] == ["Dana Lee"]


def test_restore_hands_back_a_row_identical_to_the_one_before_the_drop(client):
    """The failure this catches: a restore that rebuilds the person instead of
    un-hiding them, losing whatever the rebuild did not think to copy."""
    person = _add(client, email="dana@firm.com", phone="312-555-0143",
                  title="Technical Recruiter", notes="met at a meetup")
    before = client.get("/api/contacts").json()[0]

    client.post(f"/api/contacts/{person['id']}/drop",
                json={"reason": "left_firm", "note": "moved to Berlin"})
    client.post(f"/api/contacts/{person['id']}/restore")
    after = client.get("/api/contacts").json()[0]

    assert after == before


def test_a_reason_that_is_not_on_the_list_is_a_400_not_a_default(client):
    """The failure this catches is the one `filter=has_phone` already cost:
    an unknown value quietly becoming a working default, so a typo files a
    decision you never made and nothing says so."""
    person = _add(client)
    r = client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "annoying"})
    assert r.status_code == 400
    assert "reason must be one of" in r.text
    # And it really did not drop them.
    assert client.get("/api/contacts?filter=dropped").json() == []


def test_dropping_needs_a_reason_at_all(client):
    person = _add(client)
    assert client.post(f"/api/contacts/{person['id']}/drop", json={}).status_code == 400


def test_dropping_twice_is_a_conflict_rather_than_a_silent_overwrite(client):
    """Re-dropping would move `dropped_at` to today and overwrite the reason,
    quietly rewriting when you decided. The date is the record."""
    person = _add(client)
    assert client.post(f"/api/contacts/{person['id']}/drop",
                       json={"reason": "no_reply"}).status_code == 200
    r = client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "unhelpful"})
    assert r.status_code == 409
    assert client.get("/api/contacts?filter=dropped").json()[0]["drop_reason"] == "no_reply"


def test_restoring_someone_who_is_not_dropped_is_a_conflict(client):
    person = _add(client)
    assert client.post(f"/api/contacts/{person['id']}/restore").status_code == 409


def test_the_drop_is_written_to_the_firms_history_as_a_system_row(client):
    """A drop list that says why, over a firm timeline that never mentions its
    named human left, is half a record. The row is `system` so it can never be
    counted as contact you made."""
    company = client.get("/api/companies").json()[0]
    person = _add(client, company_id=company["id"], email="dana@firm.com")

    client.post(f"/api/contacts/{person['id']}/drop",
                json={"reason": "moved", "note": "now in Toronto"})

    rows = client.get(f"/api/interactions?company_id={company['id']}").json()
    drops = [i for i in rows if "dropped" in i["body"]]
    assert len(drops) == 1
    assert drops[0]["channel"] == "system"
    assert drops[0]["direction"] == "-"
    assert "now in Toronto" in drops[0]["body"]


def test_dropping_does_not_touch_work_already_started(client):
    """The exclusions rule, applied to a person: a drop decides who you pick up
    next, not what you have already picked up. The task keeps its contact."""
    company = client.get("/api/companies").json()[0]
    person = _add(client, company_id=company["id"])
    client.post("/api/queue/start", json={"company_ids": [company["id"]]})
    before = [t for t in client.get("/api/tasks").json() if t["company_id"] == company["id"]]
    assert before, "expected the start to queue tasks"

    client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "unhelpful"})

    after = [t for t in client.get("/api/tasks").json() if t["company_id"] == company["id"]]
    assert len(after) == len(before)
    assert [t["id"] for t in after] == [t["id"] for t in before]


def test_the_header_count_and_the_list_count_the_same_people(client):
    """Two numbers about recruiters that count different populations, with
    nothing saying so, is the 505-vs-511 confusion this repo already fixed
    once. The stat and the list must move together."""
    a = _add(client, email="dana@firm.com")
    _add(client, name="Sam Reed", email="sam@other.com")
    assert client.get("/api/stats").json()["contacts"] == 2

    client.post(f"/api/contacts/{a['id']}/drop", json={"reason": "duplicate"})

    stats = client.get("/api/stats").json()
    assert stats["contacts"] == 1
    assert stats["contacts_dropped"] == 1
    assert len(client.get("/api/contacts").json()) == 1
    assert client.get("/api/insights").json()["contacts"] == 1


def test_a_firm_whose_only_recruiter_is_dropped_needs_a_recruiter_again(client):
    """The failure this catches: Review going on saying a firm is covered by a
    human you have decided not to work with."""
    company = client.get("/api/companies").json()[0]
    client.post("/api/queue/start", json={"company_ids": [company["id"]]})
    person = _add(client, company_id=company["id"])

    named = [c["name"] for c in client.get("/api/review").json()["stuck"]["no_recruiter"]]
    assert company["name"] not in named

    client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "left_firm"})

    named = [c["name"] for c in client.get("/api/review").json()["stuck"]["no_recruiter"]]
    assert company["name"] in named


def test_the_exported_tracker_never_names_a_dropped_recruiter(client):
    """That column is what you hand somebody as the human at the firm."""
    company = client.get("/api/companies").json()[0]
    client.post("/api/queue/start", json={"company_ids": [company["id"]]})
    person = _add(client, company_id=company["id"])
    assert "Dana Lee" in client.get("/api/export.csv").text

    client.post(f"/api/contacts/{person['id']}/drop", json={"reason": "unhelpful"})
    assert "Dana Lee" not in client.get("/api/export.csv").text


def test_the_ui_cannot_invent_a_reason_the_api_would_refuse(client):
    """The vocabulary is served, so the picker and the validator are one list."""
    served = client.get("/api/drop-reasons").json()
    person = _add(client)
    for key in served:
        r = client.post(f"/api/contacts/{person['id']}/drop", json={"reason": key})
        assert r.status_code in (200, 409), (key, r.text)
        client.post(f"/api/contacts/{person['id']}/restore")


# --- the drop list is a backup, not a hiding place ---------------------------

def test_the_drop_list_exports_with_the_reason_and_the_note(client):
    """A drop keeps everything, and this is what makes that checkable: a file
    you can keep, mail to yourself, or read in six months without this app."""
    person = _add(client, email="dana@firm.com", phone="312-555-0143",
                  title="Technical Recruiter")
    client.post(f"/api/contacts/{person['id']}/drop",
                json={"reason": "moved", "note": "now in Toronto"})

    r = client.get("/api/contacts/export.csv?filter=dropped")
    assert r.status_code == 200
    assert "recruiters-dropped.csv" in r.headers["content-disposition"]
    body = r.text
    assert "Dana Lee" in body
    assert "dana@firm.com" in body          # the address is kept, that is the point
    assert "312-555-0143" in body
    assert "Moved" in body                  # the reason, in words not a key
    assert "now in Toronto" in body


def test_the_default_export_leaves_dropped_people_out(client):
    """The export answers the same filter the screen does. If it did not, a
    file produced from the default view would quietly contain people you had
    removed from it."""
    a = _add(client, email="dana@firm.com")
    _add(client, name="Sam Reed", email="sam@other.com")
    client.post(f"/api/contacts/{a['id']}/drop", json={"reason": "no_reply"})

    body = client.get("/api/contacts/export.csv").text
    assert "Sam Reed" in body
    assert "Dana Lee" not in body


def test_an_unknown_filter_is_refused_by_the_export_too(client):
    """An export is where a silently-wrong filter does lasting damage: the file
    outlives the screen, and nothing in it says which rows were meant to be
    there."""
    assert client.get("/api/contacts/export.csv?filter=has_phone").status_code == 400


def test_export_csv_is_not_read_as_a_contact_id(client):
    """/contacts/{pid} would match "export.csv" and fail to parse it as an
    integer - the trap /crm/export.csv already documents."""
    r = client.get("/api/contacts/export.csv")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
