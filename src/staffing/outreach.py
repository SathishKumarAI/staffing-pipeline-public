"""Drafting the message, because "send the recruiter a note" is where the week stalls.

Every rule encoded here is sourced in `docs/OUTREACH.md`; the short version:

- **Connect with no note, message after they accept.** No-note requests are
  accepted far more often, and the note's real value shows up *after* the
  accept, not before. So the note is optional and short; the message is the work.
- **Lead with what you bring, not what you want.** A recruiter is measured on
  filling roles. "I need a job" is their problem; "I do X" is their solution.
- **50-70 words.** Recruiters skim. Long messages are skipped.
- **One specific ask.** "Do you have 10 minutes Thursday?" beats "let me know
  your thoughts", which is free to ignore.
- **One follow-up, 5-7 days, then stop.** Already the cadence the rest of the
  tool enforces — this module just writes the words.

The tier changes what you are even asking for, which is why one template would
be wrong: a mega-generalist wants you in their system, a boutique wants a
relationship, and a consulting firm is not a recruiter at all — it is the
employer, and pitching it like an agency reads as not having looked.

Nothing here invents a fact about you. A profile field you have not filled in
comes out as a visible [placeholder] and is listed in `missing`, because a draft
that quietly guesses your rate is worse than no draft.
"""

from __future__ import annotations

from typing import Any

from .constants import (
    FOLLOW_UP_DAYS,
    TIER_CONSULTING,
    TIER_MEGA,
    TIER_REGIONAL,
    TIER_SPECIALIST,
)

# LinkedIn caps a connection note at 300 characters; the acceptance data peaks
# well under that, so the draft targets the peak and the UI shows the count.
NOTE_LIMIT = 300
NOTE_SWEET_SPOT = (120, 180)

KINDS = ("email", "connect", "message", "follow_up", "keep_warm")


def _f(profile: dict[str, Any], field: str, placeholder: str) -> str:
    """A profile value, or a bracket you cannot miss in the draft."""
    return (profile.get(field) or "").strip() or f"[{placeholder}]"


def _missing(profile: dict[str, Any], *fields: str) -> list[str]:
    return [f for f in fields if not (profile.get(f) or "").strip()]


def _first_name(contact: dict[str, Any] | None) -> str:
    name = ((contact or {}).get("name") or "").strip()
    return name.split()[0] if name else "there"


def _connect(profile, company, contact) -> str:
    # No company category here on purpose. The spreadsheet's categories run to
    # "Finance/Accounting/IT/HR Staffing & Consulting" — 46 characters — which
    # pushed the note past the length its own guidance tells you to hit. The
    # firm knows what it does; the note is about you.
    who = (f"{_f(profile, 'role', 'your target role')}, {_f(profile, 'years', 'N')} years, "
           f"{_f(profile, 'differentiator', 'what you did')}.")
    # A consulting firm hires for itself. Telling one it "places people" is the
    # tell that you did not look at what it is.
    if (company.get("tier") or TIER_REGIONAL) == TIER_CONSULTING:
        return (f"Hi {_first_name(contact)} — {who} Following your team rather than pitching — "
                f"better visible before a req than after. Connecting.")
    return (f"Hi {_first_name(contact)} — {who} Rather than land in your inbox twice, "
            f"I would sooner be on your radar. Connecting.")


