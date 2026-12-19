"""Open roles across every firm that has a job board, kept so they can be searched.

Owns: the `roles` table's reads and writes, the one-board refresh, and adding
the listed employers. Does not own fetching (`postings.py`) or the list of
employers (`employers.py`).

Three rules, each one a way this could start lying:

- **One board per request.** The page walks the boards one after another and
  shows where it is. A single request for forty boards is a minute with no
  word, and one dead board would fail the lot.
- **A board that did not answer is an error, never "nothing open".** The
  roles already kept for that firm are left as they were.
- **Only the boards' own published JSON is read.** Greenhouse, Lever, Ashby and
  SmartRecruiters publish these for exactly this. Nothing here reads LinkedIn,
  Indeed or any page that asks not to be read by a program.

A refresh keeps only the roles whose TITLE holds one of the words you gave:
forty boards hold some ten thousand roles, most of them sales and support.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException

from .. import ats, db
from ..constants import TIER_CONSULTING
from ..employers import EMPLOYERS
from ..postings import BOARDS, fetch_description, fetch_postings
from ..settings import level

# "newest" is the day the BOARD says the role was posted. It was the day this
# app first read it, and after the first refresh every role shared one day.
SORTS = {"newest": "substr(r.posted, 1, 10) DESC, r.id DESC", "firm": "c.name, r.title",
         "title": "r.title, c.name",
         # ordered in Python after the match; this is only the tie order
         "fit": "substr(r.posted, 1, 10) DESC, r.id DESC"}
_fit_cache: dict[tuple[int, int, int], dict | None] = {}
MAX_TERMS = 20
EMPLOYER_NOTE = "Direct employer, added from the Roles screen."


def _terms(raw: str) -> list[str]:
    terms = [t.strip().lower() for t in (raw or "").split(",") if t.strip()]
    if not terms:
        raise HTTPException(400, "give at least one word to look for in a role's title")
    if len(terms) > MAX_TERMS:
        raise HTTPException(400, f"at most {MAX_TERMS} words, separated by commas")
    return terms


def _skip(raw: str) -> list[str]:
    """Optional, unlike the words to keep: no skip words is a normal request."""
    words = [t.strip().lower() for t in (raw or "").split(",") if t.strip()]
    if len(words) > MAX_TERMS:
        raise HTTPException(400, f"at most {MAX_TERMS} words to skip, separated by commas")
    return words


def title_matches(title: str, terms: list[str]) -> bool:
    """Whole words only: "ai" must not match "maintain" or "retail"."""
    return any(re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", title.lower())
               for t in terms)


def _fit(rid: int, description: str, resume: str) -> dict | None:
    """The resume check's answer for one role, kept while neither text changes.
    855 roles take a few seconds the first time and nothing after."""
    key = (rid, hash(description), hash(resume))
    if key not in _fit_cache:
        m = ats.match(resume, description)
        _fit_cache[key] = ({"percent": m["percent"], "found": m["found"], "total": m["total"]}
                           if m["total"] else None)
    return _fit_cache[key]


def add_listed_employers(con: sqlite3.Connection) -> dict:
    """Add the listed employers. One you already have is left alone, except
    that a board it lacked is filled in."""
    counts: dict[str, int] = {}
    with con:
        for name, kind, slug in EMPLOYERS:
            what = db.add_discovered_company(
                con, {"name": name, "board_type": kind, "board_slug": slug,
                      "notes": EMPLOYER_NOTE},
                TIER_CONSULTING)
            counts[what] = counts.get(what, 0) + 1
        # Only the rows this route made (the note says so). The tier is
        # locked because the tier rule reads a name and a category, and an
        # employer has no category: a re-tier moved all 46 to "regional".
        # Verified because `employers.py` records each board was fetched
        # and its name matched; "unverified, check it first" was false.
        con.execute("UPDATE companies SET tier = ?, tier_locked = 1, verified = 1 "
                    "WHERE notes = ?", (TIER_CONSULTING, EMPLOYER_NOTE))
    return counts


def refresh_board(con: sqlite3.Connection, cid: int, terms: list[str],
                  skip: list[str]) -> dict:
    """Read one firm's board and keep the roles whose title matches. The route
    and `daily.py` both call this, so a scheduled read and a pressed one agree."""
    c = db.one(con, "SELECT id, name, board_type, board_slug FROM companies WHERE id = ?",
               (cid,))
    if not c:
        raise HTTPException(404, "no such company")
    if not c["board_type"]:
        raise HTTPException(400, f"{c['name']} has no job board set")
    # `fetch_postings` answers [] for a board type it does not know, and []
    # here means "close every role of this firm". A typo in a firm's board
    # type would have emptied it with a 200.
    if c["board_type"] not in BOARDS or not c["board_slug"]:
        raise HTTPException(400, f"{c['name']}: board type {c['board_type']!r} is not one "
                                 f"of {', '.join(BOARDS)}, or its slug is blank")
    try:
        # No lock is held here: the network wait must not block the page.
        jobs = fetch_postings(c["board_type"], c["board_slug"], content=True)
    except Exception as e:      # a dead board must not read as "no openings"
        raise HTTPException(502, f"{c['name']}: {c['board_type']} board unreachable: "
                                 f"{e}") from e
    # https only: the url becomes a link on the page, and `javascript:`
    # in an href runs in this app's own origin. A title outside the level you
    # chose in Settings is never kept: 175 of 854 kept titles said Staff when
    # the owner chose entry and mid (2026-12-18).
    drop = list(level(db.get_settings(con)["level"])["drop"])
    kept = [j for j in jobs if j["url"].startswith("https://")
            and title_matches(j["title"], terms)
            and not title_matches(j["title"], skip)
            and not title_matches(j["title"], drop)]
    today = date.today().isoformat()
    with con:
        # Closed until seen again: a role the board no longer lists stays in
        # the table, marked, so "new today" never means "new since I forgot".
        con.execute("UPDATE roles SET open = 0 WHERE company_id = ?", (cid,))
        new = 0
        for j in kept:
            cur = con.execute(
                """INSERT INTO roles (company_id, title, location, url, description,
                                      posted, first_seen, last_seen, open)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
                   ON CONFLICT(url) DO UPDATE SET title = excluded.title,
                       location = excluded.location, description = excluded.description,
                       posted = excluded.posted, last_seen = excluded.last_seen, open = 1
                   RETURNING first_seen""",
                (cid, j["title"], j["location"], j["url"], j.get("description", ""),
                 str(j["posted"]), today, today))
            new += cur.fetchone()[0] == today
    return {"company": c["name"], "on_board": len(jobs), "kept": len(kept), "new": new}


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/roles/sources")
    def sources() -> dict:
        """The firms a refresh will read, and how many listed employers are not yet here."""
        have = db.rows(con, "SELECT id, name, board_type FROM companies "
                            "WHERE board_type != '' ORDER BY name")
        known = {row["name"].lower() for row in db.rows(con, "SELECT name FROM companies")}
        return {"sources": have, "listed": len(EMPLOYERS),
                "to_add": sum(1 for name, _, _ in EMPLOYERS if name.lower() not in known)}

    @r.post("/roles/employers")
    def add_employers() -> dict:
        """Add the listed employers. One you already have is left alone, except
        that a board it lacked is filled in."""
        return add_listed_employers(con)

    @r.post("/roles/refresh/{cid}")
    def refresh(cid: int, body: dict = Body(...)) -> dict:
        return refresh_board(con, cid, _terms(str(body.get("terms") or "")),
                             _skip(str(body.get("skip") or "")))

    @r.get("/roles")
    def search(q: str = "", sort: str = "newest", limit: int = 100) -> dict:
        if sort not in SORTS:
            raise HTTPException(400, f"unknown sort {sort!r}; one of {', '.join(SORTS)}")
        if not 1 <= limit <= 500:
            raise HTTPException(400, "limit must be between 1 and 500")
        # Words are matched from a word's start, in Python, not with LIKE:
        # LIKE '%rag%' returned 607 of 935 real roles on 2026-12-12, because
        # "storage", "leverage" and "average" all hold it.
        found = db.rows(
            con, f"SELECT r.id, r.title, r.location, r.url, r.posted, r.first_seen, "  # noqa: S608
                 f"r.description, c.id AS company_id, c.name AS company, "
                 f"t.id AS task_id, t.done_at AS applied_at FROM roles r "
                 f"JOIN companies c ON c.id = r.company_id "
                 f"LEFT JOIN role_tasks rt ON rt.role_id = r.id "
                 f"LEFT JOIN tasks t ON t.id = rt.task_id WHERE r.open = 1 "
                 f"ORDER BY {SORTS[sort]}")
        for word in q.lower().split():
            rx = re.compile(rf"(?<![a-z0-9]){re.escape(word)}")
            found = [x for x in found if rx.search(
                f"{x['title']} {x['company']} {x['location']} {x['description']}".lower())]
        if sort == "fit":
            resume = db.get_resume(con)
            if not resume.strip():
                raise HTTPException(400, "ranking by fit needs your resume text: paste it "
                                         "on My materials and save")
            for x in found:
                x["fit"] = _fit(x["id"], x["description"], resume)
            # Best match first; a role the check finds no skill in goes last.
            # Ordered by found / (named + 3), not by the percent shown: a post
            # that names one skill you have is 100% and says almost nothing,
            # and on the real list it came first, above a post with 8 of 12.
            found.sort(key=lambda x: -(x["fit"]["found"] / (x["fit"]["total"] + 3)
                                       if x["fit"] else -1))
        total = len(found)
        rows = [{k: v for k, v in x.items() if k != "description"} for x in found[:limit]]
        return {"total": total, "roles": rows, "today": date.today().isoformat(),
                "kept": db.one(con, "SELECT COUNT(*) n FROM roles WHERE open = 1")["n"],
                "last_read": db.one(con, "SELECT MAX(last_seen) d FROM roles")["d"] or ""}

    @r.get("/roles/{rid}")
    def role(rid: int) -> dict:
        row = db.one(con, "SELECT r.*, c.name AS company, c.board_type, c.board_slug, "
                          "t.id AS task_id, t.done_at AS applied_at FROM roles r "
                          "JOIN companies c ON c.id = r.company_id "
                          "LEFT JOIN role_tasks rt ON rt.role_id = r.id "
                          "LEFT JOIN tasks t ON t.id = rt.task_id WHERE r.id = ?", (rid,))
        if not row:
            raise HTTPException(404, "no such role")
        if not row["description"]:
            # The one board whose list has no description: asked for now, for
            # this role, and kept. A failure leaves it blank and says nothing
            # false; the page then offers the post's own link.
            try:
                text = fetch_description(row["board_type"], row["board_slug"], row["url"])
            except Exception:       # noqa: BLE001 - any network failure is "not this time"
                text = ""
            if text:
                with con:
                    con.execute("UPDATE roles SET description = ? WHERE id = ?", (text, rid))
                row["description"] = text
        return row

    @r.post("/roles/{rid}/task")
    def role_task(rid: int) -> dict:
        """Queue applying to this role: one `apply` task on its firm, named for
        the role. A role is queued once; a second press is a 409."""
        row = db.one(con, "SELECT r.id, r.title, r.url, r.company_id, c.name AS company, "
                          "c.started_at FROM roles r JOIN companies c ON c.id = r.company_id "
                          "WHERE r.id = ?", (rid,))
        if not row:
            raise HTTPException(404, "no such role")
        if db.one(con, "SELECT 1 FROM role_tasks WHERE role_id = ?", (rid,)):
            raise HTTPException(409, "this role already has a task")
        today = date.today().isoformat()
        with con:
            # Due today, not the kind's usual tomorrow: you pressed the button
            # with the role open in front of you.
            tid = db.add_task(con, row["company_id"], "apply", due=date.today(),
                              notes=f"{row['title']}  {row['url']}")
            con.execute("INSERT INTO role_tasks (role_id, task_id) VALUES (?, ?)", (rid, tid))
            # A task is work started. Without this the firm has an open task
            # and still counts as not in play.
            con.execute("UPDATE companies SET started_at = COALESCE(started_at, ?) WHERE id = ?",
                        (today, row["company_id"]))
            db.add_interaction(con, row["company_id"], "system", "-",
                               f"Queued an application: {row['title']}", commit=False)
        return {"task_id": tid, "company": row["company"], "title": row["title"]}

    return r
