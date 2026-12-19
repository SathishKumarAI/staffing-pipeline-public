"""A machine opinion on whether a role fits you — from a model on this machine.

**Local models only, by decision.** No provider account, no key to store or
leak, and no list of the firms you are approaching leaving the box. It talks to
whatever OpenAI-compatible server is already listening on loopback — Ollama,
LM Studio, llama.cpp, vLLM — and if nothing is there, every route still works
and simply says "not configured".

Three rules this file exists to keep:

- **A score never touches `tier`.** A tier is a rule you can read; a number you
  cannot audit must not decide what you spend a week on.
- **The inputs come back with the score.** "7/10" alone is unfalsifiable. Beside
  the fields it read, you can see when it scored you on a blank profile.
- **A model that does not answer in JSON is an error, never a number.** A
  fabricated score is worse than no score, for the same reason a guessed board
  slug is worse than no board.

It also refuses to score against an empty profile. Until My materials is filled
in there is nothing to compare a role to, and a number produced anyway would be
the model rating its own imagination.

ponytail: it scores the role TITLE and location, not the job description — one
call, seconds, no fetch per role. The ceiling is real and visible in the output:
an 8B model reading titles clusters its answers, and "Community Engineer" gets
about as much thought as "Account Executive". If this stops being useful, the
upgrade is to fetch each posting's text and score fewer of them, or to point
`STAFFING_LLM_MODEL` at something larger — both are the same function.

Note on the loopback address: `research.py` **refuses** loopback URLs, because
those come out of your spreadsheet. This one is loopback on purpose and comes
from your own environment. Two different questions; keep them in two files.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request

from .db import profile_gaps

# An OpenAI-compatible endpoint on loopback. Ollama serves this at :11434/v1;
# LM Studio at :1234/v1. Override with STAFFING_LLM_URL.
LLM_URL = os.environ.get("STAFFING_LLM_URL", "http://127.0.0.1:11434/v1").rstrip("/")
LLM_MODEL = os.environ.get("STAFFING_LLM_MODEL", "")
TIMEOUT = 180.0          # a local 8B model on CPU is not a web API
# Measured against llama3.1:8b on this box: 8 roles took 13s, 40 took 11s in one
# call, so the cap is about what a board holds rather than what the model can
# stand. It matters that this is not small: greenhouse returns roles
# alphabetically, so "the first 8" on an 84-role board is a filing order, which
# is the same mistake the weekly picks once made with A-names.
MAX_ROLES = 40

# The fields a score is allowed to read. Listed here so the answer can show them
# — a score whose inputs you cannot see is a number you cannot argue with.
USES = ("role", "years", "differentiator", "location_pref", "availability", "rate", "salary")


# Two things in here were learned by running it against llama3.1:8b, not guessed:
# an earlier version said the reason had to quote the role title, and the model
# dutifully echoed the title back as its reason; and with no anchors it scored a
# whole board 0. The scale below is what spreads it.
PROMPT = """You are helping one job seeker triage openings. You are not writing to anyone.

Their materials:
{me}

Score each role below from 0 to 10 for how well it fits THEM:
  10 — the same job they already do
   7 — a close variant: same craft, different title or seniority
   4 — adjacent: they could do it, it is not what they are aiming for
   0 — a different profession entirely

Then say WHY in under 12 words. The reason must compare the role to them —
"no ML in the title", "right craft, too junior", "same role, wrong continent".
Never repeat the role title back. Never invent a salary, a team or a
requirement: you can only see the title and the location.

Roles:
{roles}

