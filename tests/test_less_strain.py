"""Eight features that take steps off the owner: a reply read, last contact, a
keep-in-touch task, the reply rate, a notice for new roles, a calendar file,
mail logged from an export, and offers compared."""

import sys
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from staffing import db, replyread
from staffing.api import create_app
from staffing.constants import KEEP_WARM_DAYS
from staffing.routes import roles

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import mail_log  # noqa: E402


def ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        for i, name in enumerate(("Acme", "Beta", "Cora", "Dyne", "Evo", "Fyn")):
            db.upsert_company(con, {"name": name, "category": "IT Staffing", "tier": 1 + i % 2})
        con.commit()
        c.con = con
        c.path = tmp_path / "t.db"
        c.ids = {x["name"]: x["id"] for x in c.get("/api/companies").json()}
        yield c


def person(client, name, firm, email=""):
    return client.post("/api/contacts", json={
        "name": name, "company_id": client.ids[firm], "email": email}).json()


def touch(client, direction, days_ago, contact=None, firm=None, channel="email"):
    body = {"channel": channel, "direction": direction, "body": "x", "at": ago(days_ago)}
    if contact:
        body["contact_id"] = contact["id"]
    if firm:
        body["company_id"] = client.ids[firm]
    return client.post("/api/interactions", json=body)


# --- T1 -----------------------------------------------------------------------

def test_the_reply_reader_passes_its_own_self_check():
    replyread._demo()


def test_a_pasted_reply_proposes_a_step_and_writes_nothing(client):
    """It proposes. Logging the reply and adding the task are the page's two
    calls, made only when you accept."""
    dana = person(client, "Dana Lee", "Acme", "dana@acme.test")
    r = client.post("/api/replies/read",
                    json={"text": "Can we talk tomorrow? The client pays $80/hr on W2."}).json()
    assert r["task"]["kind"] == "call" and r["task"]["due"] == ago(-1)
    assert {f["label"] for f in r["facts"]} >= {"Hourly rate", "Terms"}
    assert client.get(f"/api/interactions?contact_id={dana['id']}").json() == []
    assert client.get("/api/tasks").json() == []
    assert client.post("/api/replies/read", json={"text": "  "}).status_code == 400


# --- T2 -----------------------------------------------------------------------

def test_last_contact_is_the_day_it_happened_and_the_stale_sort_puts_the_oldest_first(client):
    a = person(client, "Ann", "Acme")
    b = person(client, "Bob", "Beta")
    c = person(client, "Cyd", "Cora")
    touch(client, "out", 40, contact=a)
    touch(client, "in", 30, contact=a)
    touch(client, "out", 90, contact=b)
    touch(client, "out", 5, contact=b)
    rows = {p["name"]: p for p in client.get("/api/contacts").json()}
    assert (rows["Ann"]["last_contact"], rows["Ann"]["last_direction"]) == (ago(30), "in")
    assert rows["Bob"]["touches"] == 2 and rows["Cyd"]["last_contact"] is None
    order = [p["name"] for p in client.get("/api/contacts?sort=stale").json()]
    assert order == ["Ann", "Bob", "Cyd"]             # oldest contact first, never-contacted last
    assert [p["name"] for p in client.get("/api/contacts?filter=replied").json()] == ["Ann"]
    assert client.get("/api/contacts?sort=oldest").status_code == 400
    assert c["id"]


# --- T3 -----------------------------------------------------------------------

def test_one_keep_in_touch_task_after_a_reply_and_a_long_silence(client):
    ann = person(client, "Ann", "Acme")       # replied, then silence
    bob = person(client, "Bob", "Beta")       # never replied
    cyd = person(client, "Cyd", "Cora")       # replied last week
    touch(client, "in", KEEP_WARM_DAYS + 1, contact=ann)
    touch(client, "out", KEEP_WARM_DAYS + 30, contact=bob)
    touch(client, "in", 7, contact=cyd)
    client.get("/api/today")
    client.get("/api/today")                  # a second look adds no second task
    warm = [t for t in client.get("/api/tasks").json() if t["kind"] == "keep_warm"]
    assert [t["contact_id"] for t in warm] == [ann["id"]]
    d = client.get(f"/api/tasks/{warm[0]['id']}/draft?kind=keep_warm").json()
    assert d["text"].startswith("Hi Ann") and d["text"].count(".") <= 3

    # switched off: the open one closes, and none is added again
    off = client.post(f"/api/contacts/{ann['id']}/keep-warm", json={"on": False})
    assert off.status_code == 200
    client.get("/api/today")
    assert not [t for t in client.get("/api/tasks").json() if t["kind"] == "keep_warm"]
    # switched on again: deleting one row is the whole restore
    client.post(f"/api/contacts/{ann['id']}/keep-warm", json={"on": True})
    client.get("/api/today")
    assert len([t for t in client.get("/api/tasks").json() if t["kind"] == "keep_warm"]) == 1


