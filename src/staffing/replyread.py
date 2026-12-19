"""What a recruiter's reply says to do next.

Owns: reading one pasted reply for a day, a kind of next step, and the facts it
states (through `ats.facts`). Writes nothing and decides nothing: it proposes,
and the page shows the proposal for you to accept or change.
Does not own logging the reply or adding the task; those are the existing
`POST /api/interactions` and `POST /api/tasks`.

A day is read only when the text names one: a weekday, "tomorrow", "today", or
a month and a day. "Next week" is not a day, and no day is guessed from it. A
weekday means the next one, never today: "can you talk Thursday" said on a
Thursday is next week's, because a call is not set for the day you read it.

No network import and no model, like `paste.py` and `ats.py`.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from . import ats

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december")
# Ordered: the first that matches wins, and the order is the reason. A reply
# that mentions an interview and a call ("call me to set up the interview") is
# about the interview.
KINDS = (
    ("interview", r"\binterview(?:s|ing)?\b"),
    ("check_in", r"\bsubmit(?:ted|ting)?\b|\bsent (?:your|you) (?:profile|resume)\b"
                 r"|\bpresent(?:ed)? (?:you|your)\b"),
    ("call", r"\bcall\b|\bchat\b|\bspeak\b|\btalk\b|\bconnect\b|\bphone\b|\bzoom\b|\bmeet\b"),
)
WEEKDAY_RE = re.compile(r"\b(" + "|".join(WEEKDAYS) + r"|mon|tue|tues|wed|thu|thur|thurs|fri)\b",
                        re.IGNORECASE)
MONTH_DAY_RE = re.compile(
    r"\b(" + "|".join(m[:3] for m in MONTHS) + r")[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b",
    re.IGNORECASE)


def _day(text: str, today: date) -> tuple[str, str]:
    """(ISO day, the words it came from), or ('', '')."""
    low = text.lower()
    if re.search(r"\btomorrow\b", low):
        return (today + timedelta(days=1)).isoformat(), "tomorrow"
    m = MONTH_DAY_RE.search(text)
    if m:
        month = next(i for i, name in enumerate(MONTHS, 1) if name.startswith(m.group(1).lower()))
        try:
            d = date(today.year, month, int(m.group(2)))
        except ValueError:
            d = None
        if d:
            # A day already past is next year's: nobody proposes a call in the past.
            if d < today:
                d = date(today.year + 1, month, int(m.group(2)))
            return d.isoformat(), m.group(0)
    m = WEEKDAY_RE.search(text)
    if m:
        want = next(i for i, name in enumerate(WEEKDAYS) if name.startswith(m.group(1).lower()[:3]))
        ahead = (want - today.weekday()) % 7 or 7
        return (today + timedelta(days=ahead)).isoformat(), m.group(0)
    if re.search(r"\btoday\b", low):
        return today.isoformat(), "today"
    return "", ""


def read(text: str, today: date | None = None) -> dict[str, Any]:
    """The proposal for one reply. `task` is None when the text names no step."""
    today = today or date.today()
    kind = next((k for k, rx in KINDS if re.search(rx, text, re.IGNORECASE)), "")
    day, words = _day(text, today)
    task = None
    if kind:
        # A step with no day named is due in two days: soon, and not today.
        task = {"kind": kind, "due": day or (today + timedelta(days=2)).isoformat(),
                "day_from": words}
    return {"task": task, "facts": ats.facts(text)}


def _demo() -> None:
    thu = date(2026, 12, 10)            # a Thursday
    r = read("Thanks! Can you talk Tuesday at 2pm? The client pays $80/hr on W2.", thu)
    assert r["task"] == {"kind": "call", "due": "2026-12-15", "day_from": "Tuesday"}, r
    assert {f["label"]: f["value"] for f in r["facts"]}["Terms"] == "W2"
    assert read("Are you free Thursday for a call?", thu)["task"]["due"] == "2026-12-17"
    assert read("Let's chat tomorrow.", thu)["task"]["due"] == "2026-12-11"
    assert read("Interview is on Dec 18th. I will call you first.", thu)["task"] == {
        "kind": "interview", "due": "2026-12-18", "day_from": "Dec 18th"}
    assert read("I submitted your profile to the client.", thu)["task"]["kind"] == "check_in"
    assert read("I submitted your profile.", thu)["task"]["due"] == "2026-12-12"   # no day named
    assert read("Call me on Jan 5", thu)["task"]["due"] == "2027-01-05"            # next year
    assert read("Thanks, noted. Nothing open right now.", thu)["task"] is None
    assert read("Maybe next week?", thu)["task"] is None            # no step, no guess
    print("replyread self-check ok")


if __name__ == "__main__":
    _demo()
