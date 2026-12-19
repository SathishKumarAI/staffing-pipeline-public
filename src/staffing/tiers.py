"""Which tier a company belongs to, and which companies this week belongs to.

The tier decides how much of your time a firm is worth (guide section 3); the
weekly pick turns 200 rows into the 5-8 you actually work (section 6). Both are
pure functions of the row, so they are testable without a database.
"""

from __future__ import annotations

import hashlib
import re

from .constants import (
    CONSULTING_HINTS,
    DEFAULT_FIELD,
    FIELDS,
    MEGA_FIRMS,
    TIER_CONSULTING,
    TIER_MEGA,
    TIER_MIX,
    TIER_REGIONAL,
    TIER_SPECIALIST,
    WEEKLY_TARGET,
)


def _norm(s: str) -> str:
    return " ".join((s or "").lower().split())


def suggest_tier(name: str, category: str, field: str = DEFAULT_FIELD) -> int:
    """Tier for one company. Order matters: a mega-firm that also matches your
    field is still a mega-firm — you are one of thousands of candidates there,
    which is exactly the distinction tier 2 exists to make."""
    n, cat = _norm(name), _norm(category)
    if any(_has(n, h) for h in CONSULTING_HINTS) or "consulting firm" in cat:
        return TIER_CONSULTING
    if any(_has(n, m) for m in MEGA_FIRMS) or "global leader" in cat:
        return TIER_MEGA
    if any(_has(cat, k) for k in FIELDS.get(field, [])):
        return TIER_SPECIALIST
    return TIER_REGIONAL


def _has(text: str, hint: str) -> bool:
    """`hint` in `text` as whole words, never as letters inside another word.

    It was `hint in text`. On the live list that made Green Key Resources and
    Russell Reynolds direct employers ("ey" is in "key" and "reynolds") and
    three "Workforce" firms mega-generalists ("kforce"). A wrong tier is a
    wrong weekly share and a wrong draft.
    """
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(hint.strip())}(?![a-z0-9])", text))


def is_excluded(category: str, excluded: set[str]) -> bool:
    """A whole category, or one word found in it.

    117 regional firms carry 60 different category texts, so excluding a whole
    text removed one or two firms a press. One word, "healthcare", covers them.
    A word matches as a whole word: "it" does not exclude "Hospitality".
    """
    cat = _norm(category)
    return cat in excluded or any(" " not in x and _has(cat, x) for x in excluded)


def _scatter(c: dict) -> str:
    """A stable pseudo-random ordering key for one company.

    md5 of the id, not `random.shuffle`: the same pool must produce the same week
    every time the page is refreshed, or the queue would reshuffle under you
    mid-decision.
    """
    return hashlib.md5(str(c.get("id") or c.get("name", "")).encode()).hexdigest()


def weekly_picks(companies: list[dict], n: int = WEEKLY_TARGET,
                 excluded: set[str] | None = None) -> list[dict]:
    """Choose this week's companies, respecting the guide's 70/20/10 effort split.

    Takes untouched companies only (status "Not Started", never queued), highest
    hand-priority first, then verified rows — chasing an unverified row is how a
    week gets spent confirming a firm still exists. Then a firm where you already
    have a named recruiter (`named`, counted by the caller): outreach there has a
    person to go to. It is a tiebreak inside each tier and never a quota — the
    import does not get to vote on the mix.

    Below those two, order is scattered rather than alphabetical. Sorting by name
    made week one all A-names (Addison, Aerotek, Airswift, Akkodis…), which is a
    filing order, not a reason to contact a firm. The scatter is a hash of the id,
    so the list is stable — the same week shows the same companies until you act
    on them — without the alphabet deciding your quarter.

    `excluded` is a set of normalised categories you do not work. It is applied
    here, at the one place the tool decides what you should pick up, rather than
    by editing the rows: an exclusion must be undoable without having touched
    your triage, and it must never hide a firm you already started.
    """
    out = {_norm(x) for x in (excluded or set())}
    pool = [c for c in companies
            if (c.get("status") or "Not Started") == "Not Started" and not c.get("started_at")
            and not is_excluded(c.get("category", ""), out)]
    pool.sort(key=lambda c: (-int(c.get("priority") or 0), -int(c.get("verified") or 0),
                             -bool(c.get("named")), _scatter(c)))

    quota = {t: max(0, round(n * share)) for t, share in TIER_MIX.items()}
    picks: list[dict] = []
    for tier, want in quota.items():
        picks += [c for c in pool if c.get("tier") == tier][:want]
    # a thin tier must not shrink the week — backfill from whatever is left,
    # still in priority order
    if len(picks) < n:
        chosen = {c["id"] for c in picks if "id" in c}
        picks += [c for c in pool if c.get("id") not in chosen][: n - len(picks)]
    return picks[:n]


def tier_counts(companies: list[dict]) -> dict[int, int]:
    out = {TIER_SPECIALIST: 0, TIER_MEGA: 0, TIER_REGIONAL: 0, TIER_CONSULTING: 0}
    for c in companies:
        t = c.get("tier")
        if t in out:
            out[t] += 1
    return out
