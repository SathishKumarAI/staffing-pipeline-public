"""Knowing something about a firm before you write to it.

Owns HTTP only: the fetching, the guards and the parsing are in
`staffing/research.py`, and the storage is in `db.queries`. Every route here is
**one company, one click** — there is no batch, because 200 outbound requests to
other people's servers is a decision, not a detail.

Two failure modes are deliberately kept apart, and that is most of what this file
does: *"we could not reach it"* answers 502 with the reason, while *"we read it
and there is nothing"* answers 200 with an empty list. Rendering those the same
way is the failure this repo is built to avoid.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException

from .. import db, research


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    def _company(cid: int) -> dict:
        c = db.one(con, "SELECT * FROM companies WHERE id = ?", (cid,))
        if not c:
            raise HTTPException(404, "no such company")
        return c

    @r.get("/companies/{cid}/news")
    def company_news(cid: int, refresh: bool = False) -> dict:
        """Headlines naming this firm, cached for a day.

        `cached: true` and an empty list is a real answer — it means the last
        lookup found nothing, not that the lookup failed.
        """
        c = _company(cid)
        query = research.query_of(c["name"])
        stored = None if refresh else db.fresh_research(con, cid, query)
        cached = stored is not None
        if not cached:
            try:
                items = research.news(c["name"])
            except research.Unreachable as e:
                raise HTTPException(502, f"could not reach the news feed: {e}") from e
            db.save_research(con, cid, items, query=query)
            stored = db.fresh_research(con, cid, query) or []
        return {"items": stored, "query": query, "cached": cached,
                "as_of": db.research_checked_at(con, cid, query)}

    @r.post("/companies/{cid}/careers")
    def find_board(cid: int) -> dict:
        """Read the firm's own careers page and take a board link that is
        literally in it.

        Never a slug inferred from a domain: a wrong guess shows another firm's
        jobs and reads exactly like "nothing open". The date of the attempt is
        stored either way, so "we looked and they name none" stops being
        indistinguishable from "nobody has looked".
        """
        c = _company(cid)
        try:
            kind, slug, where = research.careers_board(c["website"])
        except research.Unreachable as e:
            # Not written down: an unreachable site has not been checked, and
            # recording it as checked would retire the firm on a bad afternoon.
            raise HTTPException(502, f"could not read their site: {e}") from e
        today = date.today().isoformat()
        with con:
            if kind:
                con.execute("""UPDATE companies SET board_type = ?, board_slug = ?,
                               board_checked = ? WHERE id = ?""", (kind, slug, today, cid))
            else:
                con.execute("UPDATE companies SET board_checked = ? WHERE id = ?", (today, cid))
        return {"found": bool(kind), "board_type": kind, "board_slug": slug,
                "found_on": where, "checked": today}

    @r.get("/contacts/{ctid}/signal")
    def person_signal(ctid: int, refresh: bool = False) -> dict:
        """Searches you click, plus headlines from one quoted `"Name" "Firm"` query.

        The tool never asserts an article is about your recruiter — a quoted name
        still returns a different human with the same name — so every row carries
        the query it came from, and the UI makes you open the link before you can
        pin it.
        """
        p = db.one(con, """SELECT p.*, c.name AS company FROM contacts p
                           LEFT JOIN companies c ON c.id = p.company_id
                           WHERE p.id = ?""", (ctid,))
        if not p:
            raise HTTPException(404, "no such contact")
        links = research.person_links(p["name"], p["company"] or "", p["profile_url"])
        if not p["company_id"]:
            # A name with no firm attached is a name search, and the false
            # positives are the whole story. Links only.
            return {"links": links, "items": [], "query": "",
                    "note": "Match this person to a firm to search news for them."}
        query = research.query_of(p["name"], p["company"])
        stored = None if refresh else db.fresh_research(con, p["company_id"], query)
        cached = stored is not None
        if not cached:
            try:
                items = research.news(p["name"], p["company"])
            except research.Unreachable as e:
                raise HTTPException(502, f"could not reach the news feed: {e}") from e
            db.save_research(con, p["company_id"], items, contact_id=ctid, query=query)
            stored = db.fresh_research(con, p["company_id"], query) or []
        return {"links": links, "items": stored, "query": query, "cached": cached}

    @r.post("/research/{rid}/pin")
    def pin(rid: int, body: dict = Body(default={})) -> dict:
        """Pin an item so the draft panel offers it as an opening line.

        Pinning is the only judgement stored about an article, and it is yours:
        nothing is auto-inserted into a message, the same way a blank profile
        field renders as a visible [placeholder] rather than a guess.
        """
        item = db.set_pin(con, rid, bool(body.get("pinned", True)))
        if not item:
            raise HTTPException(404, "no such research item")
        return item

    return r
