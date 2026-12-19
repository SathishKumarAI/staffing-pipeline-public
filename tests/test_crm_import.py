"""The imported recruiter CRM, and the two things it must never confuse.

"You have not built this yet" and "there is nothing here" are different
answers, and a screen that renders them the same sends you looking for data
that was never imported. Same rule the job boards and the news panel live by.

The second thing: this database is **read-only** and **separate**. 7,470 people
of whom most are a bare email address must not reach `pipeline.db`, where 200
firms and a week of triage live.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from staffing import crm
from staffing.api import create_app
from tests.test_importer_and_api import _workbook

# The real schema, imported rather than copied. A hand-written miniature drifts
# the moment the ingest grows a column — it did, on the very next change, and
# five tests failed with "no such column: suspect" while the app was correct.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from crm_ingest import SCHEMA  # noqa: E402


def _build(path, rows, flags=()):
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    con.executescript("-- the real SCHEMA is above; nothing extra needed")
    for r in rows:
        cols = ", ".join(r)
        con.execute(f"INSERT INTO people ({cols}) VALUES ({', '.join('?' * len(r))})",
                    tuple(r.values()))
    con.execute("INSERT INTO provenance VALUES (1, 'company', 'derived:email-domain')")
    con.execute("INSERT INTO provenance VALUES (1, 'name', 'Master_Recruiters.xlsx#sheet1.xml')")
    con.execute("INSERT INTO conflicts VALUES "
                "(1, 'title', 'Recruiter', 'a.xlsx', 'Sourcer', 'b.xlsx')")
    con.execute("INSERT INTO sightings (person_id, role, seen_at, source) "
                "VALUES (1, 'Data Engineer', '2025-12-04', 'linkedin_jobs.xlsx')")
    for pid, flag, sev, detail in flags:
        con.execute("INSERT INTO flags VALUES (?, ?, ?, ?)", (pid, flag, sev, detail))
    con.commit()
    con.close()


@pytest.fixture()
def built(tmp_path):
    p = tmp_path / "crm.db"
    _build(p, [
        {"id": 1, "name": "Dana Lee", "company": "Acme", "company_key": "acme",
         "email": "dana@acme.com", "phone": "3125550144", "sightings_n": 1,
         "rows_merged": 3, "completeness": 0.83, "sources": "a.xlsx | b.xlsx"},
        {"id": 2, "name": "", "company": "Velovox", "company_key": "velovox",
         "email": "sam@velovox.com", "completeness": 0.33, "rows_merged": 1},
        {"id": 3, "name": "", "company": "", "email": "info@acme.com",
         "shared_mailbox": 1, "completeness": 0.16, "rows_merged": 1,
         "suspect": "low", "flag_count": 1},
        {"id": 4, "name": "", "company": "PwC", "company_key": "pwc",
         "email": "pwc.talentdesk@outlook.com", "completeness": 0.33,
         "rows_merged": 1, "suspect": "high", "flag_count": 1},
    ], flags=[
        (3, "shared-mailbox", "low", "a role address, not a person"),
        (4, "impersonation", "high", "names pwc but writes from outlook.com"),
    ])
    return p


def test_a_missing_import_is_not_an_empty_one(tmp_path):
    """The whole point. An unbuilt file answers with the command that builds
    it, not with zero rows — those look identical on screen and are not."""
    s = crm.stats(tmp_path / "never-built.db")
    assert s["available"] is False
    assert "crm_ingest.py" in s["hint"]
    assert crm.people(path=tmp_path / "never-built.db")["available"] is False
    assert crm.person(1, path=tmp_path / "never-built.db") is None


def test_stats_count_the_tiers_rather_than_just_the_rows(built):
    s = crm.stats(built)
    assert s["available"] is True
    assert s["people"] == 4
    # "3 contacts" would be the lie: only one is usable for outreach.
    assert s["workable"] == 1
    assert s["email_only"] == 3
    assert s["shared_mailbox"] == 1
    assert s["derived_company"] == 1


def test_the_tier_filter_narrows_and_reports_the_total(built):
    r = crm.people(tier="workable", path=built)
    assert [p["name"] for p in r["people"]] == ["Dana Lee"]
    assert r["total"] == 1
    assert crm.people(path=built)["total"] == 4


def test_search_matches_a_firm_as_well_as_a_person(built):
    assert crm.people(q="velovox", path=built)["total"] == 1
    assert crm.people(q="dana", path=built)["total"] == 1
    assert crm.people(q="nobody", path=built)["total"] == 0


def test_an_unknown_sort_falls_back_rather_than_reaching_sql(built):
    """`sort` is interpolated into ORDER BY because SQLite will not bind a
    column name, so it has to come from the allow-list and nowhere else."""
    r = crm.people(sort="name; DROP TABLE people", path=built)
    assert r["available"] is True and r["total"] == 4
    assert crm.stats(built)["people"] == 4        # still there


def test_a_record_carries_its_own_audit_trail(built):
    p = crm.person(1, path=built)
    assert p["name"] == "Dana Lee"
    assert {x["field"] for x in p["provenance"]} == {"company", "name"}
    assert any(x["source"].startswith("derived") for x in p["provenance"])
    assert p["conflicts"][0]["kept"] == "Recruiter"
    assert p["sightings"][0]["role"] == "Data Engineer"


def test_the_import_is_opened_read_only(built):
    """It is rebuildable from the exports; the pipeline database is not. A
    write reaching the wrong one is the failure worth preventing."""
    con = crm._connect(built)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("UPDATE people SET name = 'x' WHERE id = 1")
    con.close()


def test_every_route_answers_without_an_import(tmp_path, monkeypatch):
    """A machine with no import must still serve the whole app — the same
    guarantee the local model has."""
    monkeypatch.setattr(crm, "CRM_DB_PATH", tmp_path / "absent.db")
    app = create_app(tmp_path / "pipeline.db")
    with TestClient(app) as c:
        assert c.get("/api/crm/stats").json()["available"] is False
        assert c.get("/api/crm").json()["available"] is False
        assert c.get("/api/crm/1").status_code == 404
        for path in ("/api/stats", "/api/today", "/api/board", "/api/companies", "/crm"):
            assert c.get(path).status_code == 200, path


def test_an_impersonation_is_flagged_high_and_filterable(built):
    """The flag that actually protects you. Seven addresses in the real import
    name PwC, KPMG, SAP, Siemens, GE or Pfizer and write from a consumer
    mailbox — the opening move of a recruitment scam."""
    s = crm.stats(built)
    assert s["impersonation"] == 1
    assert s["suspect"] == 2
    assert crm.people(tier="impersonation", path=built)["total"] == 1
    p = crm.person(4, path=built)
    assert p["flags"][0]["severity"] == "high"
    assert "outlook.com" in p["flags"][0]["detail"]


def test_the_export_ships_only_the_filtered_rows(built):
    """An export that quietly hands over all 7,470 when the screen shows 517 is
    how a bare mailing list ends up somewhere it should not be."""
    rows = crm.export_rows(tier="workable", path=built)
    assert rows[0] == crm.EXPORT_COLUMNS
    assert len(rows) == 2                      # header + Dana Lee
    assert rows[1][0] == "Dana Lee"
    everyone = crm.export_rows(path=built)
    assert len(everyone) == 5                  # header + four people
    # and the flags ride along, so a flagged row cannot be exported unmarked
    flagged = [r for r in everyone if r[3] == "pwc.talentdesk@outlook.com"][0]
    assert "high:impersonation" in flagged[-1]


def test_export_of_an_unbuilt_import_is_a_header_and_nothing_else(tmp_path):
    assert crm.export_rows(path=tmp_path / "absent.db") == [crm.EXPORT_COLUMNS]


def test_a_person_becomes_a_contact_through_the_one_create_path(tmp_path, monkeypatch):
    """The import is a pile; contacts is people you are dealing with. The door
    between them is a GET that writes nothing plus the same POST /api/contacts
    the bookmarklet uses — one writer, one set of rules."""
    crm_db = tmp_path / "crm.db"
    _build(crm_db, [
        {"id": 1, "name": "Dana Lee", "company": "Motion Recruitment",
         "company_key": "motionrecruitment", "email": "dana@motion.com",
         "phone": "3125550144", "rows_merged": 3, "sources": "a.xlsx",
         "completeness": 0.83},
    ])
    monkeypatch.setattr(crm, "CRM_DB_PATH", crm_db)
    app = create_app(tmp_path / "pipeline.db")
    with TestClient(app) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        before = len(c.get("/api/tasks").json())

        payload = c.get("/api/crm/1/as-contact").json()
        assert payload["email"] == "dana@motion.com"
        assert payload["source"] == "crm-import"
        assert "CRM import" in payload["notes"]        # the caveat travels with it

        made = c.post("/api/contacts", json=payload).json()
        assert made["email"] == "dana@motion.com" and made["phone"] == "3125550144"
        assert made["company_name"] == "Motion Recruitment"   # matched, not guessed
        # Same rule as the add form: you have not spoken to a row off a list.
        assert len(c.get("/api/tasks").json()) == before


def test_a_nameless_row_cannot_be_filed(tmp_path, monkeypatch):
    """6,848 of these are an address and nothing else. Filing one makes a
    contact called '' that you can never greet."""
    crm_db = tmp_path / "crm.db"
    _build(crm_db, [{"id": 1, "name": "", "email": "someone@acme.com"}])
    monkeypatch.setattr(crm, "CRM_DB_PATH", crm_db)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        r = c.get("/api/crm/1/as-contact")
        assert r.status_code == 400
        assert "no name" in r.json()["detail"]


def test_a_contact_can_hold_an_email_a_phone_and_a_booking_link(tmp_path):
    """Migration 3. Before it, a recruiter had a LinkedIn URL and nothing you
    could reach them by, so every real source was throwing those away."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        made = c.post("/api/contacts", json={
            "name": "Sam Ortiz", "email": "SAM@Acme.com ", "phone": "(312) 555-0144",
            "scheduling_link": "https://cal.example/sam"}).json()
        assert made["email"] == "sam@acme.com"        # normalised on the way in
        assert made["phone"] == "(312) 555-0144"
        assert made["scheduling_link"] == "https://cal.example/sam"
        r = c.patch(f"/api/contacts/{made['id']}", json={"phone": "312-555-0100"})
        assert r.json()["phone"] == "312-555-0100"


