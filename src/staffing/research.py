"""What a firm has been doing, and which board its own careers page names.

Owns the fetching, the guards and the parsing. Owns no route and no SQL — the
HTTP layer is `routes/research.py`, the storage is `db.queries`. A network trust
boundary reachable only through a route is a boundary that gets tested badly.

Two things are fetched, both of them public and neither of them a search API:

| Call | Reaches | Gives |
|---|---|---|
| `news(query)` | Bing News RSS | title, publisher, date, link — nothing else |
| `careers_board(website)` | their site + one careers hop | a board link **literally in the HTML** |

**Every item is title + publisher + date + link.** No summary, no sentiment, no
"they are hiring aggressively". A confident wrong fact repeated back to that
firm's own recruiter costs more than the whole feature is worth — the same rule
that stops a board slug being guessed from a domain.

**Google News was the planned source and cannot be used.**
`https://news.google.com/robots.txt` disallows `/rss/search` outright (checked
2026-08-20, for `*` and for our agent). Honouring robots and using that endpoint
are mutually exclusive, so the source moved to Bing News RSS, which allows it.
Swapping it again is one function: `NEWS_URL` plus the parse below.

The failure mode this module exists to avoid: *"could not reach"* and *"nothing
is happening at this firm"* must never render as the same thing. Everything here
raises `Unreachable` rather than returning an empty list.
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from .postings import board_from_url

UA = "staffing-pipeline/0.1"
TIMEOUT = 10.0
# The spec said 512 KB. Measured against real sites on 2026-08-20, deel.com and
# vercel.com both come back over it — and a homepage cut off mid-read that then
# names no board would be filed as "they have no board", which is the silent
# wrong answer this module exists to prevent. So the ceiling is higher and, past
# it, the read FAILS rather than returning what fits.
MAX_BYTES = 2 * 1024 * 1024
NEWS_URL = "https://www.bing.com/news/search?q={q}&format=RSS"
# Followed exactly once from the firm's own page, and only when the homepage
# named no board itself.
CAREERS_HINTS = ("career", "job", "join-us", "join_us", "work-with-us", "we-are-hiring")


class Unreachable(RuntimeError):
    """We could not read it. Distinct from "we read it and there was nothing"."""


def check_url(url: str) -> str:
    """Refuse anything that is not a public https address. Returns the url.

    The URL comes out of a spreadsheet, not out of your hands, so one bad row
    would otherwise point this fetcher at your own API on 127.0.0.1 — which has
    no auth precisely because it has no network surface. `is_global` is the
    stdlib's own answer for loopback, private, link-local and reserved space, so
    there is no hand-written range list here to get wrong.
    """
    p = urllib.parse.urlparse(url)
    if p.scheme != "https":
        raise Unreachable(f"only https is fetched, not {p.scheme or 'a relative url'}")
    if not p.hostname:
        raise Unreachable("no host in that URL")
    try:
        addrs = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except OSError as e:
        raise Unreachable(f"{p.hostname} did not resolve") from e
    for info in addrs:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            # A public name that resolves to 127.0.0.1 is the same attack with
            # an extra step, so this checks the address, not the string.
            raise Unreachable(f"{p.hostname} resolves to {ip}, which is not a public address")
    return url


class _OneHop(urllib.request.HTTPRedirectHandler):
    """One redirect, and the destination goes through `check_url` as well."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        if getattr(req, "hopped", False):
            raise Unreachable("more than one redirect")
        check_url(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.hopped = True
        return new


_opener = urllib.request.build_opener(_OneHop)
_robots: dict[str, urllib.robotparser.RobotFileParser] = {}


def _read(url: str, timeout: float = TIMEOUT) -> str:
    """Fetch, guarded, without consulting robots — which is itself a fetch."""
    check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with _opener.open(req, timeout=timeout) as r:      # noqa: S310 — checked above
        raw = r.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise Unreachable(f"that page is over {MAX_BYTES // 1024} KB, so it was not read "
                              f"— which is not the same as it naming no board")
        return raw.decode(r.headers.get_content_charset() or "utf-8", errors="replace")


def allowed(url: str) -> bool:
    """What the site published about being read, honoured. Cached per host.

    **Do not go back to `RobotFileParser.read()`.** It fetches with urllib's own
    User-Agent, which these firms' CDNs answer 403 to — and a 403 on robots.txt
    makes it set `disallow_all`, so a *blocked robots fetch* comes out
    indistinguishable from *the site refusing us*. Measured 2026-08-20: 8 of the
    first 12 real companies "refused" us that way, and apexsystems.com's actual
    robots.txt is a stock Drupal file that allows everything but `/admin`.

    So the file is read with our own agent and parsed. 401 or 403 on robots.txt
    itself IS an explicit refusal and is honoured as one; anything else — 404, a
    dead host, a timeout — means no rules were published, which is not a refusal.
    """
    p = urllib.parse.urlparse(url)
    host = f"{p.scheme}://{p.netloc}"
    rp = _robots.get(host)
    if rp is None:
        rp = _robots[host] = urllib.robotparser.RobotFileParser()
        try:
            rp.parse(_read(host + "/robots.txt").splitlines())
        except urllib.error.HTTPError as e:
            rp.parse([])
            rp.disallow_all = e.code in (401, 403)
        except Exception:                       # noqa: BLE001 — no rules is not a refusal
            rp.parse([])
    return rp.can_fetch(UA, url)


def fetch(url: str, timeout: float = TIMEOUT) -> str:
    """Read a public page, under every guard. Raises `Unreachable`, never lies."""
    check_url(url)
    if not allowed(url):
        raise Unreachable("robots.txt on that host asks us not to read this")
    try:
        return _read(url, timeout)
    except Unreachable:
        raise
    except Exception as e:                              # noqa: BLE001
        raise Unreachable(str(e)) from e


# --- news --------------------------------------------------------------------

def _published(item: ET.Element) -> str:
    """The feed's own date as YYYY-MM-DD, or '' when it did not say.

    '' is a real answer and the UI renders it as "date unknown". Substituting
    today would show a 2019 story as this week's news, which is the wrong fact in
    the worst direction.
    """
    raw = (item.findtext("pubDate") or "").strip()
    if not raw:
        return ""
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return ""


def _publisher(item: ET.Element) -> str:
    # Bing puts the publisher in a namespaced <Source>, and the namespace URI is
    # the query URL itself — so it is matched on local name, not on a fixed
    # namespace that changes with every search.
    for child in item:
        if child.tag.rsplit("}", 1)[-1].lower() == "source":
            return (child.text or child.get("url") or "").strip()
    return ""


def query_of(*terms: str) -> str:
    """`"Acme"` or `"Dana Lee" "Acme"` — each term quoted, so the feed matches the
    phrase rather than the words. Also the cache key, which is why the caller and
    the fetcher must both get it from here."""
    return " ".join(f'"{t.strip()}"' for t in terms if t and t.strip())


def _destination(link: str) -> str:
    """Bing wraps every result in `apiclick.aspx?...&url=<the real one>`.

    Unwrapped so the row shows where it actually goes: you decide whether an
    article is worth quoting to a recruiter by looking at who published it, and
    a redirector hides exactly that.
    """
    if "bing.com/news/apiclick" not in link:
        return link
    wrapped = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [""])[0]
    return wrapped or link


