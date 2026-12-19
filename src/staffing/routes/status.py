"""`/api/status`: your work-status dates, and the checklist for your stage.

Owns: reading them for the Status screen, and ticking an item. Does not own
the dates (`studentstatus.py`), the items' words and sources
(`web/checklist.json`), or your degree, visa and dates (`settings.py`; they
are changed through `/api/settings`).

An item id that is not in the checklist is a 404: a tick on nothing would
read as progress that is not there.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime

from fastapi import APIRouter, Body, HTTPException

from .. import db, settings, studentstatus
from ..constants import WEB_DIR


def _checklist() -> dict:
    return json.loads((WEB_DIR / "checklist.json").read_text(encoding="utf-8"))


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/status")
    def status() -> dict:
        s = db.get_settings(con)
        book = _checklist()
        done = {x["item"]: x["at"] for x in db.rows(con, "SELECT item, at FROM checklist_done")}
        items = [{**i, "source": book["sources"][i["source"]], "done": done.get(i["id"], "")}
                 for i in studentstatus.items_for(s["visa"], book["items"], s["degree"])]
        dates = studentstatus.key_dates(s, date.today())
        for row in dates["rows"]:
            row["source"] = book["sources"][row["source"]]
        return {"degree": settings.DEGREES.get(s["degree"], s["degree"]),
                "visa": settings.VISAS.get(s["visa"], s["visa"]), "visa_key": s["visa"],
                "student": s["visa"] in studentstatus.STUDENT,
                "settings": {k: s[k] for k in ("program_end", "opt_end", "unemployed_days")},
                "note": book["note"], **dates, "items": items}

    @r.put("/status/items/{item}")
    def tick_item(item: str, body: dict = Body(...)) -> dict:
        if item not in {i["id"] for i in _checklist()["items"]}:
            raise HTTPException(404, "no such checklist item")
        on = body.get("done")
        if not isinstance(on, bool):
            raise HTTPException(400, "done must be true or false")
        with con:
            if on:
                con.execute("INSERT OR IGNORE INTO checklist_done (item, at) VALUES (?, ?)",
                            (item, datetime.now().date().isoformat()))
            else:
                con.execute("DELETE FROM checklist_done WHERE item = ?", (item,))
        return {"item": item, "done": on}

    return r
