"""One box, six kinds of paste. Each is named for the misreading it prevents."""

import pytest
from fastapi.testclient import TestClient

from staffing import db, pastekinds
from staffing.api import create_app

POST = ("Senior ML Engineer\nRate: $80/hr on W2, hybrid.\nAcme Staffing is hiring for a client.\n"
        "Responsibilities: build data pipelines in Python and Spark. " + "x " * 150
        + "\nRequirements: PyTorch, SQL, 5 years of experience with AWS.")


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        for name in ("Acme Staffing", "Beta Recruiting"):
            db.upsert_company(con, {"name": name, "category": "IT Staffing", "tier": 1})
        con.commit()
        c.ids = {x["name"]: x["id"] for x in c.get("/api/companies").json()}
        yield c


def read(client, text):
    return client.post("/api/paste/smart", json={"text": text}).json()


def test_the_kinds_module_passes_its_own_self_check():
    pastekinds._demo()


def test_several_addresses_are_several_people_and_one_on_file_is_marked(client):
    client.post("/api/contacts", json={"name": "Dana Lee", "email": "Dana@Acme.test"})
    r = read(client, "Dana Lee <dana@acme.test>, Sam Roe <sam@beta.test>; x@cora.test")
    assert r["kind"] == "people"
    assert [(p["name"], p["known"]) for p in r["people"]] == [
        ("Dana Lee", True), ("Sam Roe", False), ("", False)]     # no name made from an address


def test_short_lines_are_firms_and_a_board_comes_only_from_a_link_in_the_line(client):
    r = read(client, "Acme Staffing\nCora Partners | https://boards.greenhouse.io/corap\n"
                     "Dyne Talent")
    assert r["kind"] == "firms"
    rows = {f["name"]: (f["known"], f["board_type"], f["board_slug"]) for f in r["firms"]}
    assert rows == {"Acme Staffing": (True, "", ""),
                    "Cora Partners": (False, "greenhouse", "corap"),
                    "Dyne Talent": (False, "", "")}


def test_a_signature_is_one_person_not_a_list_of_firms(client):
    r = read(client, "Thanks & Regards,\nDana Lee\nSenior Technical Recruiter | "
                     "Motion Recruitment Inc.\ndana.lee@motion.test | (312) 555-0144")
    assert r["kind"] == "person" and r["person"]["fields"]["name"] == "Dana Lee"


def test_a_job_post_names_its_skills_and_the_firm_on_your_list(client):
    r = read(client, POST)
    assert r["kind"] == "job_post" and r["post"]["title"] == "Senior ML Engineer"
    assert "Python" in r["post"]["skills"] and r["firm"]["name"] == "Acme Staffing"


def test_text_with_a_known_recruiters_address_is_their_reply(client):
    dana = client.post("/api/contacts", json={"name": "Dana Lee", "email": "dana@acme.test",
                                              "company_id": client.ids["Acme Staffing"]}).json()
    r = read(client, "Can we talk tomorrow?\n\nDana Lee\ndana@acme.test")
    assert r["kind"] == "reply" and r["contact"]["id"] == dana["id"]
    assert r["task"]["kind"] == "call"


def test_a_firm_a_step_and_a_day_is_an_invitation_and_without_a_day_it_is_not(client):
    r = read(client, "Your interview with Beta Recruiting is on Thursday at 2pm.")
    assert r["kind"] == "invite" and r["firm"]["name"] == "Beta Recruiting"
    assert r["task"]["kind"] == "interview"
    vague = read(client, "Beta Recruiting may set up an interview at some point.")
    assert vague["kind"] == "person"


def test_reading_writes_nothing_and_an_empty_or_huge_paste_is_refused(client):
    read(client, "Sam Roe <sam@beta.test>, Ann Poe <ann@beta.test>")
    read(client, "Cora Partners\nDyne Talent")
    assert client.get("/api/contacts").json() == []
    assert len(client.get("/api/companies").json()) == 2
    assert client.post("/api/paste/smart", json={"text": " "}).status_code == 400
    assert client.post("/api/paste/smart", json={"text": "x" * 20_001}).status_code == 400


def test_a_chip_forces_one_of_the_three_kinds_read_from_the_text_and_nothing_else(client):
    one_person = "Dana Lee\nTechnical Recruiter\nAcme Staffing\ndana@acme.test"
    forced = client.post("/api/paste/smart", json={"text": one_person, "as": "firms"}).json()
    assert forced["kind"] == "firms" and forced["why"] == "you asked for it"
    for bad in ("reply", "invite", "person", "everything"):
        r = client.post("/api/paste/smart", json={"text": one_person, "as": bad})
        assert r.status_code == 400, bad