def news(*terms: str, limit: int = 8) -> list[dict]:
    """Headlines for a quoted query. Title, publisher, date, link — and nothing
    inferred from them."""
    query = query_of(*terms)
    if not query:
        return []
    url = NEWS_URL.format(q=urllib.parse.quote(query))
    try:
        root = ET.fromstring(fetch(url))
    except ET.ParseError as e:
        raise Unreachable(f"the news feed did not return XML ({e})") from e
    out = []
    for item in root.findall("./channel/item")[:limit]:
        link = _destination((item.findtext("link") or "").strip())
        title = (item.findtext("title") or "").strip()
        if title and link:
            out.append({"title": title, "url": link, "publisher": _publisher(item),
                        "published_at": _published(item), "query": query})
    return out


# --- the firm's own careers page ---------------------------------------------

_URLS = re.compile(r"""https?://[^\s"'<>)]+""")
_HREF = re.compile(r"""href\s*=\s*["']([^"']+)["']""", re.I)


def board_in_html(html: str) -> tuple[str, str]:
    """The first Greenhouse/Lever/Ashby board URL actually written in the page.

    Every candidate goes through `board_from_url`, the same parser the paste box
    uses, so there is one definition of what a board URL is. A domain that merely
    looks like a company name is never turned into a slug — that is the guess
    this repo refuses to make, and it reads identically to "nothing open".
    """
    for candidate in _URLS.findall(html):
        kind, slug = board_from_url(candidate)
        if kind:
            return kind, slug
    return "", ""


