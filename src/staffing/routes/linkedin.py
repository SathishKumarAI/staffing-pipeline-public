"""`/api/linkedin/archive`: import LinkedIn's own data download.

Owns: the one route, which reads the zip (`linkedinarchive.read`), says what it
would add, and with `apply=true` adds it. Does not own reading the files or
the recruiter rule (`crm.is_recruiter_title`).

The body is the zip itself (`Content-Type: application/zip`), not a form: a
form upload needs a library this app does not otherwise use.

What is added, and what is not:

- Connections: to Recruiters, only a title that says recruiter, talent,
  sourcing or staffing. Everyone else is counted; someone already filed (by
  profile link) is skipped.
- Company Follows: the follow mark on your firms (`firm_lists`), replacing
  the last import.
- Job Applications: to Applications, stage applied, with the day. A job at a
  firm not on your list is counted and left out; one already there is skipped.
- Saved Jobs: to Applications, stage saved, the same way.

An import queues no task and writes no history row: it is a record of what you
already did, and 1,288 recruiters must not become 1,288 outreach tasks. Every
row it adds says where it came from (`source` or the job's note).
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, HTTPException, Request

from .. import contacts, crm, db, firmlists, linkedinarchive

SOURCE = "linkedin download"


def _https(url: str) -> str:
    return url if url.startswith("https://") else ""


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/linkedin/archive")
    async def import_linkedin(request: Request, apply: bool = False) -> dict:
        body = await request.body()
        try:
            got = linkedinarchive.read(body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

        people = got.get("connections", [])
        recruiters = [p for p in people if p.get("name") and crm.is_recruiter_title(p.get("title"))]
        have = {x["profile_url"] for x in db.rows(
            con, "SELECT profile_url FROM contacts WHERE profile_url != ''")}
        new_people = []
        for p in recruiters:
            url = contacts.profile_url(p.get("profile_url", ""))
            if url and url in have:
                continue
            have.add(url)
            new_people.append({**p, "profile_url": url})

        def jobs(key: str) -> tuple[list[dict], int]:
            out, no_firm = [], 0
            known = {(x["company_id"], x["title"].lower(), x["url"]) for x in db.rows(
                con, "SELECT company_id, title, url FROM jobs")}
            for j in got.get(key, []):
                if not j.get("title"):
                    continue
                firm = contacts.match_company(con, j.get("company", ""))
                if not firm:
                    no_firm += 1
                    continue
                k = (firm["id"], j["title"].lower(), _https(j.get("url", "")))
                if k in known:
                    continue
                known.add(k)
                out.append({**j, "company_id": firm["id"], "url": k[2]})
            return out, no_firm

        applied, applied_no_firm = jobs("applied")
        saved, saved_no_firm = jobs("saved")
        follows = got.get("follows", [])
        summary = {
            "files": sorted(got), "connections": len(people), "recruiters": len(recruiters),
            "recruiters_new": len(new_people), "follows": len(follows),
            "applied_new": len(applied), "applied_no_firm": applied_no_firm,
            "saved_new": len(saved), "saved_no_firm": saved_no_firm,
            "invitations": len(got.get("invitations", [])), "applied": apply,
        }
        if not apply:
            return summary

        today = date.today().isoformat()
        with con:
            for p in new_people:
                firm = contacts.match_company(con, p.get("company", ""), p.get("email", ""))
                con.execute(
                    "INSERT INTO contacts (company_id, name, title, profile_url, email, "
                    "company_raw, source, notes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (firm["id"] if firm else None, p["name"], p.get("title", ""),
                     p["profile_url"], p.get("email", "").strip().lower(),
                     p.get("company", ""), SOURCE,
                     f"LinkedIn connection since {p['connected_on']}" if p.get("connected_on")
                     else "LinkedIn connection", p.get("connected_on") or today))
            if follows:
                con.execute("DELETE FROM firm_lists WHERE source = 'follows'")
                con.executemany(
                    "INSERT INTO firm_lists (source, name, name_key, major, at) "
                    "VALUES ('follows', ?, ?, '', ?)",
                    [(f["name"], firmlists.name_key(f["name"]), f.get("followed_on", ""))
                     for f in follows if f.get("name")])
            for stage, rows in (("applied", applied), ("saved", saved)):
                for j in rows:
                    con.execute(
                        "INSERT INTO jobs (company_id, title, url, stage, notes, saved_at, "
                        "applied_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (j["company_id"], j["title"], j["url"], stage, f"From your {SOURCE}",
                         j.get("date") or today, j.get("date", "") if stage == "applied" else ""))
        return summary

    return r