def _message(profile, company, contact) -> str:
    role = _f(profile, "role", "your target role")
    diff = _f(profile, "differentiator", "the one thing you did")
    where = _f(profile, "location_pref", "where you can work")
    name = company.get("name", "your firm")
    tier = company.get("tier") or TIER_REGIONAL

    if tier == TIER_MEGA:
        # You are one of thousands on their list. The ask is to be findable in
        # their system, not to be championed by this one person.
        return (
            f"Hi {_first_name(contact)}, I am a {role} with "
            f"{_f(profile, 'years', 'N')} years — {diff}. I have registered with {name} and "
            f"set alerts. Rather than take your time now: could you point me at whoever "
            f"handles {role} placements, or confirm my profile "
            f"is tagged for them? {where}, available {_f(profile, 'availability', 'when')}."
        )
    if tier == TIER_CONSULTING:
        # Not an agency. They hire for themselves, so this is an application.
        return (
            f"Hi {_first_name(contact)}, I am applying to {name} directly rather than "
            f"through an agency. {role}, {_f(profile, 'years', 'N')} years — {diff}. I have "
            f"applied through your careers site; this is the short version in case it helps "
            f"it surface. Do you have 10 minutes this week to tell me whether that profile "
            f"is a fit for what your teams are staffing? {where}."
        )
    if tier == TIER_SPECIALIST:
        return (
            # The role, never the sheet's category. With the category this read
            # "you place Finance/Accounting/IT/HR Staffing & Consulting people,
            # which is exactly what I am": false, and it was the first line.
            f"Hi {_first_name(contact)}, {name} places people in my field, so I am writing "
            f"to you first. {role}, {_f(profile, 'years', 'N')} years — {diff}. "
            f"{where}, available {_f(profile, 'availability', 'when')}, "
            f"{_f(profile, 'rate', 'your rate')} contract or "
            f"{_f(profile, 'salary', 'your salary')} permanent. Do you have 10 minutes this "
            f"week to see whether I fit anything you are working on?"
        )
    return (
        f"Hi {_first_name(contact)}, I am a {role} with {_f(profile, 'years', 'N')} years — "
        f"{diff}. I am approaching a small number of firms rather than applying everywhere, "
        f"and {name} is one of them. {where}, "
        f"available {_f(profile, 'availability', 'when')}. Do you have 10 minutes this week?"
    )


def _follow_up(profile, company, contact) -> str:
    return (
        f"Hi {_first_name(contact)}, following up once on my note about "
        f"{_f(profile, 'role', 'your target role')} work — I know the inbox. If nothing fits "
        f"right now that is genuinely fine; I will stop here rather than keep checking in. "
        f"If something opens up, "
        f"I am available {_f(profile, 'availability', 'when')}."
    )


def subject(profile: dict[str, Any], company: dict[str, Any]) -> str:
    """An email's subject line: who you are and why this firm, in one glance.
    The role and the years, because a recruiter sorts an inbox by them."""
    return (f"{_f(profile, 'role', 'your target role')}, {_f(profile, 'years', 'N')} years, "
            f"available {_f(profile, 'availability', 'when')}")


# The email is the first message with a subject line. One body, two ways to
# send it: 497 of the 503 recruiters on file have an address and 6 a profile.
def _keep_warm(profile, company, contact) -> str:
    # Three sentences and no ask that needs an answer: it is a reminder that
    # you exist, to someone who has already written to you once.
    return (
        f"Hi {_first_name(contact)}, it has been a while since we last spoke. "
        f"I am still looking for {_f(profile, 'role', 'your target role')} work, "
        f"available {_f(profile, 'availability', 'when')}. "
        f"If something fits, I would be glad to hear about it."
    )


DRAFTS = {"email": _message, "connect": _connect, "message": _message,
          "follow_up": _follow_up, "keep_warm": _keep_warm}

# Fields each draft actually reads, so "what is missing" is about the draft in
# front of you rather than the whole profile.
USES = {
    "connect": ("role", "years", "differentiator"),
    "message": ("role", "years", "differentiator", "location_pref", "availability",
                "rate", "salary"),
    "email": ("role", "years", "differentiator", "location_pref", "availability",
              "rate", "salary"),
    "follow_up": ("role", "availability"),
    "keep_warm": ("role", "availability"),
}

WHY = {
    "email": [
        "Use this when you have their address. Put the subject line in the subject, "
        "not in the body.",
        "One screen, no attachment on the first note unless they ask: an unknown "
        "attachment is what a filter holds back.",
        "Cut it before you send it. Under 70 words survives a skim; over it does not.",
    ],
    "connect": [
        "Send the request with no note if you can — plain requests are accepted far "
        "more often. Use this text only where a note is required, or where the firm "
        "is big enough that context helps you get through.",
        f"Keep it inside {NOTE_SWEET_SPOT[0]}-{NOTE_SWEET_SPOT[1]} characters; "
        f"LinkedIn's ceiling is {NOTE_LIMIT}.",
    ],
    "message": [
        "Send this after they accept, not with the request — that is where the note "
        "actually pays off.",
        "Tuesday to Thursday, 8-10am in their time zone, is when recruiters are most "
        "responsive.",
        "Cut it before you send it. Under 70 words survives a skim; over it does not.",
    ],
    "keep_warm": [
        "For someone who answered you once. One note, no question they must answer.",
        "The app adds this again only after another long silence, and you can switch "
        "it off for one recruiter in their record.",
    ],
    "follow_up": [
        f"This is the only chase. It is due {FOLLOW_UP_DAYS} days after the outreach and "
        "there is no second one — the tool will not queue another.",
        "Saying you will stop is not weakness; it is the line between persistent and "
        "the thing that gets you muted.",
    ],
}