# --- T4 -----------------------------------------------------------------------

def test_the_reply_rate_counts_firms_not_messages_and_says_when_there_are_too_few(client):
    for firm in ("Acme", "Beta", "Cora", "Dyne"):
        touch(client, "out", 20, firm=firm)
    touch(client, "out", 10, firm="Acme")             # a second note to one firm
    touch(client, "in", 5, firm="Acme")
    few = client.get("/api/insights").json()["replies"]
    assert (few["wrote"], few["replied"], few["enough"]) == (4, 1, False)
    for firm in ("Evo", "Fyn"):
        touch(client, "out", 20, firm=firm, channel="linkedin")
    touch(client, "in", 2, firm="Evo")
    r = client.get("/api/insights").json()["replies"]
    assert (r["wrote"], r["replied"], r["enough"]) == (6, 2, True)   # 33 percent
    assert round(100 * r["replied"] / r["wrote"]) == 33
    by = {x["key"]: (x["wrote"], x["replied"]) for x in r["by_channel"]}
    assert by == {"email": (4, 1), "linkedin": (2, 1)}


def test_done_logs_email_for_a_firm_whose_one_recruiter_has_only_an_address(client):
    """Every finished note was logged as LinkedIn, and 497 of 503 people on file
    have an address and no profile."""
    person(client, "Ann", "Acme", "ann@acme.test")
    client.post("/api/queue/start", json={"company_ids": [client.ids["Acme"]]})
    note = next(t for t in client.get("/api/tasks").json() if t["kind"] == "outreach")
    client.post(f"/api/tasks/{note['id']}/done")
    by = client.get("/api/insights").json()["replies"]["by_channel"]
    assert [(x["key"], x["wrote"]) for x in by] == [("email", 1)]


def test_a_reply_before_your_first_note_is_not_a_reply_to_it(client):
    touch(client, "in", 30, firm="Acme")
    touch(client, "out", 10, firm="Acme")
    assert client.get("/api/insights").json()["replies"]["replied"] == 0


# --- T5 -----------------------------------------------------------------------

def test_the_bell_counts_only_new_roles_that_fit(client, monkeypatch):
    a = client.ids["Acme"]
    client.patch(f"/api/companies/{a}", json={"board_type": "greenhouse", "board_slug": "acme"})
    jobs = [{"title": "AI Engineer", "url": "https://x.test/1", "location": "", "posted": "",
             "description": "Python, PyTorch, SQL, Docker, Kafka and Terraform."},  # 5 of 6
            {"title": "ML Engineer", "url": "https://x.test/2", "location": "", "posted": "",
             "description": "Golang, Rust, Kafka and Flink."}]                     # 0 of 4
    monkeypatch.setattr(roles, "fetch_postings", lambda *x, **k: jobs)
    client.post(f"/api/roles/refresh/{a}", json={"terms": "ai, ml"})
    titles = [n["title"] for n in client.get("/api/notices").json()["notices"]]
    assert not any("fit your resume" in t for t in titles)              # no resume, no claim
    client.put("/api/profile", json={"resume_text": "Python, PyTorch, SQL, Docker and Kafka."})
    titles = [n["title"] for n in client.get("/api/notices").json()["notices"]]
    assert "1 new role(s) fit your resume" in titles
    # a post that names few skills is not a fit, whatever its percent
    client.put("/api/profile", json={"resume_text": "Golang, Rust, Kafka and Flink."})
    titles = [n["title"] for n in client.get("/api/notices").json()["notices"]]
    assert not any("fit your resume" in t for t in titles)          # 4 of 4, under 6 named


# --- T6 -----------------------------------------------------------------------

def test_the_calendar_file_holds_the_dated_tasks_and_no_others(client):
    a = client.ids["Acme"]
    day = ago(-3)
    client.post("/api/tasks", json={"company_id": a, "kind": "interview", "due": day,
                                    "notes": "with Priya; on site, floor 2"})
    client.post("/api/tasks", json={"company_id": a, "kind": "call", "due": ago(-1)})
    client.post("/api/queue/start", json={"company_ids": [a]})    # apply, outreach: not events
    r = client.get("/api/tasks.ics")
    text = r.text
    assert r.headers["content-type"].startswith("text/calendar")
    assert text.startswith("BEGIN:VCALENDAR") and text.count("BEGIN:VEVENT") == 2
    assert f"DTSTART;VALUE=DATE:{day.replace('-', '')}" in text
    assert "DESCRIPTION:with Priya\\; on site\\, floor 2" in text         # escaped, not broken
    assert "\r\n" in text


# --- T7 -----------------------------------------------------------------------

