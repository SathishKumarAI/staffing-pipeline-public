"""Tiering decides where your week goes, so the rules that surprise people get a test."""

from __future__ import annotations

from staffing.constants import (
    TIER_CONSULTING,
    TIER_MEGA,
    TIER_REGIONAL,
    TIER_SPECIALIST,
)
from staffing.tiers import suggest_tier, weekly_picks


def test_specialist_when_category_matches_my_field():
    assert suggest_tier("Motion Recruitment", "IT Staffing", "it") == TIER_SPECIALIST
    assert suggest_tier("Vaco", "Finance/Accounting Staffing", "finance") == TIER_SPECIALIST


def test_same_firm_is_not_specialist_for_another_field():
    """An accounting firm is tier 3 to a developer — that is the whole point of
    filtering to your own categories before you spend a week on outreach."""
    assert suggest_tier("Vaco", "Finance/Accounting Staffing", "it") == TIER_REGIONAL


def test_mega_beats_field_match():
    """Robert Half staffs accountants, but you are still one of thousands there."""
    assert suggest_tier("Robert Half", "Finance/Accounting Staffing", "finance") == TIER_MEGA
    assert suggest_tier("TEKsystems", "IT Staffing", "it") == TIER_MEGA


def test_a_hint_matches_whole_words_not_letters_inside_one():
    """All five were wrong on the live list on 2026-12-12."""
    for name in ("Green Key Resources", "Russell Reynolds Associates"):     # "ey"
        assert suggest_tier(name, "Finance Staffing", "it") == TIER_REGIONAL, name
    for name in ("Volt Workforce Solutions", "MAU Workforce Solutions"):    # "kforce"
        assert suggest_tier(name, "IT / Engineering Staffing", "it") == TIER_SPECIALIST, name
    assert suggest_tier("Kforce", "IT Staffing", "it") == TIER_MEGA
    assert suggest_tier("EY", "Consulting", "it") == TIER_CONSULTING


def test_every_way_the_sheet_writes_it_is_my_field():
    for cat in ("IT Staffing", "IT / Digital Staffing", "Finance/Accounting/IT/HR Staffing",
                "Technology Staffing", "Tech & Creative"):
        assert suggest_tier("Mondo", cat, "it") == TIER_SPECIALIST, cat
    # the letters "it" inside a word are not the field
    assert suggest_tier("Acme", "Hospitality & Security Staffing", "it") == TIER_REGIONAL


def test_consulting_is_a_direct_employer():
    assert suggest_tier("Accenture", "Consulting Firm", "it") == TIER_CONSULTING
    assert suggest_tier("Deloitte", "IT Staffing", "it") == TIER_CONSULTING


def _c(i, tier, **kw):
    return {"id": i, "name": f"c{i}", "tier": tier, "status": "Not Started",
            "started_at": None, "priority": 0, "verified": 1, **kw}


def test_weekly_pick_respects_the_effort_split():
    pool = [_c(i, 1) for i in range(10)] + [_c(10 + i, 2) for i in range(10)] \
        + [_c(20 + i, 3) for i in range(10)] + [_c(30 + i, 4) for i in range(10)]
    picks = weekly_picks(pool, 7)
    tiers = [p["tier"] for p in picks]
    assert len(picks) == 7
    assert tiers.count(1) >= 3          # 70% of the week is specialist + regional
    assert tiers.count(3) >= 1
    assert tiers.count(2) <= 2          # mega-firms stay a thin slice


def test_already_worked_companies_are_never_re_picked():
    pool = [_c(1, 1, status="Applied"), _c(2, 1, started_at="2026-08-01"), _c(3, 1)]
    assert [p["id"] for p in weekly_picks(pool, 5)] == [3]


def test_hand_priority_wins_over_everything():
    pool = [_c(1, 1), _c(2, 1, priority=3), _c(3, 1)]
    assert weekly_picks(pool, 1)[0]["id"] == 2


def test_a_thin_tier_does_not_shrink_the_week():
    """Only tier 1 companies left? The week is still seven, not three."""
    pool = [_c(i, 1) for i in range(9)]
    assert len(weekly_picks(pool, 7)) == 7


def test_picks_are_stable_across_calls():
    """The same pool must give the same week twice — a reshuffle on every page
    refresh would move the list under you while you are deciding."""
    pool = [_c(i, 1 + i % 4) for i in range(40)]
    assert [p["id"] for p in weekly_picks(pool, 7)] == [p["id"] for p in weekly_picks(pool, 7)]


def test_picks_are_not_just_the_alphabet():
    """Ordering by name made week one all A-names; the tier mix is a reason to
    contact a firm, the first letter of its name is not."""
    pool = [dict(_c(i, 1), name=f"{chr(65 + i // 4)}{i} Staffing") for i in range(40)]
    names = [p["name"] for p in weekly_picks(pool, 7)]
    assert names != sorted(names)


def test_among_equals_a_firm_with_a_named_recruiter_is_picked_first():
    """Outreach to a firm where you have a human goes somewhere; to one where
    you have nobody, it goes to a careers page. Only a tiebreak, though."""
    pool = [_c(i, 1) for i in range(10)] + [_c(99, 1, named=1)]
    assert weekly_picks(pool, 1)[0]["id"] == 99
    # Hand priority and verification still outrank it.
    pool = [_c(1, 1, priority=2), _c(2, 1, named=1)]
    assert weekly_picks(pool, 1)[0]["id"] == 1
    pool = [_c(1, 1), _c(2, 1, named=1, verified=0)]
    assert weekly_picks(pool, 1)[0]["id"] == 1


def test_a_named_recruiter_never_changes_the_tier_mix():
    """The import must not start voting on your week: give every tier-2 firm a
    named contact and tier 2 still gets its 20%, no more."""
    pool = [_c(i, 1) for i in range(10)] + [_c(10 + i, 2, named=3) for i in range(10)] \
        + [_c(20 + i, 3) for i in range(10)] + [_c(30 + i, 4) for i in range(10)]
    plain = [dict(c, named=0) for c in pool]
    tiers = lambda p: sorted(c["tier"] for c in weekly_picks(p, 7))   # noqa: E731
    assert tiers(pool) == tiers(plain)