def test_a_booking_link_and_a_phone_survive_an_edit(tmp_path):
    """Migration 3's columns have to be reachable from the edit path too, or
    they are three columns nobody can ever fill."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        made = c.post("/api/contacts", json={"name": "Dana Lee"}).json()
        r = c.patch(f"/api/contacts/{made['id']}", json={
            "email": "dana@acme.com", "phone": "312-555-0144",
            "scheduling_link": "https://cal.example/dana"}).json()
        assert r["email"] == "dana@acme.com"
        assert r["phone"] == "312-555-0144"
        assert r["scheduling_link"] == "https://cal.example/dana"
        # and the list route hands them to the screen that renders the copy buttons
        listed = c.get("/api/contacts").json()[0]
        assert listed["email"] == "dana@acme.com" and listed["phone"] == "312-555-0144"


# --- the paste parser -------------------------------------------------------

def test_paste_reads_a_signature_and_writes_nothing(tmp_path):
    """The whole feature: text in, fields out, nothing stored until you file."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        before = len(c.get("/api/contacts").json())
        r = c.post("/api/paste", json={"text":
            "Thanks & Regards,\nDana Lee\n"
            "Senior Technical Recruiter | Motion Recruitment Inc.\n"
            "dana.lee@motionrecruitment.com | (312) 555-0144\n"
            "Chicago, IL\nwww.linkedin.com/in/dana-lee\n"})
        f = r.json()["fields"]
        assert f["name"] == "Dana Lee"
        assert f["email"] == "dana.lee@motionrecruitment.com"
        assert f["profile_url"] == "https://www.linkedin.com/in/dana-lee"
        assert f["location"] == "Chicago, IL"
        assert len(c.get("/api/contacts").json()) == before     # nothing written