def _eml(folder, name, sender, to, subject, days_ago):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, to, subject
    when = date.today() - timedelta(days=days_ago)
    m["Date"] = when.strftime("%a, %d %b %Y 10:00:00 +0000")
    m.set_content("a body that must not be stored")
    (folder / name).write_bytes(m.as_bytes())


def test_mail_is_logged_by_address_once_and_never_its_body(client, tmp_path):
    dana = person(client, "Dana Lee", "Acme", "dana@acme.test")
    box = tmp_path / "mail"
    box.mkdir()
    _eml(box, "1.eml", "Dana Lee <dana@acme.test>", "me@home.test", "Re: ML role", 4)
    _eml(box, "2.eml", "me@home.test", "DANA@acme.test", "ML role", 6)
    _eml(box, "3.eml", "stranger@else.test", "me@home.test", "Hello", 2)

    report = mail_log.log(client.con, box, {"me@home.test"}, write=False)
    assert (report["messages"], report["matched"], report["unmatched"]) == (3, 2, 1)
    assert report["added"] == 2
    # a report writes nothing
    assert client.get(f"/api/interactions?contact_id={dana['id']}").json() == []

    first = mail_log.log(client.con, box, {"me@home.test"}, write=True)
    again = mail_log.log(client.con, box, {"me@home.test"}, write=True)
    assert (first["added"], again["added"], again["already"]) == (2, 0, 2)
    rows = client.get(f"/api/interactions?contact_id={dana['id']}").json()
    assert sorted((r["direction"], r["at"], r["body"]) for r in rows) == [
        ("in", ago(4), "Email: Re: ML role"), ("out", ago(6), "Email: ML role")]
    assert not any("must not be stored" in r["body"] for r in rows)
    assert all(r["company_id"] == client.ids["Acme"] for r in rows)


def test_mail_log_will_not_start_without_your_own_address(client, tmp_path):
    with pytest.raises(SystemExit):
        mail_log.main([str(tmp_path)])


# --- T8 -----------------------------------------------------------------------

def test_two_offers_are_ranked_by_what_each_is_worth_not_by_rate_times_2080(client):
    a, b = client.ids["Acme"], client.ids["Beta"]
    s1 = client.post(f"/api/companies/{a}/submissions", json={"client": "Globex"}).json()["id"]
    s2 = client.post(f"/api/companies/{b}/submissions", json={"client": "Initech"}).json()["id"]
    one = client.put(f"/api/submissions/{s1}/offer",
                     json={"pay": "$80", "basis": "hourly", "terms": "W2"}).json()
    assert one["yearly"] == 166_400                     # 80 x 2,080
    client.put(f"/api/submissions/{s2}/offer", json={"pay": "150,000", "basis": "salary"})
    got = client.get("/api/offers").json()
    # $80 an hour on W2 is 40 hours for 48 weeks: 153,600. Still above 150,000.
    assert [(o["company"], o["yearly"], o["comparable"], o["below_top"])
            for o in got["offers"]] == [
        ("Acme", 166_400, 153_600, 0), ("Beta", 150_000, 150_000, 3_600)]
    # The same rate on C2C loses the employer's 7.65 percent and drops below.
    client.put(f"/api/submissions/{s1}/offer",
               json={"pay": "80", "basis": "hourly", "terms": "C2C"})
    got = client.get("/api/offers").json()
    assert [(o["company"], o["comparable"], o["below_top"]) for o in got["offers"]] == [
        ("Beta", 150_000, 0), ("Acme", 141_850, 8_150)]
    assert "Social Security" in got["offers"][1]["how"]
    assert got["hours_per_year"] == 2080
    assert client.get(f"/api/companies/{a}").json()["submissions"][0]["offer"]["basis"] == "hourly"
    for bad in ({"pay": "lots", "basis": "hourly"}, {"pay": 80, "basis": "daily"},
                {"pay": 0, "basis": "salary"}):
        assert client.put(f"/api/submissions/{s1}/offer", json=bad).status_code == 400
    assert client.put("/api/submissions/999/offer",
                      json={"pay": 1, "basis": "salary"}).status_code == 404


def test_the_calculator_compares_rates_and_writes_nothing(client):
    got = client.post("/api/pay/compare", json={"rates": [
        {"pay": "70", "basis": "hourly", "terms": "C2C"},
        {"pay": "60", "basis": "hourly", "terms": "W2"},
        {"pay": "$120,000", "basis": "salary", "terms": ""}]}).json()["rates"]
    assert [(r["comparable"], r["below_top"]) for r in got] == [
        (124_118, 0), (115_200, 8_918), (120_000, 4_118)]
    assert client.get("/api/offers").json()["offers"] == []
    for bad in ({"rates": []}, {"rates": "x"}, {"rates": [{"pay": "inf", "basis": "hourly"}]},
                {"rates": [{"pay": 80, "basis": "daily"}]}, {"rates": [None]},
                {"rates": [{"pay": 1, "basis": "salary"}] * 7}):
        assert client.post("/api/pay/compare", json=bad).status_code == 400, bad


