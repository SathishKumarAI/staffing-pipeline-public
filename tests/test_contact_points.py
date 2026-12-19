"""The other ways to reach one person.

A recruiter with exactly one email is not a real recruiter. They move firms and
the work address dies; they have a desk number and a mobile; an address bounces
and you need to remember that it bounced rather than rediscover it in six weeks
and try it again.

`contacts` holds the *primary* of each kind. `contact_points` holds everything
else, each with a label, and a status that is `current`, `old` or `bounced`.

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


def _person(client, **kw):
    r = client.post("/api/contacts", json={"name": "Dana Lee", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _add(client, pid, **kw):
    return client.post(f"/api/contacts/{pid}/points", json=kw)


def test_a_second_email_can_be_added_and_comes_back(client):
    """The whole complaint: there was no way to record a second address."""
    p = _person(client, email="dana@firm.com")
    r = _add(client, p["id"], kind="email", value="dana.lee@gmail.com", label="personal")
    assert r.status_code == 200, r.text

    pts = client.get(f"/api/contacts/{p['id']}/points").json()
    assert [(x["kind"], x["value"], x["label"]) for x in pts] == [
        ("email", "dana.lee@gmail.com", "personal")]


def test_the_same_address_twice_is_refused_however_it_is_typed(client):
    """Case is not identity. `Dana@Firm.com` and `dana@firm.com` are one
    address, and storing both would show the person twice in their own panel."""
    p = _person(client)
    assert _add(client, p["id"], kind="email", value="Dana@Firm.com").status_code == 200
    r = _add(client, p["id"], kind="email", value="dana@firm.com")
    assert r.status_code == 409, r.text


def test_a_linkedin_point_must_be_one_persons_profile(client):
    """The repo's identity rule reaches here too: a search URL is identical for
    everyone on it, so it is not a way to reach anybody."""
    p = _person(client)
    bad = _add(client, p["id"], kind="linkedin",
               value="https://www.linkedin.com/search/results/people/?keywords=dana")
    assert bad.status_code == 400, bad.text

    ok = _add(client, p["id"], kind="linkedin", value="www.linkedin.com/in/dana-lee")
    assert ok.status_code == 200, ok.text
    # Normalised on the way in, so it cannot become a second identity.
    assert ok.json()["value"] == "https://www.linkedin.com/in/dana-lee"


def test_bouncing_an_address_keeps_it(client):
    """The failure this prevents: deleting a dead address, finding it again
    somewhere else, and writing to it a second time."""
    p = _person(client)
    pt = _add(client, p["id"], kind="email", value="dana@oldfirm.com").json()

    r = client.patch(f"/api/contacts/{p['id']}/points/{pt['id']}",
                     json={"status": "bounced"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "bounced"
    assert len(client.get(f"/api/contacts/{p['id']}/points").json()) == 1


def test_making_one_primary_swaps_the_old_one_down_rather_than_losing_it(client):
    """They changed firms. The new address becomes the one you use; the one it
    replaces is kept, marked `old`, because it is how you recognise them in an
    old thread."""
    p = _person(client, email="dana@oldfirm.com")
    pt = _add(client, p["id"], kind="email", value="dana@newfirm.com").json()

    r = client.post(f"/api/contacts/{p['id']}/points/{pt['id']}/primary")
    assert r.status_code == 200, r.text
    assert r.json()["kept_as_old"] == "dana@oldfirm.com"

    row = next(r for r in client.get("/api/contacts").json() if r["id"] == p["id"])
    assert row["email"] == "dana@newfirm.com"
    pts = client.get(f"/api/contacts/{p['id']}/points").json()
    assert [(x["value"], x["status"]) for x in pts] == [("dana@oldfirm.com", "old")]


def test_promoting_a_point_that_has_no_home_on_the_contact_row_is_refused(client):
    """`other` is a free-text note about reaching them. There is no column for
    it, and silently dropping the click would look like it worked."""
    p = _person(client)
    pt = _add(client, p["id"], kind="other", value="ask reception for Dana").json()
    r = client.post(f"/api/contacts/{p['id']}/points/{pt['id']}/primary")
    assert r.status_code == 400, r.text


def test_changing_the_firm_records_the_move_and_keeps_the_old_address(client):
    """A firm change is an event, not an overwrite. Silently replacing the name
    loses the fact that they moved, which is the reason their old address stops
    working."""
    p = _person(client, company="Motion Recruitment", email="dana@motion.com")
    assert p["company_id"] is not None

    r = client.patch(f"/api/contacts/{p['id']}",
                     json={"company": "Insight Global", "email": "dana@insight.com"})
    assert r.status_code == 200, r.text

    pts = client.get(f"/api/contacts/{p['id']}/points").json()
    assert ("dana@motion.com", "old") in [(x["value"], x["status"]) for x in pts]

    hist = client.get(f"/api/interactions?company_id={p['company_id']}").json()
    moves = [h for h in hist if "Motion Recruitment" in h["body"] and "Insight" in h["body"]]
    assert moves, hist
    # The app's own history is never contact you made.
    assert all(m["channel"] == "system" for m in moves)


def test_the_list_says_how_many_other_ways_there_are(client):
    """The badge on the row. Without it nothing on the table hints that opening
    Edit would show you three more numbers."""
    p = _person(client)
    _add(client, p["id"], kind="phone", value="555-0101", label="mobile")
    _add(client, p["id"], kind="email", value="dana@else.com")

    row = next(r for r in client.get("/api/contacts").json() if r["id"] == p["id"])
    assert row["extra_points"] == 2


def test_points_die_with_the_contact(client):
    """No orphan rows pointing at a person who is gone."""
    p = _person(client)
    _add(client, p["id"], kind="phone", value="555-0101")
    assert client.delete(f"/api/contacts/{p['id']}").status_code == 200
    assert client.get(f"/api/contacts/{p['id']}/points").json() == []


def test_an_unknown_filter_is_an_error_not_every_row(client):
    """`filter=has_phone` (the name is `phone`) returned all 505 rows on the
    real database and read as a filter that matched everything. A renamed key
    or a typo must fail, not quietly show the wrong data."""
    _person(client)
    assert client.get("/api/contacts?filter=has_phone").status_code == 400
    assert client.get("/api/contacts?sort=nonsense").status_code == 400
    # The two that must keep working: no filter at all, and a real one.
    assert client.get("/api/contacts").status_code == 200
    assert client.get("/api/contacts?filter=unmatched&sort=name").status_code == 200
