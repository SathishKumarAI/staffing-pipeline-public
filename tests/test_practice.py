"""Practice: today's pair, a saved answer, the counts, and the Journal seeing it."""

from datetime import date

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "t.db")) as c:
        yield c


def test_the_page_offers_a_question_from_the_playbook_and_nothing_done_yet(client):
    p = client.get("/api/practice").json()
    assert p["question"] in p["questions"] and len(p["questions"]) >= 20
    assert (p["total"], p["this_week"], p["done_today"]) == (0, 0, False)


def test_a_saved_answer_counts_here_and_in_the_journal(client):
    q = client.get("/api/practice").json()["question"]
    r = client.post("/api/practice", json={"skill": "spark", "question": q,
                                           "answer": " Situation: ... Result: 30% faster. "})
    assert r.status_code == 200
    p = client.get("/api/practice").json()
    assert (p["total"], p["this_week"], p["done_today"]) == (1, 1, True)
    assert p["by_skill"] == [["spark", 1]]
    assert p["history"][0]["answer"] == "Situation: ... Result: 30% faster."
    today = date.today().isoformat()
    assert client.get(f"/api/journal/{today}").json()["practised"][0]["question"] == q
    assert client.get("/api/journal").json()["days"][0]["practised"] == 1


def test_an_empty_or_unanchored_answer_is_refused(client):
    blank = {"question": "Why?", "answer": "  "}
    assert client.post("/api/practice", json=blank).status_code == 400
    assert client.post("/api/practice", json={"answer": "an answer to nothing"}).status_code == 400
    assert client.post("/api/practice",
                       json={"question": "Why?", "answer": "x" * 5001}).status_code == 400
