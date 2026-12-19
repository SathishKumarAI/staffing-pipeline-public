"""Where a firm has sent you: the client, the role, the rate, the day.

Owns: writing and changing a submission, and the check that another firm has
not already sent you to the same client.
Does not own showing them: `routes/companies.py` returns a firm's submissions
with its record, through `db.submissions`.

Why it exists: "Submitted to Client" was one word on a firm. It named no
client, so two firms could send you to the same one and nothing here could
see it, and a client that receives a person twice often drops them.
The check is on the client's NAME, as you typed it both times, trimmed and
without regard to capitals. "Acme" and "Acme Corp" are two names: the check
warns about what it can prove and says so.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from fastapi import APIRouter, Body, HTTPException

from .. import db, payterms
from ..constants import HOURS_PER_YEAR, STATUSES

OUTCOMES = ("", "interview", "rejected", "offer", "withdrawn")
SUBMITTED = "Submitted to Client"
MAX_COMPARE = 6          # rows in the calculator; it is for two or three


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/companies/{cid}/submissions")
    def add_submission(cid: int, body: dict = Body(...)) -> dict:
        firm = db.one(con, "SELECT id, name, status FROM companies WHERE id = ?", (cid,))
        if not firm:
            raise HTTPException(404, "no such company")
        client = " ".join(str(body.get("client") or "").split())
        if not client:
            raise HTTPException(400, "which client? Ask the recruiter for the name before "
                                     "you agree to be submitted")
        day = str(body.get("day") or date.today().isoformat())
        try:
            date.fromisoformat(day)
        except ValueError as e:
            raise HTTPException(400, "the day must be a date, year-month-day") from e
        others = db.rows(con, "SELECT c.name, s.day FROM submissions s JOIN companies c "
                              "ON c.id = s.company_id WHERE LOWER(s.client) = LOWER(?) "
                              "AND s.company_id != ?", (client, cid))
        if others and not body.get("confirm"):
            # Refused, not recorded with a warning: the moment to learn this is
            # before you say yes to the second recruiter.
            raise HTTPException(409, f"{others[0]['name']} already sent you to {client} on "
                                     f"{others[0]['day']}. Tell this recruiter. Tick the box "
                                     f"to record it anyway")
        with con:
            cur = con.execute(
                "INSERT INTO submissions (company_id, contact_id, client, role, rate, day) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (cid, body.get("contact_id"), client, str(body.get("role") or "").strip(),
                 str(body.get("rate") or "").strip(), day))
            resume = " ".join(str(body.get("resume") or "").split())[:200]
            if resume:
                con.execute("INSERT INTO submission_resume (submission_id, resume) VALUES (?, ?)",
                            (cur.lastrowid, resume))
            db.add_interaction(con, cid, "system", "-",
                               f"Submitted to {client}" + (f" with {resume}" if resume else ""),
                               commit=False)
            # The stage follows, forward only, with the row the funnel reads.
            if STATUSES.index(firm["status"]) < STATUSES.index(SUBMITTED):
                con.execute("UPDATE companies SET status = ? WHERE id = ?", (SUBMITTED, cid))
                db.add_interaction(con, cid, "system", "-",
                                   f"{firm['status']} → {SUBMITTED}", commit=False)
        return db.one(con, "SELECT * FROM submissions WHERE id = ?", (cur.lastrowid,)) or {}

    @r.patch("/submissions/{sid}")
    def set_outcome(sid: int, body: dict = Body(...)) -> dict:
        outcome = body.get("outcome")
        if outcome not in OUTCOMES:
            raise HTTPException(400, f"outcome must be one of {[o for o in OUTCOMES if o]} "
                                     f"or blank")
        row = db.one(con, "SELECT * FROM submissions WHERE id = ?", (sid,))
        if not row:
            raise HTTPException(404, "no such submission")
        with con:
            con.execute("UPDATE submissions SET outcome = ? WHERE id = ?", (outcome, sid))
            if outcome and outcome != row["outcome"]:
                db.add_interaction(con, row["company_id"], "system", "-",
                                   f"{row['client']}: {outcome}", commit=False)
        return db.one(con, "SELECT * FROM submissions WHERE id = ?", (sid,)) or {}

    @r.put("/submissions/{sid}/offer")
    def set_offer(sid: int, body: dict = Body(...)) -> dict:
        """The terms of an offer. The pay is a number and its basis is named:
        "80" means nothing until it is per hour or per year."""
        if not db.one(con, "SELECT id FROM submissions WHERE id = ?", (sid,)):
            raise HTTPException(404, "no such submission")
        basis = body.get("basis")
        if basis not in ("hourly", "salary"):
            raise HTTPException(400, "basis must be hourly or salary")
        # float() accepts "inf", "nan" and "1e308". Stored, "inf" made
        # round() raise on every later read of every offer, with no route to
        # remove it; "nan" reached SQLite as NULL and failed the NOT NULL.
        # `payterms.number` refuses all three.
        try:
            pay = payterms.number(body.get("pay"))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        with con:
            con.execute("INSERT OR REPLACE INTO offers (submission_id, pay, basis, terms, "
                        "benefits) VALUES (?, ?, ?, ?, ?)",
                        (sid, pay, basis, str(body.get("terms") or "").strip(),
                         str(body.get("benefits") or "").strip()))
        return next(o for o in _offers(con) if o["submission_id"] == sid)

    @r.get("/offers")
    def offers() -> dict:
        """Every offer as the W2 salary it is roughly worth, best first, and
        the gap to the top one.

        `comparable` is `payterms.comparable`: unpaid weeks on an hourly
        contract, and the employer's payroll tax on C2C or 1099. `how` is the
        sentence for that row. `yearly` is the old plain figure, rate times
        HOURS_PER_YEAR, kept for anything that reads it.
        """
        rows = _offers(con)
        return {"offers": rows, "hours_per_year": HOURS_PER_YEAR}

    @r.post("/pay/compare")
    def compare(body: dict = Body(...)) -> dict:
        """Two or three rates on one line, before there is an offer: "$70 on
        C2C or $60 on W2?" Writes nothing."""
        asked = body.get("rates")
        if not isinstance(asked, list) or not 1 <= len(asked) <= MAX_COMPARE:
            raise HTTPException(400, f"give 1 to {MAX_COMPARE} rates to compare")
        out = []
        for x in asked:
            try:
                pay = payterms.number((x or {}).get("pay"))
                got = payterms.comparable(pay, x.get("basis"), str(x.get("terms") or ""))
            except ValueError as e:
                raise HTTPException(400, str(e)) from e
            out.append({"pay": pay, "basis": x["basis"], "terms": str(x.get("terms") or ""),
                        **got})
        best = max(o["comparable"] for o in out)
        for o in out:
            o["below_top"] = best - o["comparable"]
        return {"rates": out}

    return r


def _offers(con: sqlite3.Connection) -> list[dict]:
    rows = db.rows(con, """SELECT o.*, s.client, s.role, c.name AS company, c.id AS company_id
                           FROM offers o JOIN submissions s ON s.id = o.submission_id
                           JOIN companies c ON c.id = s.company_id""")
    for o in rows:
        o["yearly"] = round(o["pay"] * HOURS_PER_YEAR if o["basis"] == "hourly" else o["pay"])
        o.update(payterms.comparable(o["pay"], o["basis"], o["terms"]))
    # Ranked by what each is worth, not by rate times 2,080: that put $80 an
    # hour on C2C above a $160,000 salary.
    rows.sort(key=lambda o: -o["comparable"])
    for o in rows:
        o["below_top"] = rows[0]["comparable"] - o["comparable"]
    return rows