def test_the_pay_arithmetic_passes_its_own_self_check():
    from staffing import payterms
    payterms._demo()


# --- who a contact is, which resume went, a backup on request ---------------------

def test_a_contact_can_be_something_other_than_a_recruiter_and_back(client):
    ann = person(client, "Ann", "Acme")
    bob = person(client, "Bob", "Beta")
    assert {p["name"]: p["kind"] for p in client.get("/api/contacts").json()} == {
        "Ann": "recruiter", "Bob": "recruiter"}
    r = client.post(f"/api/contacts/{ann['id']}/kind", json={"kind": "hiring_manager"}).json()
    assert r["label"] == "Hiring manager"
    assert [p["name"] for p in client.get("/api/contacts?filter=network").json()] == ["Ann"]
    client.post(f"/api/contacts/{ann['id']}/kind", json={"kind": "recruiter"})
    assert client.get("/api/contacts?filter=network").json() == []
    assert client.post(f"/api/contacts/{bob['id']}/kind", json={"kind": "boss"}).status_code == 400
    assert client.post("/api/contacts/999/kind", json={"kind": "peer"}).status_code == 404


def test_a_submission_records_which_resume_went(client):
    a = client.ids["Acme"]
    client.put("/api/profile", json={"resume_path": "C:/docs/resume-genai.pdf"})
    assert client.get(f"/api/companies/{a}").json()["resume_name"] == "resume-genai.pdf"
    client.post(f"/api/companies/{a}/submissions",
                json={"client": "Globex", "resume": "resume-genai.pdf"})
    rec = client.get(f"/api/companies/{a}").json()
    assert rec["submissions"][0]["resume"] == "resume-genai.pdf"
    said = [i["body"] for i in client.get(f"/api/interactions?company_id={a}").json()]
    assert "Submitted to Globex with resume-genai.pdf" in said


def test_a_backup_on_request_is_a_readable_copy(client):
    import sqlite3

    r = client.post("/api/backup").json()
    copy = sqlite3.connect(r["file"])
    assert copy.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 6
    copy.close()
    assert r["folder"].endswith("backups") and r["kept"] >= 1


# --- the second review's findings ---------------------------------------------------

def test_an_offer_that_is_not_a_finite_amount_is_refused_and_breaks_nothing(client):
    """ "inf" was stored, and then every read of every offer was a 500 for good."""
    a = client.ids["Acme"]
    sid = client.post(f"/api/companies/{a}/submissions", json={"client": "Globex"}).json()["id"]
    for bad in ("inf", "nan", "1e308", "-5"):
        r = client.put(f"/api/submissions/{sid}/offer", json={"pay": bad, "basis": "hourly"})
        assert r.status_code == 400, bad
    assert client.get("/api/offers").status_code == 200


def test_a_task_cannot_name_a_recruiter_at_another_firm(client):
    bob = person(client, "Bob", "Beta")
    r = client.post("/api/tasks", json={"company_id": client.ids["Acme"], "kind": "call",
                                        "contact_id": bob["id"]})
    assert r.status_code == 400 and "not at this firm" in r.json()["detail"]


def test_the_keep_in_touch_switch_takes_a_boolean_only(client):
    ann = person(client, "Ann", "Acme")
    r = client.post(f"/api/contacts/{ann['id']}/keep-warm", json={"on": "false"})
    assert r.status_code == 400


def test_a_calendar_line_is_folded_and_a_carriage_return_cannot_end_an_event(client):
    a = client.ids["Acme"]
    client.post("/api/tasks", json={"company_id": a, "kind": "call", "due": ago(-1),
                                    "notes": "x" * 200 + "\rEND:VEVENT"})
    text = client.get("/api/tasks.ics").text
    assert text.split("\r\n").count("END:VEVENT") == 1
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))


def test_a_mail_report_counts_a_repeated_message_once_and_names_the_undated(client, tmp_path):
    person(client, "Dana Lee", "Acme", "dana@acme.test")
    box = tmp_path / "mail"
    box.mkdir()
    _eml(box, "1.eml", "dana@acme.test", "me@home.test", "Re: ML role", 4)
    _eml(box, "2.eml", "dana@acme.test", "me@home.test", "Re: ML role", 4)     # the same again
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "dana@acme.test", "me@home.test", "no date"
    m.set_content("x")
    (box / "3.eml").write_bytes(m.as_bytes())
    report = mail_log.log(client.con, box, {"me@home.test"}, write=False)
    assert (report["added"], report["already"], report["undated"]) == (1, 1, 1)
    assert mail_log.log(client.con, box, {"me@home.test"}, write=True)["added"] == 1

