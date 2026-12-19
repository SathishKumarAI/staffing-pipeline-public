"""The first fetch that takes a URL out of your spreadsheet, and what it must
never do: reach your own API, guess a board slug, or make "we could not read it"
look like "there is nothing there".

Nothing here touches the network. `research.fetch` is patched where it is READ —
in `staffing.research` — because the routes call `research.news(...)`, which
closes over that module's own name.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from staffing import db, research
from staffing.api import create_app
from staffing.postings import board_from_url

FEED = """<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item><title>Acme Staffing opens a Dallas office</title>
        <link>http://www.bing.com/news/apiclick.aspx?ref=FexRss&amp;url=https%3a%2f%2fnews.example.com%2facme-dallas&amp;c=1</link>
        <pubDate>Wed, 19 Aug 2026 08:12:00 GMT</pubDate>
        <Source url="https://trade.example.com">Staffing Trade Weekly</Source></item>
  <item><title>Acme Staffing, undated</title>
        <link>https://news.example.com/acme-old</link></item>
</channel></rss>"""


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "t.db")
    with TestClient(app, raise_server_exceptions=False) as c:
        con = db.connect(tmp_path / "t.db")
        db.upsert_company(con, {"name": "Acme Staffing", "category": "IT Staffing",
                                "tier": 1, "website": "https://acme.example.com"})
        con.commit()
        c.con = con
        c.cid = db.one(con, "SELECT id FROM companies")["id"]
        yield c


# --- the guards --------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "http://example.com/",                      # plaintext
    "https://127.0.0.1:8010/api/companies",     # our own API, which has no auth
    "https://localhost/x",
    "https://10.1.2.3/x",                       # private
    "https://169.254.169.254/latest/meta-data", # link-local: the cloud metadata trick
    "/api/companies",                           # relative, from a malformed row
])
def test_fetch_refuses_private_and_loopback_urls(url):
    """The URL comes from a spreadsheet, not from you. One bad row must not turn
    this into a client for your own unauthenticated API."""
    with pytest.raises(research.Unreachable):
        research.check_url(url)


def test_fetch_rechecks_url_after_redirect(monkeypatch):
    """A public URL that redirects to 127.0.0.1 is the same attack with one extra
    step, so the destination is checked too — not just what was typed."""
    hop = research._OneHop()
    req = type("R", (), {"full_url": "https://example.com/"})()
    with pytest.raises(research.Unreachable):
        hop.redirect_request(req, None, 302, "Found", {}, "https://127.0.0.1:8010/api/companies")


def test_one_redirect_only(monkeypatch):
    """Two hops is a redirect chain, which is where a checked destination stops
    meaning anything."""
    monkeypatch.setattr(research, "check_url", lambda u: u)
    hop = research._OneHop()
    req = type("R", (), {"full_url": "https://example.com/", "hopped": True})()
    with pytest.raises(research.Unreachable):
        hop.redirect_request(req, None, 302, "Found", {}, "https://example.com/2")


def test_an_oversized_page_fails_rather_than_being_truncated(monkeypatch):
    """A homepage cut off mid-read that then names no board would be filed as
    "they have no board" — the silent wrong answer, dressed as a guard."""
    class _Response:
        headers = type("H", (), {"get_content_charset": lambda self: "utf-8"})()

        def read(self, n):
            return b"x" * n                      # always more than asked for

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(research, "_opener",
                        type("O", (), {"open": lambda self, req, timeout: _Response()})())
    with pytest.raises(research.Unreachable, match="not read"):
        research._read("https://example.com/")


# --- news --------------------------------------------------------------------

def test_undated_item_never_renders_as_today():
    """A 2019 story shown as this week's news is the wrong fact in the worst
    direction, so a feed that gave no date says exactly that."""
    undated = ET.fromstring("<item><title>x</title></item>")
    assert research._published(undated) == ""
    dated = ET.fromstring("<item><pubDate>Wed, 19 Aug 2026 08:12:00 GMT</pubDate></item>")
    assert research._published(dated) == "2026-08-19"


def test_news_returns_only_what_was_published(monkeypatch):
    """Title, publisher, date, link — and nothing derived from them. A summary is
    a fact you did not read, in a message to the people who would know."""
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: FEED)
    items = research.news("Acme Staffing")
    assert [i["title"] for i in items] == ["Acme Staffing opens a Dallas office",
                                           "Acme Staffing, undated"]
    # the feed's link is a redirector; the row shows where it actually goes, so
    # you can see who published it before you quote it to their recruiter
    assert items[0]["url"] == "https://news.example.com/acme-dallas"
    assert items[0]["publisher"] == "Staffing Trade Weekly"
    assert items[0]["published_at"] == "2026-08-19"
    assert items[1]["published_at"] == ""
    assert set(items[0]) == {"title", "url", "publisher", "published_at", "query"}


def test_dead_source_reads_as_unreachable_not_empty(client, monkeypatch):
    """The failure this whole repo is built to avoid: "we could not reach it" and
    "nothing is happening at this firm" must never render the same."""
    def dead(*a, **kw):
        raise research.Unreachable("the news feed is down")
    monkeypatch.setattr(research, "fetch", dead)

    r = client.get(f"/api/companies/{client.cid}/news")
    assert r.status_code == 502
    assert "could not reach" in r.json()["detail"]
    assert db.research_items(client.con, company_id=client.cid) == []


def test_research_is_cached_within_a_day(client, monkeypatch):
    """Re-opening a panel must not re-fetch — one company, one click is the whole
    contract with other people's servers."""
    calls = []
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: calls.append(url) or FEED)

    first = client.get(f"/api/companies/{client.cid}/news").json()
    assert len(calls) == 1 and first["cached"] is False and len(first["items"]) == 2

    second = client.get(f"/api/companies/{client.cid}/news").json()
    assert len(calls) == 1, "the second open re-fetched"
    assert second["cached"] is True and len(second["items"]) == 2

    # …and "look again" is the way past it, because that is your decision.
    client.get(f"/api/companies/{client.cid}/news?refresh=true")
    assert len(calls) == 2

    # A day later it goes and looks by itself.
    client.con.execute("UPDATE research SET retrieved_at = ?",
                       ((datetime.now() - timedelta(hours=25)).isoformat(timespec="seconds"),))
    client.con.commit()
    client.get(f"/api/companies/{client.cid}/news")
    assert len(calls) == 3


