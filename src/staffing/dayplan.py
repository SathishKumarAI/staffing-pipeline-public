"""The day plan: today's work as time blocks, in the order it is worth doing.

Owns: which work goes first (`order`), how it is laid on a clock (`schedule`),
the skill and question to practise today (`practice`), and the weekday pattern
in your replies (`pattern`). Does not own reading the database
(`routes/plan.py` gathers the rows) or the minutes each kind takes
(`constants.PLAN_*`). No network, no model, no writes: it takes rows and
returns blocks, so the same inputs always give the same plan.

The order, and why:

1. Work with a time attached to someone else: an interview, a call, a
   thank-you. Late on these costs the most.
2. Answers owed in a conversation already going: follow-ups, check-ins,
   keep-in-touch notes, and follow-ups due with your connections (Network).
3. The best new roles from the boards (by resume fit when there is a resume).
   A posting is freshest in its first days; a firm you have not started will
   still be there tomorrow.
4. Each firm's own steps, in the order they depend on each other: research
   (is it real, who recruits there), then apply, then outreach. A note to a
   recruiter you have not found yet cannot be written. Tier 1 firms first.
5. Recruiters on file you have never written to.
6. Practice: one skill the roles ask for and your resume lacks, and one
   interview question. Its minutes are kept back first, so a full day still
   has it. Practice that is always cut is not a plan.

A break goes in after every PLAN_BREAK_AFTER minutes of work. What does not
fit in the hours you gave is returned as `later`, never dropped.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time, timedelta

from .constants import (
    PLAN_BREAK_AFTER,
    PLAN_BREAK_MINUTES,
    PLAN_DEFAULT_MINUTES,
    PLAN_MINUTES,
    PLAN_PATTERN_MIN,
    PLAN_PRACTICE_MINUTES,
    PLAN_REACH,
    PLAN_REACH_MINUTES,
)

TIMED = ("interview", "call", "thank_you")
REPLIES = ("follow_up", "check_in", "keep_warm")
STEPS = ("research", "apply", "outreach")      # one firm's steps, in dependency order
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _task_item(t: dict, kinds: dict[str, str], today: str) -> dict:
    late = t["due_date"] < today
    return {"kind": "task", "task_kind": t["kind"], "ref": t["id"],
            "company_id": t["company_id"],
            "label": f"{kinds.get(t['kind'], t['kind'])}: {t['company']}",
            "why": f"late since {t['due_date']}" if late else "due today",
            "minutes": PLAN_MINUTES.get(t["kind"], PLAN_DEFAULT_MINUTES)}


def order(tasks: list[dict], roles: list[dict], reach: list[dict],
          kinds: dict[str, str], today: str, connect: list[dict] = ()) -> list[dict]:
    """Everything worth doing today, first things first. Practice is not here:
    `schedule` keeps its minutes back and puts it last."""
    tier = lambda t: (t.get("tier") or 9, t["due_date"])  # noqa: E731
    step = lambda t: (t.get("tier") or 9, t["company_id"],  # noqa: E731
                      STEPS.index(t["kind"]) if t["kind"] in STEPS else len(STEPS),
                      t["due_date"])
    first = [t for t in tasks if t["kind"] in TIMED or t["kind"] in REPLIES]
    rest = [t for t in tasks if t not in first]
    items = [_task_item(t, kinds, today)
             for t in sorted(first, key=lambda t: (t["kind"] not in TIMED, *tier(t)))]
    # A connection's follow-up is a reply owed too, to someone who gave you time.
    items += [{"kind": "connect", "ref": c["id"],
               "label": f"Follow up with {c['name']}"
                        + (f" ({c['company']})" if c["company"] else ""),
               "why": f"due {c['next_on']}", "minutes": PLAN_MINUTES["connect"]} for c in connect]
    for r in roles:
        items.append({"kind": "role", "ref": r["id"], "company_id": r["company_id"],
                      "label": f"Apply: {r['title']} at {r['company']}",
                      "why": (f"{r['fit']['percent']}% of its skills are in your resume"
                              if r.get("fit") else f"new on {r['first_seen']}")
                             + ("; the firm employed graduates on OPT" if r.get("opt") else ""),
                      "minutes": PLAN_MINUTES["apply"]})
    items += [_task_item(t, kinds, today) for t in sorted(rest, key=step)]
    if reach:
        names = ", ".join(c["name"] for c in reach[:PLAN_REACH])
        items.append({"kind": "reach", "ref": [c["id"] for c in reach[:PLAN_REACH]],
                      "label": f"Write to {min(len(reach), PLAN_REACH)} recruiters you have "
                               f"never written to",
                      "why": names,
                      "minutes": PLAN_REACH_MINUTES * min(len(reach), PLAN_REACH)})
    return items


def schedule(items: list[dict], start: datetime, hours: float,
             practice_item: dict | None) -> dict:
    """Lay the items on a clock from `start`, with breaks, keeping practice's
    minutes back. Answers the blocks that fit and the items that did not."""
    budget = int(hours * 60) - (PLAN_PRACTICE_MINUTES if practice_item else 0)
    blocks: list[dict] = []
    later: list[dict] = []
    at, used, since_break = start, 0, 0

    def put(item: dict) -> None:
        nonlocal at, since_break
        end = at + timedelta(minutes=item["minutes"])
        blocks.append({**item, "start": f"{at:%H:%M}", "end": f"{end:%H:%M}"})
        at, since_break = end, since_break + item["minutes"]

    for item in items:
        if used + item["minutes"] > budget:
            later.append(item)
            continue
        room = budget - used - item["minutes"]
        if since_break >= PLAN_BREAK_AFTER and room >= PLAN_BREAK_MINUTES:
            put({"kind": "break", "label": "Break", "why": "away from the screen",
                 "minutes": PLAN_BREAK_MINUTES})
            used += PLAN_BREAK_MINUTES
            since_break = 0
        put(item)
        used += item["minutes"]
    if practice_item:
        put(practice_item)
    return {"blocks": blocks, "later": later,
            "ends": blocks[-1]["end"] if blocks else f"{start:%H:%M}"}


def missing_skills(matches: list[dict]) -> list[str]:
    """Skills the roles name and the resume lacks, most asked-for first. Ties
    keep the order they were first seen in, so one input gives one answer."""
    counts: Counter[str] = Counter()
    for m in matches:
        for w in m["keywords"]:
            if w["kind"] == "skill" and not w["found"]:
                counts[w["word"]] += 1
    return [w for w, _ in counts.most_common()]


def practice(day: date, skills: list[str], questions: list[str]) -> dict | None:
    """Today's skill and question. They turn over daily, by the date, so the
    same day always shows the same pair and the next day shows the next."""
    if not skills and not questions:
        return None
    n = day.toordinal()
    skill = skills[n % min(len(skills), 7)] if skills else ""
    question = questions[n % len(questions)] if questions else ""
    parts = ([f"read up on {skill} and write one line on where you used it"] if skill else []) \
        + ([f"answer out loud: \"{question}\""] if question else [])
    return {"kind": "practice", "label": "Practise",
            "why": "; ".join(parts), "skill": skill, "question": question,
            "minutes": PLAN_PRACTICE_MINUTES}


def pattern(reply_days: list[str]) -> dict:
    """Which weekday replies arrive on. Under PLAN_PATTERN_MIN replies it says
    so and names no day: three replies is not a pattern."""
    n = len(reply_days)
    if n < PLAN_PATTERN_MIN:
        return {"enough": False, "replies": n,
                "say": f"{n} repl{'y' if n == 1 else 'ies'} logged so far; a pattern needs "
                       f"{PLAN_PATTERN_MIN}."}
    by_day = Counter(date.fromisoformat(d[:10]).weekday() for d in reply_days)
    best, k = max(sorted(by_day.items()), key=lambda x: x[1])
    return {"enough": True, "replies": n, "best_day": WEEKDAYS[best],
            "say": f"{k} of {n} replies came on a {WEEKDAYS[best]}. Send what matters "
                   f"most early that day or the day before."}


def parse_start(raw: str) -> time:
    """`HH:MM`, 24-hour. Anything else is a ValueError, which the route turns
    into a 400: a plan starting at a time you did not mean is a wrong plan."""
    hh, mm = raw.split(":")
    return time(int(hh), int(mm))


if __name__ == "__main__":
    kinds = {"follow_up": "Follow up", "interview": "Interview", "apply": "Apply"}
    tasks = [
        {"id": 1, "kind": "follow_up", "company_id": 1, "company": "Acme", "tier": 3,
         "due_date": "2026-12-10"},
        {"id": 2, "kind": "interview", "company_id": 2, "company": "Beta", "tier": 1,
         "due_date": "2026-12-18"},
        {"id": 3, "kind": "apply", "company_id": 3, "company": "Gamma", "tier": 1,
         "due_date": "2026-12-18"},
    ]
    tasks.append({"id": 4, "kind": "outreach", "company_id": 3, "company": "Gamma", "tier": 1,
                  "due_date": "2026-12-01"})
    tasks.append({"id": 5, "kind": "research", "company_id": 3, "company": "Gamma",
                  "tier": 1, "due_date": "2026-12-18"})
    role = {"id": 9, "title": "ML Engineer", "company": "Delta", "company_id": 4,
            "first_seen": "2026-12-17"}
    items = order(tasks, [role], [], kinds, "2026-12-18")
    # timed, then the reply owed, then the new role, then Gamma's steps in order
    assert [i["ref"] for i in items] == [2, 1, 9, 5, 3, 4], [i["ref"] for i in items]
    net = order(tasks, [role], [], kinds, "2026-12-18",
                [{"id": 77, "name": "Ana", "company": "", "next_on": "2026-12-17"}])
    assert [i["ref"] for i in net][:3] == [2, 1, 77]           # after the reply, before the role
    p = practice(date(2026, 12, 18), ["kubernetes", "spark"], ["Tell me about yourself."])
    plan = schedule(items * 2, datetime(2026, 12, 18, 9, 0), 3, p)
    assert plan["blocks"][-1]["kind"] == "practice"               # kept back, never cut
    assert plan["ends"] <= "12:00", plan["ends"]
    assert plan["later"], "nine items cannot fit in three hours"
    assert any(b["kind"] == "break" for b in plan["blocks"])
    assert not pattern(["2026-12-15"] * 4)["enough"]
    assert pattern(["2026-12-15"] * 4 + ["2026-12-16"])["best_day"] == "Tuesday"
    assert practice(date(2026, 12, 18), [], []) is None
    print("dayplan self-check ok")
