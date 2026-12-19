"""`/api/settings`: read and change your settings.

Owns: the two routes. Does not own the keys, defaults or checks (`settings.py`)
or storage (`db.get_settings`, `db.save_settings`). A value that fails its
check is a 400 naming the key, and nothing of that request is stored.
"""

from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Body, HTTPException

from .. import db, settings


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/settings")
    def read_settings() -> dict:
        return {"values": db.get_settings(con), "defaults": settings.DEFAULTS,
                "choices": settings.choices()}

    @r.put("/settings")
    def save_settings(body: dict = Body(...)) -> dict:
        try:
            changes = settings.check(body)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        db.save_settings(con, changes)
        return {"values": db.get_settings(con)}

    return r
