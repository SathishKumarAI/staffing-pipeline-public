"""Your settings: one list of choices and their defaults, used on every screen.

Owns: what can be set (`FIELDS`), each one's default and allowed values, what a
level means for a job title (`LEVELS`), and checking a value before it is
stored. Does not own storing (`settings` table, read and written by
`routes/settings.py`) or the Settings page (`web/js/views/settingspage.js`).

This is the one defaults file (owner request, 2026-12-18): the theme starts
light, Your day starts at 09:00 for 4 hours, the level is entry and mid. The
page reads them from `GET /api/settings`, so every screen uses the same values;
a value saved once applies everywhere. Asked once on first open, changed any
time from Settings.

An unknown key or a value not on its list is refused, never coerced: a level of
"senoir" stored as "any" would quietly show every Director role.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

# What each level drops from a board read, and what Your day ranks lower.
# Whole words (`roles.title_matches`): "staff" does not match "staffing".
_ABOVE_MID = ("staff", "principal", "director", "head of", "vp", "vice president",
              "distinguished", "fellow", "chief", "l6", "l7", "l8")
_SENIOR = ("senior", "sr", "lead", "manager", "architect", "l5")
_JUNIOR = ("intern", "internship", "new grad", "new graduate", "entry level", "junior",
           "associate", "apprentice", "l3")
LEVELS: dict[str, dict[str, Any]] = {
    "entry": {"label": "Entry level only", "drop": _ABOVE_MID + _SENIOR, "lower": ()},
    # The owner's choice on 2026-12-18. 175 of 854 kept titles then said Staff.
    "entry_mid": {"label": "Entry and mid level", "drop": _ABOVE_MID, "lower": _SENIOR},
    "mid_senior": {"label": "Mid and senior level", "drop": _ABOVE_MID + _JUNIOR, "lower": ()},
    "any": {"label": "Any level", "drop": (), "lower": ()},
}
LOWER_WEIGHT = 0.5      # a lower-ranked title's fit is multiplied by this in Your day

DEGREES = {"none": "No degree yet", "bachelors": "Bachelor's", "masters": "Master's",
           "phd": "PhD", "postgrad": "Postgraduate (postdoc, certificate)"}
VISAS = {"citizen": "US citizen or green card", "f1": "F-1 student", "cpt": "F-1 on CPT",
         "opt": "F-1 on OPT", "stem_opt": "F-1 on STEM OPT", "h1b": "H-1B",
         "other": "Something else"}
THEMES = {"light": "Light", "dark": "Dark", "system": "Follow this computer"}
MOTION = {"on": "On (lists arrive item by item after a press)", "off": "Off"}
# Table row height (redesign 21). Compact is for a long list on a small screen.
DENSITY = {"comfortable": "Comfortable", "compact": "Compact"}

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# key: (default, check). A check returns the value to store or raises ValueError.
def _one_of(options: dict[str, str]):
    def check(v: Any) -> str:
        if v not in options:
            raise ValueError(f"one of {', '.join(options)}")
        return v
    return check


def _number(lo: float, hi: float, whole: bool = False):
    def check(v: Any) -> float | int:
        try:
            n = float(v)
        except (TypeError, ValueError) as e:
            raise ValueError(f"a number from {lo:g} to {hi:g}") from e
        if not lo <= n <= hi or (whole and n != int(n)):
            raise ValueError(f"a {'whole ' if whole else ''}number from {lo:g} to {hi:g}")
        return int(n) if whole else n
    return check


def _time(v: Any) -> str:
    if not isinstance(v, str) or not _TIME.match(v):
        raise ValueError("a time like 09:00")
    return v


def _words(v: Any) -> str:
    if not isinstance(v, str) or len(v) > 400:
        raise ValueError("words separated by commas, at most 400 characters")
    return ", ".join(w.strip() for w in v.split(",") if w.strip())


def _day_or_blank(v: Any) -> str:
    """A date as YYYY-MM-DD, or '' for "not set". Not set is a real answer:
    someone still in school has no OPT end date."""
    if v == "":
        return ""
    try:
        return date.fromisoformat(str(v)).isoformat()
    except ValueError as e:
        raise ValueError("a date like 2027-05-15, or empty") from e


def _flag(v: Any) -> bool:
    if not isinstance(v, bool):
        raise ValueError("true or false")
    return v


FIELDS: dict[str, tuple[Any, Any]] = {
    "level": ("entry_mid", _one_of({k: v["label"] for k, v in LEVELS.items()})),
    "degree": ("masters", _one_of(DEGREES)),
    "visa": ("opt", _one_of(VISAS)),
    "theme": ("light", _one_of(THEMES)),
    "motion": ("on", _one_of(MOTION)),
    "density": ("comfortable", _one_of(DENSITY)),
    "plan_start": ("09:00", _time),
    "plan_hours": (4, _number(1, 12)),
    "week_goal": (0, _number(0, 99, whole=True)),
    "role_terms": ("machine learning, ml, ai, genai, llm, data scientist, applied scientist",
                   _words),
    "role_skip": ("intern, sales, recruiter, account executive", _words),
    # For the Status screen (studentstatus.py). Blank until you give them.
    "program_end": ("", _day_or_blank),     # the program end date on your I-20
    "opt_end": ("", _day_or_blank),         # the end date on your OPT or STEM OPT EAD
    "unemployed_days": (0, _number(0, 150, whole=True)),   # days used, as you count them
    "asked": (False, _flag),        # the Settings page has been opened once
}
DEFAULTS = {k: d for k, (d, _) in FIELDS.items()}


def check(changes: dict[str, Any]) -> dict[str, Any]:
    """The changes, each checked. Raises ValueError naming the first bad key."""
    out = {}
    for k, v in changes.items():
        if k not in FIELDS:
            raise ValueError(f"unknown setting {k!r}; one of {', '.join(FIELDS)}")
        try:
            out[k] = FIELDS[k][1](v)
        except ValueError as e:
            raise ValueError(f"{k} must be {e}") from e
    return out


def choices() -> dict[str, dict[str, str]]:
    """The labels the Settings page shows, from the same lists the checks use."""
    return {"level": {k: v["label"] for k, v in LEVELS.items()}, "degree": DEGREES,
            "visa": VISAS, "theme": THEMES, "motion": MOTION, "density": DENSITY}


def level(name: str) -> dict[str, Any]:
    return LEVELS.get(name, LEVELS[DEFAULTS["level"]])


if __name__ == "__main__":
    assert check({"level": "entry", "plan_hours": "4.5", "week_goal": 10}) == \
        {"level": "entry", "plan_hours": 4.5, "week_goal": 10}
    for bad in ({"level": "senoir"}, {"plan_start": "9am"}, {"week_goal": 2.5},
                {"theme": "blue"}, {"nope": 1}, {"asked": "yes"}):
        try:
            check(bad)
        except ValueError:
            continue
        raise AssertionError(bad)
    assert check({"role_terms": " ml , ,ai "}) == {"role_terms": "ml, ai"}
    got = check({"program_end": "2027-05-15", "opt_end": ""})
    assert got == {"program_end": "2027-05-15", "opt_end": ""}, got
    assert DEFAULTS["theme"] == "light" and DEFAULTS["level"] == "entry_mid"
    assert "staff" in level("entry_mid")["drop"] and "senior" in level("entry_mid")["lower"]
    print("settings self-check ok")
