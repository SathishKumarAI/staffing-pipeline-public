"""Wording for your resume against one job post, from a model on this machine.

Owns: the prompt, and the check of every line the model gives back.
Does not own: which skills a post names or which your resume has (`ats.py`,
words only), or talking to the model (`scoring.py`: loopback only, optional).

Why it exists: the resume check lists the skills a post names that your resume
lacks, and stops. Often the resume does show the skill, in other words. A
model can find that line and say it in the post's words.

The danger is plain: a model asked to make a resume match a post will add the
missing skill whether you have it or not. So nothing it writes is trusted:

- A suggestion must quote a line that IS in your resume. One that quotes a
  line it made up is dropped, and counted.
- Every rewrite names one skill your resume does not state today: that is its
  purpose, and the page says so on each row. Whether the line really is that
  skill is yours to judge; no word check can.
- A rewrite that names any OTHER skill, or a number, your resume does not hold
  is kept and FLAGGED with what it added. Dropping it would hide the one case
  worth seeing; passing it silently would put a claim in your mouth.
- It never writes to the resume. It shows wording; you copy what is true.
- A model that does not answer in JSON is an error, never a suggestion.

Only the resume and the two skill lists go to the model. The job post itself
does not: the lists are what the rewrite is for, and a short prompt keeps a
small model on the task.
"""

from __future__ import annotations

import json
import re

from . import ats
from .scoring import LLM_URL, NotConfigured, _chat, status

MAX_SUGGESTIONS = 8
MAX_RESUME = 12_000      # characters sent to the model

PROMPT = """You help one job seeker reword lines of their own resume. You do not write new claims.

Their resume:
<<<
{resume}
>>>

A job post names these skills that the resume does not state, in the post's spelling:
{missing}

Find up to {n} resume lines that ALREADY describe one of those skills in other words, and
reword each so the skill is named plainly.

Rules:
- "line" is one line of the resume, copied exactly, character for character.
- "rewrite" states the same fact. Use only what the resume says. Never add a tool, a
  number, an employer or a year that the resume does not state.
- "skill" is the skill from the list that the rewrite names.
- If no resume line supports a skill, leave that skill out. Fewer honest lines are
  better than more invented ones. An empty list is a correct answer.
- Plain words. No "leveraged", "spearheaded", "utilized", "passionate".

Answer with JSON only, in this exact shape:
{{"suggestions": [{{"line": "...", "rewrite": "...", "skill": "..."}}]}}"""


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold().strip(" -*•·\t")


def check(raw: str, resume: str, missing: list[str]) -> dict:
    """The model's answer, with everything untrue to the resume taken out or
    marked. Raises `ValueError` when the answer is not usable JSON."""
    text = raw if raw.startswith("{") else (re.search(r"\{.*\}", raw, re.S) or [raw])[0]
    try:
        asked = json.loads(text).get("suggestions")
    except (json.JSONDecodeError, AttributeError) as e:
        raise ValueError(f"the local model did not answer in JSON: {raw[:120]}") from e
    if not isinstance(asked, list):
        raise ValueError(f"the local model answered JSON, but not suggestions: {raw[:120]}")
    lines = {_norm(ln): ln.strip() for ln in resume.splitlines() if ln.strip()}
    whole = _norm(resume)
    wanted = {m.casefold(): m for m in missing}
    numbers = set(re.findall(r"\d+(?:\.\d+)?", resume))
    kept: list[dict] = []
    dropped = 0
    seen: set[str] = set()
    for s in asked:
        if not isinstance(s, dict):
            dropped += 1
            continue
        line, rewrite = str(s.get("line") or "").strip(), str(s.get("rewrite") or "").strip()
        key = _norm(line)
        # The line must be the resume's own: a whole line, or a part of one.
        if not key or not rewrite or key in seen or _norm(rewrite) == key \
                or not (key in lines or (len(key) >= 20 and key in whole)):
            dropped += 1
            continue
        seen.add(key)
        skill = wanted.get(str(s.get("skill") or "").strip().casefold(), "")
        # A rewrite that does not name its skill does nothing: llama3.1:8b
        # gave "Trained PyTorch models" for Python on 2026-12-13.
        if not skill or skill.casefold() not in rewrite.casefold():
            dropped += 1
            continue
        # What the rewrite claims beyond its one skill: another named skill
        # the resume lacks, or a figure. `ats.match` is the resume check's own
        # word check.
        adds = [k["word"] for k in ats.match(resume, rewrite)["keywords"]
                if k["kind"] == "skill" and not k["found"]
                and k["word"].casefold() != skill.casefold()]
        adds += [n for n in re.findall(r"\d+(?:\.\d+)?", rewrite) if n not in numbers]
        kept.append({"line": lines.get(key, line), "rewrite": rewrite[:400], "skill": skill,
                     "adds": list(dict.fromkeys(adds))})
        if len(kept) == MAX_SUGGESTIONS:
            break
    return {"suggestions": kept, "dropped": dropped}