TIER_ASK = {
    TIER_SPECIALIST: "They place your field. Ask for a call — this is the one worth a pitch.",
    TIER_MEGA: "You are one of thousands on their list. Ask to be routed and tagged, not "
               "championed. Register, set alerts, do not chase.",
    TIER_REGIONAL: "A relationship play. Short, specific, no pressure — you want to be "
                   "remembered in six weeks.",
    TIER_CONSULTING: "Not an agency: they are the employer. Apply on their site first, and "
                     "do not pitch them like a recruiter.",
}


def draft(kind: str, profile: dict[str, Any], company: dict[str, Any],
          contact: dict[str, Any] | None = None) -> dict[str, Any]:
    """One draft, what it left blank, and why it reads the way it does."""
    if kind not in DRAFTS:
        raise ValueError(f"kind must be one of {list(KINDS)}")
    text = " ".join(DRAFTS[kind](profile, company, contact).split())
    tier = company.get("tier") or TIER_REGIONAL
    lo, hi = NOTE_SWEET_SPOT
    return {
        "kind": kind,
        "subject": subject(profile, company) if kind == "email" else None,
        "text": text,
        "chars": len(text),
        "words": len(text.split()),
        "limit": NOTE_LIMIT if kind == "connect" else None,
        # A long differentiator can still push it out of the band, so the count
        # is reported rather than the text truncated — the sentence you cut is
        # yours to choose.
        "sweet_spot": None if kind != "connect" else (lo <= len(text) <= hi),
        # named, never guessed — a draft that invents your rate is worse than none
        "missing": _missing(profile, *USES[kind]),
        "why": WHY[kind],
        "tier_note": TIER_ASK.get(tier, ""),
    }


def demo() -> None:
    """Runnable check: the drafts stay inside their limits and never invent a fact."""
    empty: dict[str, Any] = {}
    full = {"role": "Senior ML Engineer", "years": "6",
            "differentiator": "shipped RAG search over 700k docs",
            "location_pref": "Chicago or remote (US)", "availability": "two weeks from offer",
            "rate": "$80/hr W2", "salary": "$160k"}
    company = {"name": "Motion Recruitment", "category": "IT Staffing", "tier": TIER_SPECIALIST}

    d = draft("connect", empty, company, None)
    assert "[your target role]" in d["text"], "a blank field must be visible, not invented"
    assert "role" in d["missing"] and "years" in d["missing"]

    e = draft("email", full, company, {"name": "Dana Lee"})
    assert e["subject"] == "Senior ML Engineer, 6 years, available two weeks from offer"
    assert e["text"] == draft("message", full, company, {"name": "Dana Lee"})["text"]
    assert draft("message", full, company, None)["subject"] is None

    d = draft("connect", full, company, {"name": "Dana Lee"})
    assert d["missing"] == [] and d["chars"] <= NOTE_LIMIT
    assert d["text"].startswith("Hi Dana ")

    # a consulting firm hires for itself; calling it a placer is the tell that
    # you did not look at what it is
    consulting = draft("connect", full, {**company, "tier": TIER_CONSULTING}, None)
    assert "on your radar" not in consulting["text"]

    # the spreadsheet's longest real category used to push the note out of the
    # band the note's own guidance prints
    wordy = {**company, "category": "Finance/Accounting/IT/HR Staffing & Consulting"}
    for tier in (TIER_SPECIALIST, TIER_MEGA, TIER_REGIONAL, TIER_CONSULTING):
        for kind in KINDS:
            for firm in (company, wordy):
                m = draft(kind, full, {**firm, "tier": tier}, {"name": "Dana Lee"})
                assert m["missing"] == [] and "[" not in m["text"], (tier, kind)
                assert m["words"] <= 90, (tier, kind, m["words"])
                # the sheet's category is a filing label, not a sentence
                assert "Staffing" not in m["text"].replace(firm["name"], ""), (tier, kind)
                if kind == "connect":
                    assert m["chars"] <= NOTE_LIMIT, (tier, m["chars"])
                    assert m["sweet_spot"], (tier, m["chars"])
    print("outreach drafts OK")


if __name__ == "__main__":
    demo()
