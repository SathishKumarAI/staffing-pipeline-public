"""The API's trust boundary and its failure paths.

CORS names linkedin.com so the bookmarklet can reach one route. CORS is
per-app, though, not per-route — so without a guard that one allowance hands
every script running on a LinkedIn page the whole pipeline: read it, re-tier
it, start a week of work in it. These are the tests that say it does not.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from staffing.api import create_app
from tests.test_importer_and_api import _workbook

LINKEDIN = {"Origin": "https://www.linkedin.com"}


@pytest.fixture()
def client(tmp_path):
    app = create_app(tmp_path / "api.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        c.post("/api/import", json={"path": str(_workbook(tmp_path)), "field": "it"})
        yield c


def test_a_linkedin_page_may_capture(client):
    r = client.post("/api/capture", content='{"name":"Dana Lee"}',
                    headers={**LINKEDIN, "Content-Type": "text/plain"})
    assert r.status_code == 200
    # Chrome will not deliver a loopback response to a public https page without it
    assert r.headers["Access-Control-Allow-Private-Network"] == "true"


@pytest.mark.parametrize("method, path, kwargs", [
    ("get", "/api/companies", {}),
    ("get", "/api/export.csv", {}),
    ("get", "/api/profile", {}),
    ("post", "/api/retier", {"json": {"field": "finance"}}),
    ("post", "/api/queue/start", {"json": {"company_ids": [1, 2]}}),
    ("post", "/api/import", {"json": {"path": "anything.xlsx"}}),
])
def test_a_linkedin_page_may_reach_nothing_else(client, method, path, kwargs):
    r = getattr(client, method)(path, headers=LINKEDIN, **kwargs)
    assert r.status_code == 403
    assert "/api/capture" in r.json()["detail"]


def test_a_host_that_is_not_loopback_is_refused(client):
    """DNS rebinding: the page's own name pointed at 127.0.0.1. The Host header
    still carries that name, and it is the only thing that gives it away."""
    r = client.get("/api/stats", headers={"Host": "evil.example:8010"})
    assert r.status_code == 403
    assert client.get("/api/stats", headers={"Host": "127.0.0.1:8010"}).status_code == 200
    assert client.get("/api/stats", headers={"Host": "localhost:8010"}).status_code == 200


def test_a_cross_site_post_from_any_other_page_is_refused(client):
    """A simple POST is sent without asking CORS. Not reading the answer does
    not undo what it did."""
    evil = {"Origin": "https://evil.example"}
    assert client.post("/api/roles/employers", headers=evil).status_code == 403
    assert client.post("/api/capture", content="x", headers=evil).status_code == 403
    assert client.get("/api/stats", headers={"Origin": "null"}).status_code == 403
    own = {"Origin": "http://127.0.0.1:8010"}
    assert client.get("/api/stats", headers=own).status_code == 200


def test_the_same_routes_are_fine_from_the_apps_own_page(client):
    assert client.get("/api/companies").status_code == 200
    assert client.post("/api/retier", json={"field": "finance"}).status_code == 200


def test_an_unknown_field_is_refused_rather_than_flattening_every_tier(client):
    """No category matches a field that does not exist, so all 200 firms would
    quietly become tier 3 and the response would still read as a clean run."""
    assert client.post("/api/retier", json={"field": "underwater basket weaving"}
                       ).status_code == 400
    assert client.post("/api/import", json={"path": __file__, "field": "nope"}
                       ).status_code == 400
    assert {c["tier"] for c in client.get("/api/companies").json()} == {1, 3}


def test_an_unexpected_crash_reaches_the_ui_as_a_sentence(client, monkeypatch):
    """The UI reads `detail` off a failed response. An unhandled exception used
    to close the connection with nothing in that shape, so the page showed a
    silent no-op and only the terminal knew why."""
    # Patched where the route imported it, not where it is defined: the handler
    # under test is in api.py, but the name it calls lives in routes.queue.
    import staffing.routes.queue as queue_routes

    monkeypatch.setattr(queue_routes, "weekly_picks",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    r = client.get("/api/queue")
    assert r.status_code == 500
    assert r.json()["detail"] == "RuntimeError: boom"


def test_a_failed_start_leaves_no_half_started_company(client, monkeypatch):
    """Three tasks or none. A company marked started with two of its three tasks
    reads as work already done, and the missing one never gets queued again."""
    import staffing.api as api

    ids = [c["id"] for c in client.get("/api/companies").json()]
    calls = {"n": 0}
    real = api.db.add_task

    def flaky(con, cid, kind, *a, **k):
        calls["n"] += 1
        if calls["n"] == 5:            # partway through the second company
            raise RuntimeError("disk went away")
        return real(con, cid, kind, *a, **k)

    monkeypatch.setattr(api.db, "add_task", flaky)
    assert client.post("/api/queue/start", json={"company_ids": ids}).status_code == 500

    monkeypatch.undo()
    assert client.get("/api/tasks").json() == []
    assert all(c["started_at"] is None for c in client.get("/api/companies").json())


def test_only_the_capture_button_makes_a_request_and_all_four_stay_on_this_machine():
    """Four bookmark buttons run on other people's pages. The rule that keeps
    `/api/capture` the ONE route another site can reach holds only while the
    other three make no request at all: they open a tab on loopback and carry
    their text after the `#`, which a browser never sends. A `fetch(` added to
    either would need a second cross-origin route, and that is the change this
    test exists to make somebody think about."""
    from staffing.api import WEB_DIR

    scripts = {n: (WEB_DIR / n).read_text(encoding="utf-8")
               for n in ("bookmarklet.js", "bookmarklet-select.js", "bookmarklet-firm.js",
                         "bookmarklet-job.js")}
    for name, src in scripts.items():
        assert "http://127.0.0.1:__PORT__/" in src, name
        # No other address, of any kind, is written in any of them.
        assert src.count("://") == src.count("http://127.0.0.1:__PORT__/"), name
    for name in ("bookmarklet-select.js", "bookmarklet-firm.js", "bookmarklet-job.js"):
        code = "\n".join(line for line in scripts[name].splitlines()
                         if not line.lstrip().startswith(("/*", "*", "//")))
        for call in ("fetch(", "XMLHttpRequest", "sendBeacon", ".click()", ".submit("):
            assert call not in code, f"{name} must not {call}"

