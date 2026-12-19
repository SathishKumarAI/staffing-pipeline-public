"""Turn text you pasted into a recruiter, a firm and a role.

You already have the page open — a LinkedIn profile, an email signature, a job
post. This reads what you pasted and nothing else. It makes no request, so it
cannot fetch a profile, iterate a search, or run over a list; that is the line
`CLAUDE.md` draws and the reason this file has no network import at all.

Ported from `dice-outreach-email-platform/v4/backend/services/extraction.py`,
which is that repo's declared single source of truth for extraction and had the
patterns already proved against real mail. Adapted rather than copied:

- **Every field carries the line it came from.** Same rule as the CRM import:
  a value you cannot trace is a value you cannot correct, and the panel shows
  the evidence beside the guess so you can see it is wrong before you file it.
- **A company is never inferred from a consumer mailbox.** `dana@gmail.com`
  says where she reads mail, not who she works for.
- **A profile URL goes through `contacts.profile_url()`**, so a search URL or a
  company page becomes `''` rather than becoming somebody's identity — the
  2026-08-18 bug, which does not get to come back through a new door.
- **Nothing is written.** The route hands this back for you to look at; filing
  goes through `POST /api/contacts` like every other door into that table.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .contacts import profile_url

# --- patterns ---------------------------------------------------------------

EMAIL_RE = re.compile(
    r"(?<![a-zA-Z0-9._%+\-])"
    r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9\-]+(?:\.[a-zA-Z0-9\-]+)*\.[a-zA-Z]{2,20}"
    r"(?![a-zA-Z0-9])",
    re.IGNORECASE,
)

# Addresses that reach a system or a team, not the person in front of you.
NOT_A_PERSON_RE = re.compile(
    r"noreply|no[-_]reply|donotreply|do[-_]not[-_]reply"
    r"|^(support|info|admin|help|abuse|postmaster|mailer-daemon|notification|"
    r"alert|system|bot|automation|submissions|jobs|careers|apply)@"
    r"|@(example|test|localhost|mailinator|guerrillamail|tempmail)\.",
    re.IGNORECASE,
)

PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?1[\s.\-]?)?\(?(\d{3})\)?[\s.\-]?(\d{3})[\s.\-]?(\d{4})"
    r"(?:\s*(?:ext|x|extension)\.?\s*(\d{1,6}))?(?!\d)",
    re.IGNORECASE,
)

LINKEDIN_RE = re.compile(
    r"(?:https?://)?(?:www\.)?linkedin\.com/in/[a-zA-Z0-9\-_%]+", re.IGNORECASE)

# A booking link the person published. This is the only honest version of
# "their calendar": you cannot read somebody else's, and this app will not
# pretend to.
SCHEDULING_RE = re.compile(
    r"https?://[^\s)\]>\"']*(?:calendly\.com|cal\.com|savvycal\.com|youcanbook\.me|"
    r"meetings?\.hubspot\.com|acuityscheduling\.com|chilipiper\.com|"
    r"calendar\.app\.google)[^\s)\]>\"']*",
    re.IGNORECASE,
)

URL_RE = re.compile(r"https?://[^\s)\]>\"']+")
CITY_STATE_RE = re.compile(
    r"\b([A-Z][a-zA-Z.\-]+(?:\s+[A-Z][a-zA-Z.\-]+){0,2}),\s*([A-Z]{2})\b")

SEPARATOR_RE = re.compile(r"^\s*(?:-{2,}|_{2,}|={2,}|\*{2,}|~{2,})\s*$")
QUOTED_REPLY_RE = re.compile(
    r"^(?:on\s+.+\s+wrote:|from\s*:|sent\s*:|to\s*:|cc\s*:|subject\s*:|date\s*:"
    r"|-{4,}\s*(?:original|forwarded) message\s*-{4,})",
    re.IGNORECASE | re.MULTILINE,
)

SIGNOFFS = frozenset([
    "thanks", "thank you", "thx", "regards", "best regards", "kind regards",
    "warm regards", "with regards", "sincerely", "best", "best wishes",
    "cheers", "respectfully", "cordially", "yours truly", "take care",
    "thanks and regards", "thanks & regards", "many thanks", "looking forward",
])

# A tuple, not a set: this is scanned, and set order is randomised per
# process. See _title for the bug that cost.
TITLE_WORDS = (
    "recruiter", "recruiting", "recruitment", "sourcer", "talent acquisition",
    "talent partner", "staffing", "hiring manager", "hr", "human resources",
    "director", "vp", "vice president", "president", "manager", "supervisor",
    "lead", "engineer", "developer", "architect", "analyst", "ceo", "cto",
    "coo", "cfo", "founder", "co-founder", "owner", "partner", "consultant",
    "specialist", "coordinator", "associate", "account executive",
    "account manager", "principal", "head of",
)

COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:inc\.?|incorporated|corp\.?|corporation|ltd\.?|limited|llc|llp|lp|"
    r"plc|gmbh|solutions|technologies|systems|services|consulting|group|"
    r"associates|partners|ventures|holdings|enterprises|global|international|"
    r"staffing|labs|agency|software|technology)\b",
    re.IGNORECASE,
)

# Where mail is read, not who somebody works for.
FREE_MAIL = frozenset([
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com",
    "aol.com", "icloud.com", "protonmail.com", "proton.me", "mail.com",
    "zoho.com", "ymail.com", "comcast.net", "verizon.net", "att.net",
    "me.com", "msn.com", "googlemail.com", "rediffmail.com",
])

NAME_RE = re.compile(r"^[A-Z][a-zA-Z.'\-]+(?:\s+[A-Z][a-zA-Z.'\-]+){1,3}$")
HONORIFICS = frozenset(["mr", "mrs", "ms", "miss", "dr", "prof", "sir"])

# Lines a LinkedIn copy-paste always carries and that mean nothing here.
UI_NOISE = frozenset([
    "connect", "message", "follow", "following", "more", "pending",
    "1st", "2nd", "3rd", "see more", "show all", "view profile",
    "mutual connection", "mutual connections", "open to work", "premium",
])


def _clean(text: str) -> list[str]:
    """Lines worth reading: quoted replies and interface chrome removed."""
    text = unicodedata.normalize("NFKC", text or "").replace("\xa0", " ")
    cut = QUOTED_REPLY_RE.search(text)
    if cut:
        # Everything after "On … wrote:" is the message you are replying to.
        # Its signature belongs to you, not to them.
        text = text[:cut.start()]
    out = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if not line or SEPARATOR_RE.match(line):
            continue
        if line.casefold().strip(" ·•|") in UI_NOISE:
            continue
        out.append(line)
    return out


def _line_with(lines: list[str], needle: str) -> str:
    for line in lines:
        if needle and needle.lower() in line.lower():
            return line
    return ""


def _is_signoff(line: str) -> bool:
    return line.casefold().strip(" ,.!:") in SIGNOFFS


def _emails(lines: list[str]) -> list[str]:
    seen: list[str] = []
    for line in lines:
        for m in EMAIL_RE.finditer(line):
            e = m.group(0).lower().strip(".,;:")
            if e not in seen and not NOT_A_PERSON_RE.search(e):
                seen.append(e)
    return seen


def _phones(lines: list[str]) -> list[str]:
    seen: list[str] = []
    for line in lines:
        for m in PHONE_RE.finditer(line):
            area, mid, last, ext = m.groups()
            # A year or a ZIP is not a phone number; requiring all ten digits
            # in the right shape is what keeps "2026 08 18" out.
            num = f"({area}) {mid}-{last}" + (f" ext {ext}" if ext else "")
            if num not in seen:
                seen.append(num)
    return seen


def _name(lines: list[str], emails: list[str]) -> tuple[str, str]:
    """A name, and the line it came from.

    Looks where a name actually sits: the line before a sign-off, the first
    plausible line of the block, or the local part of an address shaped
    `first.last@`. Returns '' rather than a guess — a wrong name in a greeting
    is worse than none, because you will send it.
    """
    for i, line in enumerate(lines):
        if _is_signoff(line) and i + 1 < len(lines):
            cand = _strip_honorific(lines[i + 1].split("|")[0].split(",")[0].strip())
            if NAME_RE.match(cand):
                return cand, lines[i + 1]
    for line in lines[:6]:
        cand = _strip_honorific(line.split("|")[0].split(",")[0].strip())
        if NAME_RE.match(cand) and not COMPANY_SUFFIX_RE.search(cand):
            return cand, line
    for e in emails:
        local = e.split("@")[0]
        if "." in local:
            parts = [p for p in re.split(r"[._\-]", local) if p.isalpha() and len(p) > 1]
            if len(parts) >= 2:
                return " ".join(p.capitalize() for p in parts[:2]), e
    return "", ""


def _strip_honorific(s: str) -> str:
    words = s.split()
    if words and words[0].casefold().strip(".") in HONORIFICS:
        words = words[1:]
    return " ".join(words)


def _title(lines: list[str], name: str) -> tuple[str, str]:
    """The job title, scanning segments left to right.

    Scanning **segments** rather than keywords is what makes this
    deterministic, and that is not a nicety. The first version looped over
    `TITLE_WORDS` and returned the first segment containing whichever word came
    up first — but `TITLE_WORDS` was a set, and Python randomises string
    hashing per process, so set order changes between runs. On
    "Senior Technical Recruiter | Motion Recruitment Inc." both "recruiter" and
    "recruitment" match, and the same pasted signature produced the title on
    one run and the company on the next. A parser that answers differently
    twice is worse than one that answers badly once: you cannot tell which
    answer to trust.

    A headline reads "Name | Title | Firm", so the leftmost segment that names
    a role is the title.
    """
    for line in lines:
        if name and name.casefold() in line.casefold() and "|" not in line:
            continue
        segments = [s.strip() for s in re.split(r"[|•·]", line) if s.strip()]
        for seg in segments:
            low = seg.casefold()
            if len(seg) <= 80 and any(w in low for w in TITLE_WORDS):
                # A firm is not a title even when its name contains "staffing".
                if COMPANY_SUFFIX_RE.search(seg) and len(segments) > 1:
                    continue
                return seg, line
    return "", ""


def _company(lines: list[str], emails: list[str], title_line: str) -> tuple[str, str]:
    """The firm, from what was written — never from a consumer mailbox."""
    for line in lines:
        for seg in [s.strip() for s in re.split(r"[|•·]", line)]:
            if COMPANY_SUFFIX_RE.search(seg) and 2 < len(seg) <= 70:
                return seg, line
    if title_line and "|" in title_line:
        segs = [s.strip() for s in title_line.split("|") if s.strip()]
        if len(segs) >= 3:
            return segs[-1], title_line
    for e in emails:
        domain = e.rsplit("@", 1)[1]
        if domain in FREE_MAIL:
            continue        # where they read mail, not who they work for
        label = domain.rsplit(".", 2)[0] if domain.count(".") > 1 else domain.split(".")[0]
        return re.sub(r"[-_]+", " ", label).title(), e
    return "", ""


def parse(text: str) -> dict[str, Any]:
    """Everything the text says, with the line each field came from.

    Returns `fields`, `evidence` (field -> the line it was read from), `found`
    and `missing`, and `notes` for anything the reader should weigh. No value
    is asserted that is not literally present, except a company derived from a
    non-consumer mail domain, which is labelled as derived.
    """
    lines = _clean(text)
    if not lines:
        return {"fields": {}, "evidence": {}, "found": [], "missing": [],
                "notes": ["Nothing readable in what was pasted."]}

    emails = _emails(lines)
    phones = _phones(lines)
    name, name_line = _name(lines, emails)
    title, title_line = _title(lines, name)
    company, company_line = _company(lines, emails, title_line)

    linkedin_raw = next((m.group(0) for line in lines
                         for m in [LINKEDIN_RE.search(line)] if m), "")
    linkedin = profile_url(linkedin_raw)
    booking = next((m.group(0) for line in lines
                    for m in [SCHEDULING_RE.search(line)] if m), "")
    city = next((f"{m.group(1)}, {m.group(2)}" for line in lines
                 for m in [CITY_STATE_RE.search(line)] if m), "")
    sites = [u for line in lines for u in URL_RE.findall(line)
             if "linkedin.com" not in u.lower() and u != booking]

    fields = {
        "name": name, "title": title, "company": company,
        "email": emails[0] if emails else "",
        "phone": phones[0] if phones else "",
        "profile_url": linkedin, "scheduling_link": booking, "location": city,
    }
    evidence = {
        "name": name_line, "title": title_line, "company": company_line,
        "email": _line_with(lines, fields["email"]),
        "phone": _line_with(lines, phones[0] if phones else ""),
        "profile_url": _line_with(lines, linkedin_raw),
        "scheduling_link": _line_with(lines, booking),
        "location": _line_with(lines, city),
    }

    notes: list[str] = []
    if len(emails) > 1:
        notes.append("More than one address here: " + ", ".join(emails[1:4])
                     + ". The first is offered; change it if it is the wrong one.")
    if len(phones) > 1:
        notes.append("More than one number: " + ", ".join(phones[1:4]) + ".")
    if company and company_line in emails:
        notes.append(f"“{company}” was derived from the mail domain, not stated "
                     f"in the text. Check it before you use it in a greeting.")
    if linkedin_raw and not linkedin:
        notes.append("That LinkedIn URL does not identify one person — a search "
                     "or company page — so it was not kept as an identity.")
    if not name:
        notes.append("No name found. A contact needs one, so this cannot be "
                     "filed until you type it.")
    if sites:
        notes.append("Links in the text: " + ", ".join(sites[:3]))

    found = [k for k, v in fields.items() if v]
    return {"fields": fields, "evidence": evidence, "found": found,
            "missing": [k for k, v in fields.items() if not v],
            "notes": notes, "lines_read": len(lines)}


def _demo() -> None:
    """Runnable check: `python -m staffing.paste`.

    The cases are the shapes this actually meets — a mail signature, a LinkedIn
    headline, and a reply whose quoted half must not be read.
    """
    sig = parse(
        "Thanks & Regards,\n"
        "Dana Lee\n"
        "Senior Technical Recruiter | Motion Recruitment Inc.\n"
        "dana.lee@motionrecruitment.com | (312) 555-0144 ext 12\n"
        "Chicago, IL\n"
        "https://calendly.com/dana-lee/30min\n"
        "www.linkedin.com/in/dana-lee\n")
    assert sig["fields"]["name"] == "Dana Lee", sig["fields"]
    assert sig["fields"]["email"] == "dana.lee@motionrecruitment.com"
    assert sig["fields"]["phone"] == "(312) 555-0144 ext 12"
    assert "Recruiter" in sig["fields"]["title"]
    assert "Motion Recruitment" in sig["fields"]["company"]
    assert sig["fields"]["profile_url"] == "https://www.linkedin.com/in/dana-lee"
    assert sig["fields"]["scheduling_link"].startswith("https://calendly.com/")
    assert sig["fields"]["location"] == "Chicago, IL"

    # A reply: the quoted half is somebody else's signature and must not win.
    reply = parse(
        "Sure, happy to chat.\n"
        "Sam Ortiz\n"
        "Talent Partner | Brooksource\n"
        "sam@brooksource.com\n"
        "\n"
        "On Tue, Dana Lee <dana@motionrecruitment.com> wrote:\n"
        "> Hi Sam\n"
        "> Dana Lee\n"
        "> dana@motionrecruitment.com\n")
    assert reply["fields"]["email"] == "sam@brooksource.com", reply["fields"]
    assert reply["fields"]["name"] == "Sam Ortiz"

    # A search URL is not an identity, and a role address is not a person.
    junk = parse("Careers Team\ncareers@acme.com\n"
                 "https://www.linkedin.com/search/results/people/?keywords=x\n")
    assert junk["fields"]["email"] == ""
    assert junk["fields"]["profile_url"] == ""

    # A consumer mailbox says nothing about an employer.
    free = parse("Priya Raman\nRecruiter\npriya.raman@gmail.com\n")
    assert free["fields"]["company"] == "", free["fields"]
    assert free["fields"]["name"] == "Priya Raman"

    # The same text must give the same answer in every process. Set iteration
    # order is randomised per run, and scanning one lost this exact case.
    again = parse("Thanks & Regards,\nDana Lee\n"
                  "Senior Technical Recruiter | Motion Recruitment Inc.\n")
    assert again["fields"]["title"] == "Senior Technical Recruiter", again["fields"]
    assert again["fields"]["company"] == "Motion Recruitment Inc.", again["fields"]

    print("paste parser OK")


if __name__ == "__main__":
    _demo()
