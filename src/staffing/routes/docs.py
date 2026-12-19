"""`/api/library`: the Docs screen's list, one doc as HTML, and the handbook.

Owns: the four routes. Does not own which docs exist or the handbook file
(`handbook.py`), or the HTML (`mdhtml.py`).

A doc is opened by the path the list gave, and `handbook.read` refuses any
other: the path is never joined from what the browser sent, so `../` reaches
nothing. Like every route here it answers only on loopback (`api.py`).
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from fastapi import APIRouter, HTTPException

from .. import handbook, mdhtml


def router(con: sqlite3.Connection) -> APIRouter:      # noqa: ARG001 - same shape as the rest
    r = APIRouter(prefix="/api")

    def _built() -> str:
        p = handbook.HANDBOOK_PATH
        return f"{datetime.fromtimestamp(p.stat().st_mtime):%Y-%m-%d %H:%M}" if p.is_file() else ""

    @r.get("/library")
    def list_docs() -> dict:
        return {"docs": handbook.docs(), "handbook": {"built": _built(),
                                                     "path": str(handbook.HANDBOOK_PATH)}}

    @r.get("/library/read")
    def read_doc(path: str) -> dict:
        text = handbook.read(path)
        if text is None:
            raise HTTPException(404, "not a doc this screen lists")
        return {"path": path, "title": mdhtml.title(text, path), "html": mdhtml.render(text, path)}

    @r.post("/library/handbook")
    def build_handbook() -> dict:
        return handbook.build()

    @r.get("/library/handbook")
    def read_handbook() -> dict:
        p = handbook.HANDBOOK_PATH
        if not p.is_file():
            raise HTTPException(404, "no handbook yet: press Build the handbook")
        text = p.read_text(encoding="utf-8")
        return {"path": str(p), "title": "Handbook", "built": _built(),
                "html": mdhtml.render(text)}

    return r