def careers_board(website: str) -> tuple[str, str, str]:
    """`(board_type, board_slug, where_it_was_found)`, or `('', '', '')`.

    Reads the firm's homepage, then follows **one** obvious careers link if the
    homepage named no board. Raising rather than returning empty is the whole
    point: "we could not reach their site" must not be filed as "they have no
    board".
    """
    site = (website or "").strip()
    if not site:
        raise Unreachable("no website on file for this firm")
    if not site.startswith("http"):
        site = "https://" + site
    html = fetch(site)
    kind, slug = board_in_html(html)
    if kind:
        return kind, slug, site
    for href in _HREF.findall(html):
        if any(h in href.lower() for h in CAREERS_HINTS):
            hop = urllib.parse.urljoin(site, href)
            kind, slug = board_in_html(fetch(hop))
            if kind:
                return kind, slug, hop
            break                       # one hop, taken or not
    return "", "", ""


def person_links(name: str, firm: str = "", profile_url: str = "") -> list[dict]:
    """Prebuilt searches you click. Nothing fetched, nothing stored.

    Automated retrieval of one person's web presence is the surveillance version
    of this feature; search engines block it and LinkedIn scraping is forbidden
    here anyway. These are the same searches you would type, minus the typing —
    and you judge the results.
    """
    name = (name or "").strip()
    firm = (firm or "").strip()
    if not name:
        return []
    query = f'"{name}" "{firm}"' if firm else f'"{name}"'
    out = [{"label": f"{query} on the web",
            "url": "https://duckduckgo.com/?q=" + urllib.parse.quote(query)}]
    if profile_url:
        out += [{"label": "Their profile", "url": profile_url},
                {"label": "Their recent activity",
                 "url": profile_url.rstrip("/") + "/recent-activity/all/"}]
    if firm:
        out.append({"label": f"People at {firm} on LinkedIn",
                    "url": "https://www.linkedin.com/search/results/people/?keywords="
                           + urllib.parse.quote(firm)})
    return out


def demo() -> None:
    """Runnable check of the guards — no network needed for any assertion here."""
    for bad in ("http://example.com", "https://127.0.0.1:8010/api/companies",
                "https://localhost/x", "https://10.0.0.5/x", "https://169.254.1.1/",
                "ftp://example.com", "/api/companies"):
        try:
            check_url(bad)
        except Unreachable:
            pass
        else:                                    # pragma: no cover - the failure path
            raise AssertionError(f"{bad} was allowed through")

    assert board_in_html('see <a href="https://boards.greenhouse.io/acme">jobs</a>') \
        == ("greenhouse", "acme")
    # a domain that merely reads like a company name is not a board
    assert board_in_html('<a href="https://acme.com/careers">Careers</a>') == ("", "")

    item = ET.fromstring("<item><title>T</title><link>https://x/1</link></item>")
    assert _published(item) == "", "an undated item must never borrow today's date"
    dated = ET.fromstring("<item><pubDate>Wed, 19 Aug 2026 08:12:00 GMT</pubDate></item>")
    assert _published(dated) == "2026-08-19"

    assert person_links("") == []
    assert all(link["url"].startswith("https://") for link in person_links("Dana Lee", "Acme"))
    print("research guards OK")


if __name__ == "__main__":
    demo()
