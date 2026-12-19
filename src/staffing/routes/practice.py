"""`/api/practice`: today's skill and interview question, your answers, and the count.

Owns: reading the practice page (today's pair, every question, your past
answers, how many per skill and this week), and saving an answer. Does not own
which pair is today's (`dayplan.practice`, the same pair Your day shows) or
where the skills and questions come from (`routes/plan.py`: the skills your
best new roles ask for and your resume lacks; the Playbook's questions).

An answer is yours and is kept as written. An empty one, or one over
`ANSWER_MAX`, is a 400.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, HTTPException

from .. import dayplan, db
from .plan import best_roles, practice_questions

ANSWER_MAX = 5_000
HISTORY = 60


def router(con: sqlite3.Connection) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.get("/practice")
    def practice_page() -> dict:
        today = date.today()
        _, skills = best_roles(con, today)
        questions = practice_questions()
        pair = dayplan.practice(today, skills, questions) or {"skill": "", "question": ""}
        rows = db.rows(con, "SELECT id, day, skill, question, answer FROM practice "
                            "ORDER BY day DESC, id DESC LIMIT ?", (HISTORY,))
        monday = (today - timedelta(days=today.weekday())).isoformat()
        counted = db.rows(con, "SELECT skill, question, day FROM practice")
        return {"today": today.isoformat(), "skill": pair["skill"], "question": pair["question"],
                "skills": skills[:7], "questions": questions, "history": rows,
                "by_skill": Counter(x["skill"] for x in counted if x["skill"]).most_common(),
                "total": len(counted),
                "this_week": sum(1 for x in counted if x["day"] >= monday),
                "done_today": any(x["day"] == today.isoformat() for x in counted)}

    @r.post("/practice")
    def save_practice(body: dict = Body(...)) -> dict:
        answer = body.get("answer")
        skill, question = str(body.get("skill") or ""), str(body.get("question") or "")
        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(400, "write an answer first")
        if len(answer) > ANSWER_MAX:
            raise HTTPException(400, f"an answer is at most {ANSWER_MAX:,} characters")
        if not skill and not question:
            raise HTTPException(400, "an answer needs the skill or the question it answers")
        now = datetime.now()
        with con:
            cur = con.execute("INSERT INTO practice (day, skill, question, answer, created_at) "
                              "VALUES (?, ?, ?, ?, ?)",
                              (now.date().isoformat(), skill[:200], question[:500],
                               answer.strip(), now.isoformat(timespec="seconds")))
        return {"id": cur.lastrowid, "day": now.date().isoformat()}

    return r
