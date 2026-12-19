"""The stage board: who appears on it, and how long they have been sitting there."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import db
from staffing.api import create_app
from staffing.constants import STATUSES


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        for name in ("Acme Staffing", "Beta Recruiting", "Gamma Talent"):
            db.upsert_company(con, {"name": name, "category": "IT Staffing", "tier": 1})
        con.commit()
        c.con = con
        yield c


def days_ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


def test_board_excludes_companies_never_started(client):
    """200 cards in one Not Started column is a wall, not a board. Only work you
    actually picked up belongs here."""
    ids = [c["id"] for c in client.get("/api/companies").json()]
    client.post("/api/queue/start", json={"company_ids": ids[:1]})

    b = client.get("/api/board").json()
    assert b["in_play"] == 1
    assert [c["id"] for c in b["cards"]["Not Started"]] == ids[:1]   # started, not yet applied
    assert sum(len(v) for v in b["cards"].values()) == 1


def test_every_stage_gets_a_column_even_when_empty(client):
    """A stage that vanishes when empty makes "nothing at interview" and "we do
    not track interviews" look the same."""
    b = client.get("/api/board").json()
    assert b["columns"] == STATUSES
    assert set(b["cards"]) == set(STATUSES)


def test_days_in_stage_counts_from_the_last_status_change(client):
    """The number the board exists for. Counting from `started_at` regardless
    would say a firm that moved to Interview yesterday has been there a month."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    client.con.execute("UPDATE companies SET started_at = ? WHERE id = ?", (days_ago(30), cid))
    client.con.commit()

    # Straight after starting, the clock runs from when you started it.
    card = client.get("/api/board").json()["cards"]["Not Started"][0]
    assert card["days_in_stage"] == 30

    client.patch(f"/api/companies/{cid}", json={"status": "Interview"})
    client.con.execute("UPDATE interactions SET at = ? WHERE channel = 'system'", (days_ago(4),))
    client.con.commit()

    card = client.get("/api/board").json()["cards"]["Interview"][0]
    assert card["days_in_stage"] == 4


def test_a_card_says_when_the_firm_has_gone_quiet(client):
    """Same rule as Today, on the board: you wrote, they did not answer."""
    a, b_co, _ = client.get("/api/companies").json()
    client.post("/api/queue/start", json={"company_ids": [a["id"], b_co["id"]]})
    for cid in (a["id"], b_co["id"]):
        client.post("/api/interactions", json={
            "company_id": cid, "channel": "email", "direction": "out",
            "body": "sent", "at": days_ago(12)})
    client.post("/api/interactions", json={
        "company_id": b_co["id"], "channel": "email", "direction": "in",
        "body": "replied", "at": days_ago(2)})

    cards = {c["id"]: c for c in client.get("/api/board").json()["cards"]["Not Started"]}
    assert cards[a["id"]]["quiet"] is True
    assert cards[b_co["id"]]["quiet"] is False


def test_moving_a_card_moves_the_row_and_logs_it(client):
    """Drag is a PATCH like any other. If the board wrote status by its own path
    it would be a second place the log could be forgotten."""
    cid = client.get("/api/companies").json()[0]["id"]
    client.post("/api/queue/start", json={"company_ids": [cid]})
    client.patch(f"/api/companies/{cid}", json={"status": "Applied"})

    assert client.get("/api/board").json()["cards"]["Applied"][0]["id"] == cid
    assert db.one(client.con, "SELECT status FROM companies WHERE id = ?", (cid,))["status"] \
        == "Applied"
    log = client.get(f"/api/interactions?company_id={cid}").json()
    assert any(i["body"] == "Not Started → Applied" for i in log)


def test_a_firms_record_names_its_active_people_and_its_open_work(client):
    """The record joins what four screens held apart. Two ways it can lie: by
    listing somebody you dropped, which puts them back in front of you, and by
    listing another firm's people or tasks."""
    acme, beta = (c["id"] for c in client.get("/api/companies").json()[:2])
    client.post("/api/queue/start", json={"company_ids": [acme, beta]})
    names = {acme: client.get(f"/api/companies/{acme}").json()["name"],
             beta: client.get(f"/api/companies/{beta}").json()["name"]}
    kept = client.post("/api/contacts", json={"name": "Dana Lee", "company": names[acme]}).json()
    gone = client.post("/api/contacts", json={"name": "Sam Roe", "company": names[acme]}).json()
    client.post("/api/contacts", json={"name": "Pat Other", "company": names[beta]})
    reason = next(iter(client.get("/api/drop-reasons").json()))
    dropped = client.post(f"/api/contacts/{gone['id']}/drop", json={"reason": reason})
    assert dropped.status_code == 200

    r = client.get(f"/api/companies/{acme}").json()
    assert [p["id"] for p in r["contacts"]] == [kept["id"]]
    assert len(r["tasks"]) == 3
    assert {t["company_id"] for t in r["tasks"]} == {acme}
    assert set(r["kinds"]) >= {t["kind"] for t in r["tasks"]}
    assert client.get("/api/companies/999999").status_code == 404


def test_a_board_card_names_an_active_recruiter_and_never_a_dropped_one(client):
    """The card says who you know at the firm. Naming somebody you dropped
    would put them back in front of you on the one screen you look at daily."""
    acme = client.get("/api/companies").json()[0]
    client.post("/api/queue/start", json={"company_ids": [acme["id"]]})

    def card():
        cards = client.get("/api/board").json()["cards"]
        return next(c for col in cards.values() for c in col if c["id"] == acme["id"])

    assert (card()["contact_name"], card()["contacts_n"]) == (None, 0)
    first = client.post("/api/contacts", json={"name": "Dana Lee", "company": acme["name"]}).json()
    client.post("/api/contacts", json={"name": "Sam Roe", "company": acme["name"]})
    assert (card()["contact_name"], card()["contacts_n"]) == ("Dana Lee", 2)
    reason = next(iter(client.get("/api/drop-reasons").json()))
    client.post(f"/api/contacts/{first['id']}/drop", json={"reason": reason})
    assert (card()["contact_name"], card()["contacts_n"]) == ("Sam Roe", 1)