def test_paste_shows_the_line_each_field_came_from(tmp_path):
    """The evidence is the feature — it is what lets you catch a wrong name
    before you greet somebody with it."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        j = c.post("/api/paste", json={"text":
            "Sam Ortiz\nTalent Partner | Brooksource\nsam@brooksource.com\n"}).json()
        assert "Sam Ortiz" in j["evidence"]["name"]
        assert "sam@brooksource.com" in j["evidence"]["email"]


def test_paste_never_takes_a_company_from_a_consumer_mailbox(tmp_path):
    """gmail.com says where somebody reads mail, not who employs them."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        j = c.post("/api/paste", json={"text":
            "Priya Raman\nRecruiter\npriya.raman@gmail.com\n"}).json()
        assert j["fields"]["company"] == ""
        assert j["fields"]["name"] == "Priya Raman"


def test_paste_ignores_the_quoted_half_of_a_reply(tmp_path):
    """The signature under 'On … wrote:' belongs to the other person."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        j = c.post("/api/paste", json={"text":
            "Sure, happy to chat.\nSam Ortiz\nTalent Partner | Brooksource\n"
            "sam@brooksource.com\n\n"
            "On Tue, Dana Lee <dana@motion.com> wrote:\n> Hi Sam\n> Dana Lee\n"}).json()
        assert j["fields"]["email"] == "sam@brooksource.com"
        assert j["fields"]["name"] == "Sam Ortiz"


def test_paste_refuses_a_search_url_and_a_role_address(tmp_path):
    """The 2026-08-18 identity bug does not get back in through this door."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        j = c.post("/api/paste", json={"text":
            "Careers Team\ncareers@acme.com\n"
            "https://www.linkedin.com/search/results/people/?keywords=x\n"}).json()
        assert j["fields"]["profile_url"] == ""
        assert j["fields"]["email"] == ""


