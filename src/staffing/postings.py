"""Open roles for a company — only where the company tells us which board it uses.

Guessing a board slug from a website domain is how a job tool starts lying: a
wrong guess returns another firm's jobs, and no guess at all is indistinguishable
from "no openings". So a company has `board_type` + `board_slug` or it has no
postings here. Greenhouse, Lever, Ashby and SmartRecruiters publish plain JSON
with no key.

Set them from the UI once you find a firm's board URL, e.g.
    boards.greenhouse.io/acmestaffing        -> greenhouse      / acmestaffing
    jobs.lever.co/acmestaffing               -> lever           / acmestaffing
    jobs.ashbyhq.com/acmestaffing            -> ashby           / acmestaffing
    jobs.smartrecruiters.com/AcmeStaffing    -> smartrecruiters / AcmeStaffing

**Workable and Workday were considered and are not here.** Workday is
tenant-specific and POST-based, so it is not the same six lines as the rest.
Workable's public widget (`apply.workable.com/api/v1/widget/accounts/{slug}`)
answers 200 with `{"jobs": []}` for every one of the ~40 live accounts probed on
2026-08-20, its POST sibling agreeing `total: 0` — so nothing here could be shown
returning a real role, and a fetcher that always says "nothing open" is the exact
lie the module docstring above refuses to tell. Add it in six lines the day one
real board proves it works.
"""

from __future__ import annotations

import html
import re
import urllib.parse
from datetime import UTC, datetime
from typing import Any

BOARDS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
}


def board_from_url(url: str) -> tuple[str, str]:
    """('greenhouse', 'acme') from a board URL, or ('', '') if it is not one."""
    u = (url or "").strip().rstrip("/")
    # Greenhouse's embed script carries the slug in a query parameter rather than
    # the path — the form a careers page usually contains, rather than the one
    # you would paste by hand.
    if "greenhouse.io" in u and "for=" in u:
        embedded = urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get("for", [""])[0]
        if embedded:
            return "greenhouse", embedded
    for kind, host in (("greenhouse", "greenhouse.io/"), ("lever", "lever.co/"),
                       ("ashby", "ashbyhq.com/"),
                       ("smartrecruiters", "smartrecruiters.com/")):
        if host in u:
            slug = u.split(host, 1)[1].split("/")[0].split("?")[0]
            if slug and slug not in {"embed", "v1", "boards", "companies"}:
                return kind, slug
    return "", ""


def _lever_day(ms: Any) -> str:
    """Lever states a day as milliseconds since 1970; every other board sends
    an ISO date. One form, so the roles can be put in order of age."""
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=UTC).date().isoformat()
    except (TypeError, ValueError, OSError):
        return str(ms or "")


def _text(markup: str) -> str:
    """A posting's HTML as plain lines. Greenhouse sends it escaped once, and
    some boards escape it again inside that, so it is unescaped twice."""
    s = html.unescape(html.unescape(markup or ""))
    s = re.sub(r"(?i)<\s*(?:br|/p|/div|/li|/h[1-6]|/tr)\s*/?>", "\n", s)
    s = re.sub(r"(?i)<\s*li[^>]*>", "- ", s)
    s = re.sub(r"<[^>]+>", "", s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in s.splitlines()]
    return "\n".join(ln for ln in lines if ln)


def _description(kind: str, j: dict) -> str:
    """The job description, where the board's list answer carries one.
    SmartRecruiters' list does not: its description is a request per posting."""
    if kind == "greenhouse":
        return _text(j.get("content", ""))
    if kind == "lever":
        parts = [j.get("descriptionPlain", "")]
        parts += [f"{x.get('text', '')}\n{_text(x.get('content', ''))}"
                  for x in j.get("lists") or []]
        parts.append(j.get("additionalPlain", ""))
        return "\n".join(p.strip() for p in parts if p and p.strip())
    if kind == "ashby":
        return (j.get("descriptionPlain") or "").strip()
    return ""