def test_a_search_that_found_nothing_is_cached_too(client, monkeypatch):
    """Found live: most firms have no news at all, and without a receipt for the
    empty answer their panel re-fetched on every single open."""
    empty = """<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>"""
    calls = []
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: calls.append(url) or empty)

    first = client.get(f"/api/companies/{client.cid}/news").json()
    assert first["items"] == [] and first["cached"] is False
    second = client.get(f"/api/companies/{client.cid}/news").json()
    assert second["items"] == [] and second["cached"] is True
    assert len(calls) == 1, "an empty answer was not cached"
    # …and the receipt that makes that work is never shown as an item
    assert db.research_items(client.con, company_id=client.cid) == []


def test_pinning_is_the_only_judgement_stored(client, monkeypatch):
    """Pinned items reach the draft panel as a link to open, never as text pasted
    into the message."""
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: FEED)
    items = client.get(f"/api/companies/{client.cid}/news").json()["items"]
    rid = items[0]["id"]
    assert client.post(f"/api/research/{rid}/pin").json()["pinned"] == 1

    client.post("/api/queue/start", json={"company_ids": [client.cid]})
    tid = [t for t in client.get("/api/tasks").json() if t["kind"] == "outreach"][0]["id"]
    draft = client.get(f"/api/tasks/{tid}/draft?kind=message").json()
    assert [p["title"] for p in draft["pinned"]] == ["Acme Staffing opens a Dallas office"]
    assert "Dallas" not in draft["text"], "a pinned headline is offered, never written for you"

    client.post(f"/api/research/{rid}/pin", json={"pinned": False})
    assert client.get(f"/api/tasks/{tid}/draft?kind=message").json()["pinned"] == []


# --- the careers page --------------------------------------------------------

def test_board_link_taken_only_on_exact_match():
    """The slug-guessing failure, re-entering through the careers page. A wrong
    guess shows another firm's jobs and reads exactly like "nothing open"."""
    assert research.board_in_html(
        'careers: <a href="https://boards.greenhouse.io/acmestaffing">jobs</a>') \
        == ("greenhouse", "acmestaffing")
    # the embed form, which is what a careers page usually carries
    assert research.board_in_html(
        '<script src="https://boards.greenhouse.io/embed/job_board/js?for=acme">') \
        == ("greenhouse", "acme")
    # a domain that merely reads like the company is never turned into a slug
    assert research.board_in_html('<a href="https://acmestaffing.com/careers">Careers</a>') \
        == ("", "")
    assert research.board_in_html("no links here at all") == ("", "")