def suggest(resume: str, job: str) -> dict:
    """Wording suggestions for `resume` against `job`. Raises `NotConfigured`
    when no model is listening and `ValueError` when its answer is unusable."""
    found = ats.match(resume, job)
    missing = [k["word"] for k in found["keywords"] if k["kind"] == "skill" and not k["found"]]
    if not missing:
        return {"suggestions": [], "dropped": 0, "missing": [], "model": "", "url": LLM_URL,
                "note": "Your resume already names every skill the post names."}
    st = status()
    if not st["configured"]:
        raise NotConfigured(st["detail"])
    raw = _chat(st["model"], PROMPT.format(resume=resume[:MAX_RESUME], n=MAX_SUGGESTIONS,
                                           missing=", ".join(missing[:30])))
    out = check(raw, resume, missing)
    return {**out, "missing": missing, "model": st["model"], "url": LLM_URL,
            "note": "" if out["suggestions"] else
            "The model found no line of your resume that shows one of the missing skills."}


def _demo() -> None:
    resume = ("Built ETL jobs in Airflow that load 40 tables a night.\n"
              "- Trained PyTorch models for search ranking.\n"
              "Wrote SQL reports for the finance team.")
    ok = json.dumps({"suggestions": [
        {"line": "Built ETL jobs in Airflow that load 40 tables a night.",
         "rewrite": "Built data pipelines (ETL jobs in Airflow) that load 40 tables a night.",
         "skill": "data pipelines"},
        # Quotes a line the resume does not hold: dropped.
        {"line": "Led a team of 12 engineers on Kubernetes.", "rewrite": "Ran Kubernetes.",
         "skill": "Kubernetes"},
        # A real line, but the rewrite adds a second tool and a figure: kept, flagged.
        {"line": "- Trained PyTorch models for search ranking.",
         "rewrite": "Trained PyTorch models on Kubernetes with Docker, raising clicks 30%.",
         "skill": "Kubernetes"},
        # The same line twice: once.
        {"line": "Trained PyTorch models for search ranking.", "rewrite": "x", "skill": ""},
        "not an object",
    ]})
    got = check(ok, resume, ["data pipelines", "Kubernetes"])
    assert got["dropped"] == 3, got
    first, second = got["suggestions"]
    assert first["skill"] == "data pipelines" and first["adds"] == [], first
    assert second["line"] == "- Trained PyTorch models for search ranking."
    assert second["skill"] == "Kubernetes" and second["adds"] == ["Docker", "30"], second
    # Prose around the JSON is common with small models.
    assert check("Here you go:\n" + ok + "\nHope that helps", resume, [])["dropped"] == 5
    for bad in ("not json", '{"result": 1}', ""):
        try:
            check(bad, resume, [])
        except ValueError:
            pass
        else:                                         # pragma: no cover
            raise AssertionError(f"{bad!r} was accepted as suggestions")
    # Nothing missing: no model is asked, so this works with none running.
    assert suggest("Python and SQL.", "Requirements: Python, SQL.")["suggestions"] == []
    print("tailor self-check ok")


if __name__ == "__main__":
    _demo()
