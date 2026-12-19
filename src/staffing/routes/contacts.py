"""Recruiters: the list, and where the bookmarklet lands.

`/api/capture` is the one route a linkedin.com page is allowed to reach — the
guard enforcing that lives in `api.py`, because it is a property of the app, not
of this module.
"""

from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.responses import StreamingResponse

from .. import db
from ..constants import CONTACT_KINDS, DROP_REASONS
from ..contacts import capture, match_company, profile_url


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    # What the list can be narrowed and ordered by. Allow-lists, not the raw
    # parameter: both are interpolated into SQL, because SQLite binds values
    # and not column names or predicates.
    FILTERS = {
        "": "1 = 1",
        "email": "p.email != ''",
        "phone": "p.phone != ''",
        "reachable": "(p.email != '' OR p.phone != '')",
        "unreachable": "(p.email = '' AND p.phone = '')",
        "matched": "p.company_id IS NOT NULL",
        "unmatched": "p.company_id IS NULL",
        "linkedin": "p.profile_url != ''",
        "booking": "p.scheduling_link != ''",
        # They wrote to you at least once. The app's own history is not a reply.
        # Everyone who is not a recruiter: a hiring manager, a referral, a peer.
        "network": "EXISTS (SELECT 1 FROM contact_kinds k WHERE k.contact_id = p.id "
                   "AND k.kind != 'recruiter')",
        "replied": "EXISTS (SELECT 1 FROM interactions i WHERE i.contact_id = p.id "
                   "AND i.direction = 'in' AND i.channel != 'system')",
        # The drop list itself. Every other filter above is combined with
        # "not dropped" below, so this is the only way to see them — which is
        # the point: dropping is a filter on what you are shown, so there has
        # to be somewhere that shows them.
        "dropped": "p.dropped_at != ''",
    }
    SORTS = {
        "recent": "p.created_at DESC, p.id DESC",
        "name": "p.name COLLATE NOCASE",
        "company": "c.name IS NULL, c.name COLLATE NOCASE, p.company_raw COLLATE NOCASE",
        # Most reachable first: an address and a number beats either alone.
        "reachable": "(p.email != '') + (p.phone != '') DESC, p.name COLLATE NOCASE",
        # Longest without contact: people you have been in touch with, oldest
        # first. Those never contacted come after, or 497 of them would bury
        # the six relationships this sort exists to protect.
        "stale": "last_contact IS NULL, last_contact, p.name COLLATE NOCASE",
    }

    @r.get("/contacts")
    def list_contacts(q: str = "", sort: str = "recent", filter: str = "",  # noqa: A002
                      limit: int = 1000) -> list[dict]:
        """The list, narrowed and ordered.

        Filtering on the server rather than in the browser: there are 505 rows
        here after one bulk file and no reason to send them all so the page can
        throw most away.
        """
        # An unknown name is an error, never "no filter". Falling back to
        # `1 = 1` returned all 505 rows and looked exactly like a filter that
        # matched everything — a renamed key or a typo would show wrong data
        # with nothing saying so. `filter=has_phone` did precisely that.
        if filter not in FILTERS:
            raise HTTPException(400, f"filter must be one of "
                                     f"{sorted(k for k in FILTERS if k)}")
        if sort not in SORTS:
            raise HTTPException(400, f"sort must be one of {sorted(SORTS)}")
        where = [FILTERS[filter]]
        # Dropped recruiters are hidden from every list except the one that is
        # explicitly asking for them. This is the ONLY place the hiding
        # happens: a drop is a filter, never an edit, so nothing about the row
        # changed and any query that wants them can still have them.
        if filter != "dropped":
            where.append("p.dropped_at = ''")
        args: list = []
        if q:
            where.append("(p.name LIKE ? OR p.title LIKE ? OR p.email LIKE ? "
                         "OR c.name LIKE ? OR p.company_raw LIKE ?)")
            args += [f"%{q}%"] * 5
        return db.rows(con, f"""SELECT p.*, c.name AS company_name, c.tier,
                                  (SELECT COUNT(*) FROM contact_points cp
                                   WHERE cp.contact_id = p.id) AS extra_points,
                                  -- `at` is the day it happened. System rows are
                                  -- the app's own notes, not contact.
                                  (SELECT MAX(i.at) FROM interactions i
                                   WHERE i.contact_id = p.id AND i.channel != 'system')
                                                                   AS last_contact,
                                  (SELECT i.direction FROM interactions i
                                   WHERE i.contact_id = p.id AND i.channel != 'system'
                                   ORDER BY i.at DESC, i.id DESC LIMIT 1) AS last_direction,
                                  (SELECT COUNT(*) FROM interactions i
                                   WHERE i.contact_id = p.id AND i.channel != 'system')
                                                                   AS touches,
                                  EXISTS (SELECT 1 FROM keep_warm_off k
                                          WHERE k.contact_id = p.id) AS keep_warm_off,
                                  COALESCE((SELECT k.kind FROM contact_kinds k
                                            WHERE k.contact_id = p.id), 'recruiter') AS kind
                                FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
                                WHERE {' AND '.join(where)}
                                ORDER BY {SORTS[sort]}
                                LIMIT ?""", (*args, max(1, min(limit, 2000))))

    @r.post("/contacts/{pid}/kind")
    def set_kind(pid: int, body: dict = Body(...)) -> dict:
        """What this person is to you. Recruiter is the absence of a row, so
        setting it back deletes one and leaves no trace of the change."""
        kind = body.get("kind")
        if kind not in CONTACT_KINDS:
            raise HTTPException(400, f"kind must be one of {sorted(CONTACT_KINDS)}")
        if not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        with con:
            con.execute("DELETE FROM contact_kinds WHERE contact_id = ?", (pid,))
            if kind != "recruiter":
                con.execute("INSERT INTO contact_kinds (contact_id, kind) VALUES (?, ?)",
                            (pid, kind))
        return {"contact_id": pid, "kind": kind, "label": CONTACT_KINDS[kind]}

    @r.post("/contacts/{pid}/keep-warm")
    def keep_warm(pid: int, body: dict = Body(...)) -> dict:
        """Switch the keep-in-touch task off or on for one recruiter. Off also
        closes the one that is open; on deletes one row and changes nothing else."""
        if not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        on = body.get("on")
        if not isinstance(on, bool):
            raise HTTPException(400, "on must be true or false")
        with con:
            if on:
                con.execute("DELETE FROM keep_warm_off WHERE contact_id = ?", (pid,))
            else:
                con.execute("INSERT OR IGNORE INTO keep_warm_off (contact_id) VALUES (?)", (pid,))
                con.execute("UPDATE tasks SET done_at = ? WHERE contact_id = ? AND "
                            "kind = 'keep_warm' AND done_at IS NULL",
                            (date.today().isoformat(), pid))
        return {"contact_id": pid, "keep_warm": on}

    @r.get("/contacts/export.csv")
    def export_contacts(q: str = "", sort: str = "recent", filter: str = ""):  # noqa: A002
        """The recruiter list as it is filtered on screen, as a CSV.

        **This is what makes a drop a backup rather than a hiding place.**
        `?filter=dropped` exports exactly the people you set aside, with the
        date, the reason and your note beside every address and number — a file
        you can keep, mail to yourself, or read in six months without this app.
        Everything else stays in the database untouched, so the export is a
        copy and never a move.

        It takes the SAME q/sort/filter the list takes and answers through the
        same allow-list, so an unknown name is a 400 here too: an export is the
        one place a silently-wrong filter does lasting damage, because the file
        outlives the screen that produced it and nothing in it says which rows
        were meant to be there.

        Registered BEFORE `/contacts/{pid}`, which would otherwise match
        "export.csv" and fail to parse it as an integer — the same trap
        `/crm/export.csv` already documents.
        """
        rows = list_contacts(q=q, sort=sort, filter=filter, limit=2000)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Name", "Title", "Company", "Company (as written)", "Email",
                    "Phone", "LinkedIn", "Booking link", "Location", "Source",
                    "Captured", "Notes", "Dropped", "Drop reason", "Drop note"])
        for c in rows:
            w.writerow([
                c["name"], c["title"], c["company_name"] or "", c["company_raw"],
                c["email"], c["phone"], c["profile_url"], c["scheduling_link"],
                c["location"], c["source"], c["created_at"], c["notes"],
                c["dropped_at"], DROP_REASONS.get(c["drop_reason"], c["drop_reason"]),
                c["drop_note"],
            ])
        buf.seek(0)
        name = "recruiters-dropped.csv" if filter == "dropped" else "recruiters.csv"
        return StreamingResponse(
            iter([buf.getvalue()]), media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @r.post("/contacts")
    def create_contact(body: dict = Body(...)) -> dict:
        """A recruiter you met by phone, email or in a room.

        Unlike `capture()`, this queues **no** outreach task. You are filing
        someone you have already spoken to; a task telling you to introduce
        yourself is noise.
        """
        name = (body.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "a contact needs a name")
        # The same reduction the bookmarklet's identity depends on: a search or
        # side-panel URL names no one, so it must become '' rather than become
        # this person's key and collide with the next recruiter filed from it.
        url = profile_url(body.get("profile_url", ""))
        if body.get("profile_url") and not url:
            raise HTTPException(
                400, "that URL does not identify one person — a LinkedIn /in/ link does")
        if url and db.one(con, "SELECT id FROM contacts WHERE profile_url = ?", (url,)):
            raise HTTPException(409, "a contact with that profile URL already exists")

        company_id = body.get("company_id")
        company_raw = (body.get("company") or "").strip()
        if company_id is None:
            matched = match_company(con, company_raw, body.get("email") or "")
            company_id = matched["id"] if matched else None
        if company_id is not None and \
                not db.one(con, "SELECT id FROM companies WHERE id = ?", (company_id,)):
            raise HTTPException(404, "no such company")

        cur = con.execute(
            """INSERT INTO contacts (company_id, name, title, profile_url, location,
                                     email, phone, scheduling_link,
                                     company_raw, source, notes, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (company_id, name, body.get("title", ""), url, body.get("location", ""),
             (body.get("email") or "").strip().lower(), (body.get("phone") or "").strip(),
             (body.get("scheduling_link") or "").strip(),
             company_raw, body.get("source") or "manual",
             body.get("notes", ""), date.today().isoformat()))
        con.commit()
        # The same shape PATCH returns, company join included. Two routes on one
        # resource handing back different shapes means every caller has to know
        # which one it used — and one of them already read `company_name` off
        # this response and got undefined.
        return db.one(con, """SELECT p.*, c.name AS company_name, c.tier
                              FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
                              WHERE p.id = ?""", (cur.lastrowid,)) or {}

    @r.patch("/contacts/{pid}")
    def update_contact(pid: int, body: dict = Body(...)) -> dict:
        """Correct a filed recruiter — most often the firm the bookmarklet could
        not match.

        `company` takes a **name** and goes through `match_company()`, the same
        path capture and the add form use: three vocabularies for "which firm"
        would drift apart, and the id is not something you can type. What you
        typed is kept in `company_raw` whether it matched or not, so an
        unmatched row says which firm it is instead of going blank.
        """
        allowed = {"name", "title", "company_id", "location", "notes", "profile_url",
                   "email", "phone", "scheduling_link"}
        fields = {k: v for k, v in body.items() if k in allowed}
        if "company" in body and "company_id" not in body:
            company_raw = (body.get("company") or "").strip()
            matched = match_company(con, company_raw) if company_raw else None
            fields["company_id"] = matched["id"] if matched else None
            fields["company_raw"] = company_raw
        if not fields:
            raise HTTPException(400, f"nothing to update; allowed: {sorted(allowed | {'company'})}")
        if not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        if "profile_url" in fields:
            url = profile_url(fields["profile_url"])
            if fields["profile_url"] and not url:
                raise HTTPException(
                    400, "that URL does not identify one person — a LinkedIn /in/ link does")
            # Without this the partial unique index raises IntegrityError, which
            # reaches the page as a 500 and no sentence. Two people may still
            # have no URL at all: '' is exempt from the index.
            if url and db.one(con, "SELECT id FROM contacts WHERE profile_url = ? AND id != ?",
                              (url, pid)):
                raise HTTPException(409, "another contact already has that profile URL")
            fields["profile_url"] = url
        if "name" in fields and not (fields["name"] or "").strip():
            raise HTTPException(400, "a contact needs a name")
        if fields.get("company_id") is not None and \
                not db.one(con, "SELECT id FROM companies WHERE id = ?", (fields["company_id"],)):
            raise HTTPException(404, "no such company")
        before = db.one(con, "SELECT * FROM contacts WHERE id = ?", (pid,)) or {}
        with con:
            con.execute(
                f"UPDATE contacts SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                (*fields.values(), pid))
            # People change firms, and when they do the work address dies while
            # the person does not. Record the move, and keep the address they
            # are leaving behind instead of overwriting it into nothing.
            old_firm = (before.get("company_name") or before.get("company_raw") or "").strip()
            new_firm = (fields.get("company_raw") or "").strip()
            if "company_raw" in fields and new_firm and old_firm and old_firm != new_firm:
                db.add_interaction(con, before["company_id"], "system", "-",
                                   f"{before['name']}: {old_firm} → {new_firm}",
                                   commit=False)
                old_mail = (before.get("email") or "").strip().lower()
                if old_mail and fields.get("email", old_mail) != old_mail:
                    con.execute(
                        """INSERT OR IGNORE INTO contact_points
                           (contact_id, kind, value, label, status, notes, added_at)
                           VALUES (?, 'email', ?, ?, 'old', 'address at the previous firm', ?)""",
                        (pid, old_mail, old_firm, date.today().isoformat()))
        return db.one(con, """SELECT p.*, c.name AS company_name, c.tier
                              FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
                              WHERE p.id = ?""", (pid,)) or {}

    # --- the other ways to reach one person --------------------------------

    KINDS = {"email", "phone", "linkedin", "booking", "other"}
    STATUSES = {"current", "old", "bounced"}

    def _norm(kind: str, value: str) -> str:
        """Normalise before storing, so the unique index catches a real
        duplicate rather than a differently-typed one."""
        value = (value or "").strip()
        if kind == "email":
            return value.lower()
        if kind == "linkedin":
            return profile_url(value)
        return value

    @r.get("/contacts/{pid}/points")
    def list_points(pid: int) -> list[dict]:
        return db.rows(con, """SELECT * FROM contact_points WHERE contact_id = ?
                               ORDER BY CASE status WHEN 'current' THEN 0
                                                    WHEN 'old' THEN 1 ELSE 2 END,
                                        kind, id""", (pid,))

    @r.post("/contacts/{pid}/points")
    def add_point(pid: int, body: dict = Body(...)) -> dict:
        """Another address, number or link for somebody you already have.

        The one on the contact row stays the primary. This is where the second
        work address, the mobile, and the one that bounced last March live.
        """
        if not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        kind = (body.get("kind") or "").strip().lower()
        if kind not in KINDS:
            raise HTTPException(400, f"kind must be one of {sorted(KINDS)}")
        value = _norm(kind, body.get("value", ""))
        if not value:
            raise HTTPException(400, "that is empty, or not a value of that kind — a "
                                     "LinkedIn entry must be a /in/ link")
        status = (body.get("status") or "current").strip().lower()
        if status not in STATUSES:
            raise HTTPException(400, f"status must be one of {sorted(STATUSES)}")
        if db.one(con, "SELECT id FROM contact_points WHERE contact_id = ? AND kind = ? "
                       "AND value = ?", (pid, kind, value)):
            raise HTTPException(409, "they already have that one")
        cur = con.execute(
            """INSERT INTO contact_points (contact_id, kind, value, label, status,
                                           notes, added_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (pid, kind, value, (body.get("label") or "").strip(), status,
             (body.get("notes") or "").strip(), date.today().isoformat()))
        con.commit()
        return db.one(con, "SELECT * FROM contact_points WHERE id = ?", (cur.lastrowid,)) or {}

    @r.patch("/contacts/{pid}/points/{point_id}")
    def update_point(pid: int, point_id: int, body: dict = Body(...)) -> dict:
        """Change a label or a status. Marking one `bounced` is the common case,
        and it must not delete it — you will find it again otherwise and try it
        again."""
        row = db.one(con, "SELECT * FROM contact_points WHERE id = ? AND contact_id = ?",
                     (point_id, pid))
        if not row:
            raise HTTPException(404, "no such contact point")
        fields = {k: v for k, v in body.items() if k in {"label", "status", "notes"}}
        if "status" in fields and fields["status"] not in STATUSES:
            raise HTTPException(400, f"status must be one of {sorted(STATUSES)}")
        if not fields:
            raise HTTPException(400, "nothing to update; allowed: label, status, notes")
        con.execute(f"UPDATE contact_points SET {', '.join(f'{k} = ?' for k in fields)} "
                    f"WHERE id = ?", (*fields.values(), point_id))
        con.commit()
        return db.one(con, "SELECT * FROM contact_points WHERE id = ?", (point_id,)) or {}

    @r.post("/contacts/{pid}/points/{point_id}/primary")
    def make_primary(pid: int, point_id: int) -> dict:
        """Swap this one onto the contact row, and keep the one it replaces.

        They changed firms, so the new address is the one to use and the old
        one is worth keeping marked `old` rather than thrown away. One
        transaction: a swap that half-happened would lose an address.
        """
        row = db.one(con, "SELECT * FROM contact_points WHERE id = ? AND contact_id = ?",
                     (point_id, pid))
        if not row:
            raise HTTPException(404, "no such contact point")
        column = {"email": "email", "phone": "phone",
                  "linkedin": "profile_url", "booking": "scheduling_link"}.get(row["kind"])
        if not column:
            raise HTTPException(400, f"a {row['kind']} entry has no place on the contact row")
        person = db.one(con, "SELECT * FROM contacts WHERE id = ?", (pid,))
        if not person:
            raise HTTPException(404, "no such contact")
        displaced = person[column]
        with con:
            con.execute(f"UPDATE contacts SET {column} = ? WHERE id = ?", (row["value"], pid))
            con.execute("DELETE FROM contact_points WHERE id = ?", (point_id,))
            if displaced and displaced != row["value"]:
                con.execute(
                    """INSERT OR IGNORE INTO contact_points
                       (contact_id, kind, value, label, status, notes, added_at)
                       VALUES (?, ?, ?, '', 'old', 'was primary until replaced', ?)""",
                    (pid, row["kind"], displaced, date.today().isoformat()))
        return {"primary": row["value"], "kind": row["kind"],
                "kept_as_old": displaced or ""}

    @r.delete("/contacts/{pid}/points/{point_id}")
    def delete_point(pid: int, point_id: int) -> dict:
        if not db.one(con, "SELECT id FROM contact_points WHERE id = ? AND contact_id = ?",
                      (point_id, pid)):
            raise HTTPException(404, "no such contact point")
        con.execute("DELETE FROM contact_points WHERE id = ?", (point_id,))
        con.commit()
        return {"deleted": point_id}

    # --- dropping, which is not deleting -----------------------------------

    @r.post("/contacts/{pid}/drop")
    def drop_contact(pid: int, body: dict = Body(...)) -> dict:
        """Stop being shown this recruiter, without losing anything about them.

        A drop is a FILTER, never an edit. Not one other column on the row is
        touched: the address, the number, the booking link, every
        `contact_point`, the history and every task still point at exactly what
        they pointed at, which is the only reason `restore` can hand it all
        back. Same rule `exclusions` lives by on the company side, and the same
        reason a bounced address is marked rather than removed — delete it and
        you meet it again in six weeks with nothing saying you already decided.

        It does NOT touch work already started. Tasks against this person stay
        open and keep drafting, because a drop decides who you pick up next,
        not what you have already picked up.

        The reason is allow-listed. An unknown one is a 400, never a default:
        a reason silently falling back to "other" would file a decision you did
        not make, and the whole value of the list is being able to count it.
        """
        reason = (body.get("reason") or "").strip()
        if reason not in DROP_REASONS:
            raise HTTPException(400, f"reason must be one of {sorted(DROP_REASONS)}")
        person = db.one(con, "SELECT * FROM contacts WHERE id = ?", (pid,))
        if not person:
            raise HTTPException(404, "no such contact")
        if person["dropped_at"]:
            raise HTTPException(409, f"already dropped on {person['dropped_at']}")
        note = (body.get("note") or "").strip()
        today = date.today().isoformat()
        with con:
            con.execute("""UPDATE contacts SET dropped_at = ?, drop_reason = ?, drop_note = ?
                           WHERE id = ?""", (today, reason, note, pid))
            # Written to the firm's history as a system row, which is how this
            # app records its own actions: `at` is today because the decision
            # IS today, and channel 'system' keeps it out of every "have they
            # gone quiet" number. Without this the drop list says WHY but the
            # firm's own timeline never mentions that its named human left it.
            db.add_interaction(
                con, person["company_id"], "system", "-",
                f"{person['name']} dropped — {DROP_REASONS[reason]}"
                + (f": {note}" if note else ""),
                commit=False)
        return db.one(con, """SELECT p.*, c.name AS company_name, c.tier
                              FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
                              WHERE p.id = ?""", (pid,)) or {}

    @r.post("/contacts/{pid}/restore")
    def restore_contact(pid: int) -> dict:
        """Undrop. Hands back the tier, the firm, the addresses and the history
        exactly as they were, because none of them ever changed."""
        person = db.one(con, "SELECT * FROM contacts WHERE id = ?", (pid,))
        if not person:
            raise HTTPException(404, "no such contact")
        if not person["dropped_at"]:
            raise HTTPException(409, "that contact is not dropped")
        with con:
            con.execute("""UPDATE contacts SET dropped_at = '', drop_reason = '',
                                               drop_note = '' WHERE id = ?""", (pid,))
            db.add_interaction(
                con, person["company_id"], "system", "-",
                f"{person['name']} restored — dropped {person['dropped_at']}",
                commit=False)
        return db.one(con, """SELECT p.*, c.name AS company_name, c.tier
                              FROM contacts p LEFT JOIN companies c ON c.id = p.company_id
                              WHERE p.id = ?""", (pid,)) or {}

    @r.get("/drop-reasons")
    def drop_reasons() -> dict:
        """The vocabulary, so the UI cannot invent a reason the API refuses."""
        return DROP_REASONS

    @r.delete("/contacts/{pid}")
    def delete_contact(pid: int) -> dict:
        """Delete the person, keep the work.

        `tasks.contact_id` is ON DELETE SET NULL, so the outreach task survives
        with no name on it rather than vanishing — the work was still done.
        """
        if not db.one(con, "SELECT id FROM contacts WHERE id = ?", (pid,)):
            raise HTTPException(404, "no such contact")
        kept = db.one(con, "SELECT COUNT(*) n FROM tasks WHERE contact_id = ?", (pid,))["n"]
        con.execute("DELETE FROM contacts WHERE id = ?", (pid,))
        con.commit()
        return {"deleted": pid, "tasks_kept": kept}

    @r.post("/capture")
    async def capture_profile(request: Request) -> dict:
        """Where the bookmarklet lands: one recruiter, filed and queued.

        Reads the raw body rather than a JSON body model on purpose: the
        bookmarklet sends `text/plain` so the browser treats it as a simple
        request and skips the CORS preflight that otherwise blocks an https
        page from reaching a loopback server.
        """
        raw = await request.body()
        try:
            # "replace", not strict: a headline with a mangled byte should cost
            # one character, not the whole capture
            body = json.loads(raw.decode("utf-8", "replace") or "{}")
        except ValueError as e:
            raise HTTPException(400, f"body was not JSON: {e}") from e
        try:
            out = capture(con, body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {
            "ok": True,
            "created": out["created"],
            "matched_company": out["company"]["name"] if out["company"] else None,
            "message": (f"Saved — outreach queued for {out['company']['name']}"
                        if out["company"] else
                        "Saved. No company on your list matched, so no task was queued."),
        }

    return r