Answer with JSON only, in this exact shape:
{{"scores": [{{"n": 1, "score": 7, "why": "..."}}]}}"""


class NotConfigured(RuntimeError):
    """No local model is listening. Not an error in the app — a state of the box."""


def _get(path: str, timeout: float = 5.0) -> dict:
    req = urllib.request.Request(LLM_URL + path, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 — loopback, from env
        return json.loads(r.read().decode("utf-8"))


def status() -> dict:
    """What is running locally, if anything. Never raises — the UI asks this first."""
    try:
        models = [m.get("id", "") for m in _get("/models").get("data", [])]
    except Exception as e:                                    # noqa: BLE001
        return {"configured": False, "url": LLM_URL, "model": "", "models": [],
                "detail": f"no local model server on {LLM_URL} ({e})"}
    model = LLM_MODEL or (models[0] if models else "")
    return {"configured": bool(model), "url": LLM_URL, "model": model, "models": models,
            "detail": "" if model else "the server answered but has no models loaded"}


def _chat(model: str, prompt: str, timeout: float = TIMEOUT) -> str:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }).encode("utf-8")
    req = urllib.request.Request(LLM_URL + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 — loopback
            answer = json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as e:
        raise NotConfigured(f"the local model at {LLM_URL} did not answer: {e}") from e
    return (answer["choices"][0]["message"]["content"] or "").strip()


def _parse(raw: str, count: int) -> list[dict]:
    """The model's JSON, or an error. Never a number this file made up."""
    text = raw
    if not text.startswith("{"):
        block = re.search(r"\{.*\}", raw, re.S)      # some models wrap it in prose
        text = block.group(0) if block else raw
    try:
        scores = json.loads(text).get("scores")
    except (json.JSONDecodeError, AttributeError) as e:
        raise ValueError(f"the local model did not answer in JSON: {raw[:120]}") from e
    if not isinstance(scores, list):
        raise ValueError(f"the local model answered JSON, but not scores: {raw[:120]}")
    out: dict[int, dict] = {}
    for s in scores:
        n = s.get("n")
        # Out of range, and repeated, both happen: llama3.1:8b returned 42 rows
        # for 40 roles when this was measured. First answer per role wins, and a
        # row pointing at a role that was never sent is dropped rather than
        # landed on whichever role happens to sit at that index.
        if isinstance(n, int) and 1 <= n <= count and n not in out:
            out[n] = {"n": n, "score": max(0, min(10, int(s.get("score", 0)))),
                      "why": str(s.get("why", ""))[:160]}
    return list(out.values())


def me(profile: dict) -> str:
    return "\n".join(f"- {f.replace('_', ' ')}: {profile[f]}"
                     for f in USES if (profile.get(f) or "").strip())


def score_roles(profile: dict, roles: list[dict]) -> dict:
    """Score open roles against your materials. A machine opinion, labelled as one.

    Raises `NotConfigured` when nothing is listening, and `ValueError` when the
    profile is empty or the model's answer is not usable. None of those is a
    score — that is the whole point.
    """
    st = status()
    if not st["configured"]:
        raise NotConfigured(st["detail"])
    gaps = profile_gaps(profile)
    if not me(profile).strip():
        raise ValueError("My materials is blank, so there is nothing to score a role against. "
                         "Fill it in first — a score against nothing is a number with no inputs.")
    # A cap that is not said out loud reads as "these are all the roles".
    not_scored = max(0, len(roles) - MAX_ROLES)
    roles = roles[:MAX_ROLES]
    listed = "\n".join(f"{i}. {r.get('title', '')} — {r.get('location') or 'location not given'}"
                       for i, r in enumerate(roles, 1))
    scored = _parse(_chat(st["model"], PROMPT.format(me=me(profile), roles=listed)), len(roles))
    by_n = {s["n"]: s for s in scored}
    return {
        "model": st["model"],
        "url": LLM_URL,
        "not_scored": not_scored,
        # Shown in the UI beside the scores. A number whose inputs you cannot
        # read is worse than no number when it decides your week.
        "inputs": [f for f in USES if (profile.get(f) or "").strip()],
        "missing": gaps,
        "roles": [{**r, **by_n.get(i, {"score": None, "why": "the model skipped this one"})}
                  for i, r in enumerate(roles, 1)],
    }


def demo() -> None:
    """Runnable check. Everything here is offline except `status()`, which is
    allowed to find nothing."""
    assert _parse('{"scores": [{"n": 1, "score": 7, "why": "ok"}]}', 1)[0]["score"] == 7
    # prose around the JSON is common with small models
    assert _parse('Here you go:\n{"scores":[{"n":1,"score":99,"why":"x"}]}\nHope that helps', 1) \
        == [{"n": 1, "score": 10, "why": "x"}]
    # out-of-range indexes are dropped rather than mapped onto the wrong role
    assert _parse('{"scores": [{"n": 9, "score": 5, "why": "x"}]}', 2) == []
    for bad in ("not json at all", '{"result": 7}', ""):
        try:
            _parse(bad, 1)
        except ValueError:
            pass
        else:                                        # pragma: no cover
            raise AssertionError(f"{bad!r} was accepted as a score")

    assert me({}) == "", "an empty profile must offer the model nothing"
    assert "role: ML Engineer" in me({"role": "ML Engineer", "blurb": "ignored"})

    st = status()
    assert set(st) >= {"configured", "url", "model", "models"}
    print(f"scoring OK · local model {'ready: ' + st['model'] if st['configured'] else 'absent'}")


if __name__ == "__main__":
    demo()