def _normalise(kind: str, data: Any, slug: str = "", content: bool = False) -> list[dict]:
    out = []
    # greenhouse and ashby wrap the list in `jobs`, smartrecruiters in `content`,
    # lever returns it bare.
    items = (data.get("jobs") or data.get("content") or []) if isinstance(data, dict) else data
    for j in items or []:
        if kind == "smartrecruiters":
            # SmartRecruiters' posting carries no public URL of its own; the job
            # page is company slug + posting id, which is what the board's own
            # links use.
            loc = j.get("location") or {}
            where = ", ".join(x for x in (loc.get("city"), (loc.get("country") or "").upper()) if x)
            out.append({"title": j.get("name", ""),
                        "url": f"https://jobs.smartrecruiters.com/{slug}/{j.get('id', '')}",
                        "location": where, "posted": j.get("releasedDate", "")})
        elif kind == "greenhouse":
            out.append({"title": j.get("title", ""), "url": j.get("absolute_url", ""),
                        "location": (j.get("location") or {}).get("name", ""),
                        "posted": j.get("updated_at", "")})
        elif kind == "lever":
            out.append({"title": j.get("text", ""), "url": j.get("hostedUrl", ""),
                        "location": (j.get("categories") or {}).get("location", ""),
                        "posted": _lever_day(j.get("createdAt", ""))})
        else:
            out.append({"title": j.get("title", ""), "url": j.get("jobUrl", ""),
                        "location": j.get("location", ""), "posted": j.get("publishedAt", "")})
        if content:
            out[-1]["description"] = _description(kind, j)
    return [j for j in out if j["title"]]


SR_POSTING = "https://api.smartrecruiters.com/v1/companies/{slug}/postings/{pid}"
SR_SECTIONS = ("companyDescription", "jobDescription", "qualifications", "additionalInformation")


def fetch_description(board_type: str, board_slug: str, url: str, timeout: float = 15.0) -> str:
    """One role's description, for the one board whose list does not carry it.

    SmartRecruiters needs a request per posting, so it is asked for the role
    you opened and no other. Anything else answers '' and makes no request.
    Note for whoever adds a firm on this board: its list answers 200 with
    `totalFound: 0` for a slug that does not exist, so an empty board and a
    wrong slug look the same. Check the slug by eye.
    """
    if board_type != "smartrecruiters" or not board_slug:
        return ""
    import json
    import urllib.request

    pid = url.rstrip("/").rsplit("/", 1)[-1]
    if not pid.isalnum():
        return ""
    req = urllib.request.Request(
        SR_POSTING.format(slug=urllib.parse.quote(board_slug), pid=pid),
        headers={"User-Agent": "staffing-pipeline/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 — fixed host above
        sections = (json.loads(r.read().decode("utf-8")).get("jobAd") or {}).get("sections") or {}
    found = [sections[k] for k in SR_SECTIONS if (sections.get(k) or {}).get("text")]
    return "\n\n".join(f"{x.get('title', '')}\n{_text(x['text'])}" for x in found)


def fetch_postings(board_type: str, board_slug: str, timeout: float = 15.0,
                   content: bool = False) -> list[dict]:
    """Live roles from a configured board. Raises on a network or board error —
    the caller decides whether that is worth showing, because "the board is down"
    and "this firm has nothing open" must not look the same in the UI.

    `content=True` adds each role's `description`. Greenhouse sends it only when
    asked, and the answer is then megabytes for a large firm, so the per-firm
    "open roles" panel does not ask."""
    if board_type not in BOARDS or not board_slug:
        return []
    import json
    import urllib.request

    url = BOARDS[board_type].format(slug=board_slug)
    if content and board_type == "greenhouse":
        url += "?content=true"
        timeout = max(timeout, 45.0)
    req = urllib.request.Request(url, headers={"User-Agent": "staffing-pipeline/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 — fixed hosts above
        return _normalise(board_type, json.loads(r.read().decode("utf-8")), board_slug,
                          content)