def test_paste_refuses_an_empty_or_enormous_body(tmp_path):
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        assert c.post("/api/paste", json={"text": "   "}).status_code == 400
        assert c.post("/api/paste", json={"text": "x" * 20_001}).status_code == 400


def test_one_linkedin_url_two_spellings_is_one_contact(tmp_path):
    """Pasted text rarely carries the scheme, so `www.linkedin.com/in/dana` and
    `https://www.linkedin.com/in/dana` would have been two identities for one
    person — and the partial unique index cannot see that they are the same."""
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/contacts", json={"name": "Dana Lee",
                                      "profile_url": "www.linkedin.com/in/dana-lee"})
        second = c.post("/api/contacts", json={
            "name": "Dana L", "profile_url": "https://www.linkedin.com/in/dana-lee/"})
        assert second.status_code == 409


# --- filing a whole filtered set -------------------------------------------

def _bulk_fixture(tmp_path, monkeypatch):
    crm_db = tmp_path / "crm.db"
    _build(crm_db, [
        {"id": 1, "name": "Dana Lee", "company": "Motion Recruitment",
         "company_key": "motionrecruitment", "email": "dana@motion.com",
         "completeness": 0.83},
        {"id": 2, "name": "Sam Ortiz", "company": "Brooksource",
         "company_key": "brooksource", "phone": "3125550144", "completeness": 0.6},
        {"id": 3, "name": "", "company": "Acme", "company_key": "acme",
         "email": "someone@acme.com", "completeness": 0.3},
        {"id": 4, "name": "Fake Person", "company": "PwC", "company_key": "pwc",
         "email": "pwc.talentdesk@outlook.com", "suspect": "high",
         "flag_count": 1, "completeness": 0.7},
    ])
    monkeypatch.setattr(crm, "CRM_DB_PATH", crm_db)
    return crm_db


def test_bulk_filing_is_a_dry_run_until_asked_twice(tmp_path, monkeypatch):
    """It writes hundreds of rows into the database holding your real work, so
    it says exactly what it will do before doing any of it."""
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        plan = c.post("/api/crm/promote", json={"tier": "workable"}).json()
        assert plan["dry_run"] is True
        assert plan["would_file"] == 2                 # Dana and Sam
        assert plan["skipped"]["flagged high"] == 1    # never a probable scam
        assert len(c.get("/api/contacts").json()) == 0  # nothing written


def test_bulk_filing_refuses_the_flagged_and_the_nameless(tmp_path, monkeypatch):
    """Filing a probable scam beside the recruiters you deal with is how it
    stops looking like one; a contact called '' is one you cannot greet."""
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        r = c.post("/api/crm/promote",
                   json={"tier": "workable", "dry_run": False}).json()
        assert r["filed"] == 2
        names = {x["name"] for x in c.get("/api/contacts").json()}
        assert names == {"Dana Lee", "Sam Ortiz"}
        assert "Fake Person" not in names