def test_careers_scan_follows_one_hop_then_stops(monkeypatch):
    """One careers link, followed once. Not a crawl of someone else's website."""
    pages = {
        "https://acme.example.com": '<a href="/careers">Careers</a><a href="/jobs">Jobs</a>',
        "https://acme.example.com/careers": '<a href="/careers/eng">More</a>',
    }
    seen = []
    monkeypatch.setattr(research, "fetch",
                        lambda url, timeout=10.0: seen.append(url) or pages.get(url, ""))
    assert research.careers_board("https://acme.example.com") == ("", "", "")
    assert seen == ["https://acme.example.com", "https://acme.example.com/careers"]


def test_an_unreachable_site_is_not_recorded_as_checked(client, monkeypatch):
    """"Their site was down on a Tuesday" must not retire the firm as "they have
    no board" for good."""
    def dead(*a, **kw):
        raise research.Unreachable("connection refused")
    monkeypatch.setattr(research, "fetch", dead)

    assert client.post(f"/api/companies/{client.cid}/careers").status_code == 502
    c = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (client.cid,))
    assert c["board_checked"] == "", "an unreachable site was filed as checked"


def test_checked_with_no_board_is_distinct_from_never_checked(client, monkeypatch):
    """Two states would make "we did not look" and "they have no board"
    identical — the same lie in a different place."""
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: "<html>nothing</html>")
    before = db.one(client.con, "SELECT board_checked FROM companies WHERE id = ?", (client.cid,))
    assert before["board_checked"] == ""

    r = client.post(f"/api/companies/{client.cid}/careers").json()
    assert r["found"] is False and r["checked"]
    after = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (client.cid,))
    assert after["board_checked"] == r["checked"] and after["board_type"] == ""


def test_a_board_found_on_their_page_configures_postings(client, monkeypatch):
    """The safe half of BACKLOG item 3: read what the firm published, take the
    link literally, never infer the slug."""
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0:
                        '<a href="https://jobs.lever.co/acmestaffing">Open roles</a>')
    r = client.post(f"/api/companies/{client.cid}/careers").json()
    assert (r["found"], r["board_type"], r["board_slug"]) == (True, "lever", "acmestaffing")
    c = db.one(client.con, "SELECT * FROM companies WHERE id = ?", (client.cid,))
    assert (c["board_type"], c["board_slug"], bool(c["board_checked"])) \
        == ("lever", "acmestaffing", True)


def test_smartrecruiters_urls_are_understood():
    """A fourth board, same parser. Its API path must not read as a slug."""
    assert board_from_url("https://jobs.smartrecruiters.com/AcmeStaffing") \
        == ("smartrecruiters", "AcmeStaffing")
    assert board_from_url("https://careers.smartrecruiters.com/AcmeStaffing/74400012") \
        == ("smartrecruiters", "AcmeStaffing")
    assert board_from_url("https://api.smartrecruiters.com/v1/companies/X/postings") == ("", "")


# --- people ------------------------------------------------------------------

def test_person_research_is_links_not_retrieval():
    """Automated retrieval and storage of one person's web presence is the
    surveillance version of this feature. These are searches you click."""
    links = research.person_links("Dana Lee", "Acme Staffing",
                                  "https://www.linkedin.com/in/danalee")
    assert all(link["url"].startswith("https://") for link in links)
    assert any("recent-activity" in link["url"] for link in links)
    assert research.person_links("") == []


def test_a_person_row_carries_the_query_that_found_it(client, monkeypatch):
    """A quoted name still returns a different human with the same name, so the
    tool says which search found the article and never that it is about them."""
    monkeypatch.setattr(research, "fetch", lambda url, timeout=10.0: FEED)
    client.post("/api/contacts", json={"name": "Dana Lee", "company": "Acme Staffing"})
    ctid = client.get("/api/contacts").json()[0]["id"]

    r = client.get(f"/api/contacts/{ctid}/signal").json()
    assert r["query"] == '"Dana Lee" "Acme Staffing"'
    assert all(i["query"] == r["query"] for i in r["items"])
    assert any("duckduckgo" in link["url"] for link in r["links"])


def test_an_unmatched_person_gets_links_but_no_search(client, monkeypatch):
    """A name with no firm attached is a name search, and the false positives are
    the whole story."""
    def unexpected(*a, **kw):
        raise AssertionError("fetched news for a person with no firm")
    monkeypatch.setattr(research, "fetch", unexpected)
    client.post("/api/contacts", json={"name": "Dana Lee"})
    ctid = client.get("/api/contacts").json()[0]["id"]

    r = client.get(f"/api/contacts/{ctid}/signal").json()
    assert r["items"] == [] and r["links"] and r["note"]