def test_bulk_filing_twice_files_nobody_twice(tmp_path, monkeypatch):
    """Sam has a phone and neither an email nor a LinkedIn URL. On the first
    build of this, exactly those rows matched no dedupe key and filed again on
    every run — 12 of 517 against the real import."""
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False})
        again = c.post("/api/crm/promote",
                       json={"tier": "workable", "dry_run": False}).json()
        assert again["filed"] == 0
        assert again["skipped"]["already filed"] == 2
        assert len(c.get("/api/contacts").json()) == 2


def test_bulk_filing_queues_no_task_and_matches_firms(tmp_path, monkeypatch):
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        before = len(c.get("/api/tasks").json())
        c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False})
        assert len(c.get("/api/tasks").json()) == before
        dana = [x for x in c.get("/api/contacts").json() if x["name"] == "Dana Lee"][0]
        assert dana["company_name"] == "Motion Recruitment"   # matched, not guessed
        assert dana["source"] == "crm-import"


def test_bulk_filing_without_an_import_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(crm, "CRM_DB_PATH", tmp_path / "absent.db")
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        r = c.post("/api/crm/promote", json={"tier": "workable"})
        assert r.status_code == 400
        assert "crm_ingest" in r.json()["detail"]


# --- the recruiters list: narrowing and ordering ----------------------------

@pytest.fixture()
def peopled(tmp_path):
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        c.post("/api/contacts", json={"name": "Zoe Adams", "company": "Motion Recruitment",
                                      "email": "zoe@motion.com", "phone": "3125550144"})
        c.post("/api/contacts", json={"name": "Adam Zephyr", "company": "Nowhere Ltd",
                                      "email": "adam@nowhere.com"})
        c.post("/api/contacts", json={"name": "Mia Lane", "company": "Nowhere Ltd"})
        yield c


def test_the_list_can_be_narrowed_to_who_you_can_actually_reach(peopled):
    n = lambda **kw: len(peopled.get("/api/contacts", params=kw).json())  # noqa: E731
    assert n() == 3
    assert n(filter="email") == 2
    assert n(filter="phone") == 1
    assert n(filter="unreachable") == 1          # Mia has neither
    assert n(filter="matched") == 1              # only Zoe's firm is on the list
    assert n(filter="unmatched") == 2


def test_an_unknown_filter_is_refused_rather_than_ignored(peopled):
    """The value is interpolated into SQL, so it comes from the allow-list and
    nowhere else — and a name that is not on it is an **error**.

    Falling back to `1 = 1` used to answer 200 with every row, which on the real
    database meant `filter=has_phone` (the key is `phone`) returned all 505 and
    read as a filter that matched everyone. A renamed key or a typo must fail
    loudly; showing the wrong data with nothing saying so is worse than a 400.
    """
    r = peopled.get("/api/contacts", params={"filter": "1=1; DROP TABLE contacts"})
    assert r.status_code == 400
    assert len(peopled.get("/api/contacts").json()) == 3      # still there

    # The near-miss that started this, and the two that must keep working.
    assert peopled.get("/api/contacts", params={"filter": "has_phone"}).status_code == 400
    assert peopled.get("/api/contacts", params={"filter": ""}).status_code == 200
    assert peopled.get("/api/contacts", params={"filter": "phone"}).status_code == 200


def test_sorting_orders_by_what_it_says(peopled):
    names = lambda s: [x["name"] for x in  # noqa: E731
                       peopled.get("/api/contacts", params={"sort": s}).json()]
    assert names("name") == ["Adam Zephyr", "Mia Lane", "Zoe Adams"]
    # Most reachable first: an address and a number beats either alone.
    assert names("reachable")[0] == "Zoe Adams"
    assert names("reachable")[-1] == "Mia Lane"
    # Not a fallback: an unknown sort is an error, for the same reason an
    # unknown filter is — silently reordering by something else is invisible.
    assert peopled.get("/api/contacts", params={"sort": "nonsense"}).status_code == 400


def test_search_matches_the_firm_as_well_as_the_person(peopled):
    n = lambda q: len(peopled.get("/api/contacts", params={"q": q}).json())  # noqa: E731
    assert n("zoe") == 1
    assert n("nowhere") == 2          # company_raw
    assert n("motion") == 1           # the matched company's real name
    assert n("nobodyhere") == 0


# --- the import's sightings become history ---------------------------------

def test_filing_writes_each_posting_as_dated_system_history(tmp_path, monkeypatch):
    """Eleven roles a recruiter posted before you wrote to them is a timeline,
    and `interactions` is one. Dated the day it was SEEN - never today, or
    every gone-quiet number moves - and written as the app's own history, so
    nothing measuring silence counts it."""
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        r = c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False}).json()
        assert r["history_added"] == 1
        dana = [x for x in c.get("/api/contacts").json() if x["name"] == "Dana Lee"][0]
        log = c.get(f"/api/interactions?contact_id={dana['id']}").json()
        assert [(e["at"], e["channel"], e["direction"]) for e in log] == \
            [("2025-12-04", "system", "-")]
        assert "Data Engineer" in log[0]["body"]
        assert "→" not in log[0]["body"]      # board reads an arrow as a stage move
        assert c.get("/api/today").json()["quiet"] == []


def test_filing_again_backfills_history_once_and_files_nobody(tmp_path, monkeypatch):
    """The 505 already filed predate this. Running File again is how they get
    their history - through the same door - and a third run adds nothing."""
    _bulk_fixture(tmp_path, monkeypatch)
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False})
        dana = [x for x in c.get("/api/contacts").json() if x["name"] == "Dana Lee"][0]
        for e in c.get(f"/api/interactions?contact_id={dana['id']}").json():
            c.delete(f"/api/interactions/{e['id']}")      # as filed before this existed
        plan = c.post("/api/crm/promote", json={"tier": "workable"}).json()
        assert (plan["would_file"], plan["would_add_history"]) == (0, 1)
        again = c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False}).json()
        assert (again["filed"], again["history_added"]) == (0, 1)
        third = c.post("/api/crm/promote", json={"tier": "workable", "dry_run": False}).json()
        assert third["history_added"] == 0
        assert len(c.get(f"/api/interactions?contact_id={dana['id']}").json()) == 1


def test_a_sighting_date_is_read_whatever_shape_it_came_in():
    from staffing.routes.crm import _sighting_rows
    rows = _sighting_rows([
        {"role": "Sr AI/ML Engineer", "seen_at": "45996.5013680883", "source": "a.xlsx"},
        {"role": "Sr AI/ML Engineer", "seen_at": "45996.51474937805", "source": "b.xlsx"},
        {"role": "Data Engineer", "seen_at": "2025-12-01T10:00:00", "location": "Chicago"},
        {"role": "Undated", "seen_at": "", "source": "c.xlsx"},
        {"role": "", "seen_at": "2025-12-02", "source": "d.xlsx"},
    ])
    # The Excel serial is a day; the same role twice that day is one posting;
    # no date and no role are skipped, never dated today.
    assert [d for d, _ in rows] == ["2025-12-01", "2025-12-05"]


def test_recruiters_you_know_needs_a_recruiter_title_and_a_way_to_reach_them(tmp_path):
    p = tmp_path / "crm.db"
    _build(p, [
        {"id": 1, "name": "Dana Lee", "title": "Technical Recruiter",
         "linkedin": "https://www.linkedin.com/in/dana"},
        {"id": 2, "name": "Sam Roe", "title": "Talent Acquisition Partner",
         "email": "sam@acme.com"},
        {"id": 3, "name": "Kim Poe", "title": "Human Resources Manager",
         "linkedin": "https://www.linkedin.com/in/kim"},     # "resources" is not sourcing
        {"id": 4, "name": "Lu Wei", "title": "Recruiter"},  # no way to reach them
        {"id": 5, "name": "", "title": "Recruiter", "email": "x@acme.com"},
    ])
    got = crm.people(tier="recruiters", path=p)
    assert sorted(x["name"] for x in got["people"]) == ["Dana Lee", "Sam Roe"]
    assert crm.stats(p)["recruiters"] == 2


def test_an_unknown_crm_tier_or_sort_is_a_400(tmp_path, monkeypatch):
    monkeypatch.setattr(crm, "CRM_DB_PATH", tmp_path / "absent.db")
    with TestClient(create_app(tmp_path / "pipeline.db")) as c:
        assert c.get("/api/crm", params={"tier": "recruiter"}).status_code == 400
        assert c.get("/api/crm", params={"sort": "nonsense"}).status_code == 400
        assert c.get("/api/crm/export.csv", params={"tier": "nope"}).status_code == 400
        assert c.post("/api/crm/promote", json={"tier": "nope"}).status_code == 400
        assert c.get("/api/crm", params={"tier": "recruiters"}).status_code == 200
