"""What KIND of thing was pasted, and what it holds.

`paste.py` reads one person. This reads everything else the Paste screen is
handed, and says which reader applies:

  people    several people at once: "Name <address>" lines, a copied To: field
  firms     several firms at once: a name on each line, with a job-board link or not
  job_post  a job description
  other     one person's profile or signature (`paste.py`), or a reply or an
            invitation, which the route tells apart because that needs the database

Owns: the choice between the first three, and their parsing.
Does not own: one person (`paste.py`), a reply's next step (`replyread.py`), a
job post's keywords (`ats.py`), or anything that needs to know who is already
on file (`routes/paste.py`).

No network import, like `paste.py`: it reads text you pasted and fetches
nothing. A job-board link in the text is taken apart, never opened.

Each kind is decided by what the text literally holds, in a fixed order, and
`why` says which rule fired, so a wrong guess can be seen and overridden.
"""

from __future__ import annotations

import re
from typing import Any

from . import ats
from .paste import EMAIL_RE, URL_RE
from .postings import board_from_url

KINDS = ("people", "firms", "job_post", "other")
MAX_ROWS = 200          # a paste past this is an export; the CRM import reads those

# Words that mark a job description. Two of them, in a text long enough to be
# one, is the rule: one alone also turns up in a recruiter's short note.
JOB_WORDS = ("responsibilities", "requirements", "qualifications", "you will",
             "we are looking", "what you'll do", "what you will do", "about the role",
             "years of experience", "experience with", "nice to have", "must have")
JOB_MIN_CHARS = 400
NAME_ADDR_RE = re.compile(r"([^<>\n,;]*)<\s*(" + EMAIL_RE.pattern + r")\s*>", re.IGNORECASE)
SPLIT_RE = re.compile(r"\t|\s+\|\s+|\s+-\s+|,\s*(?=https?://)|\s+(?=https?://)")


def _lines(text: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def people(text: str) -> list[dict[str, str]]:
    """Each address in the text, once, with the name written beside it.

    A name is taken only from where it is written: before `<address>`, or the
    rest of the line the address is on. It is never made from the address:
    "jsmith@" is not a name, and greeting someone as Jsmith is worse than
    being asked to type it.
    """
    out: dict[str, dict[str, str]] = {}
    for m in NAME_ADDR_RE.finditer(text):
        out.setdefault(m.group(2).lower(), {
            "name": m.group(1).strip().strip("\"'").strip(), "email": m.group(2).lower(),
            "line": m.group(0).strip()[:160]})
    for ln in _lines(text):
        for addr in EMAIL_RE.findall(ln):
            if addr.lower() in out:
                continue
            rest = re.sub(r"[\s,;|\-:<>()\"']+", " ", ln.replace(addr, " ")).strip()
            # The rest of the line is a name only when it looks like one.
            name = rest if re.fullmatch(r"[A-Za-z.'\- ]{2,60}", rest) and " " in rest else ""
            out[addr.lower()] = {"name": name, "email": addr.lower(), "line": ln[:160]}
    return list(out.values())[:MAX_ROWS]


def firms(text: str) -> list[dict[str, str]]:
    """Each line as a firm: its name, and a job board if the line holds a link to one.

    The board comes from a link that is literally in the line, taken apart by
    `postings.board_from_url`. A line that is only a link names no firm, and no
    name is made from the link: it is returned with an empty name for you to fill.
    """
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for ln in _lines(text):
        url = next(iter(URL_RE.findall(ln)), "")
        name = SPLIT_RE.split(ln.replace(url, " ").strip() if url else ln)[0]
        name = " ".join(name.strip(" \t,;|-").split())
        kind, slug = board_from_url(url) if url else ("", "")
        key = (name.lower(), url.lower())
        if key in seen or not (name or url):
            continue
        seen.add(key)
        out.append({"name": name, "url": url, "board_type": kind, "board_slug": slug,
                    "line": ln[:160]})
    return out[:MAX_ROWS]


def job_post(text: str) -> dict[str, Any]:
    """A job description's title, the facts it states, and the skills it names."""
    lines = _lines(text)
    title = next((ln for ln in lines if len(ln) <= 120), "")
    company = next((ln.split(":", 1)[1].strip() for ln in lines
                    if re.match(r"(?i)(company|client|employer)\s*:", ln)), "")
    skills = [k["word"] for k in ats.keywords(text) if k["kind"] == "skill"]
    return {"title": title, "company": company, "facts": ats.facts(text),
            "skills": skills[:30], "skills_n": len(skills), "chars": len(text)}


def classify(text: str) -> tuple[str, str]:
    """(kind, why). The order is the rule: the first test that holds wins."""
    lines = _lines(text)
    addresses = {a.lower() for a in EMAIL_RE.findall(text)}
    if len(addresses) >= 3 or (len(addresses) >= 2 and len(NAME_ADDR_RE.findall(text)) >= 2):
        return "people", f"{len(addresses)} different addresses"
    low = text.lower()
    hits = [w for w in JOB_WORDS if w in low]
    if len(text) >= JOB_MIN_CHARS and len(hits) >= 2:
        return "job_post", f"it is long and says \"{hits[0]}\" and \"{hits[1]}\""
    # A list of firms: several short lines, no address, no sentence. A signature
    # is also short lines, so a phone number or a sign-off rules this out.
    short = all(len(ln) <= 110 and not ln.endswith(".") for ln in lines)
    signs = re.search(
        r"(?i)\b(regards|thanks|sincerely|cheers)\b|\(\d{3}\)|\d{3}[-.]\d{3}[-.]\d{4}", text)
    if len(lines) >= 2 and short and not addresses and not signs:
        with_board = sum(1 for ln in lines
                         if board_from_url(next(iter(URL_RE.findall(ln)), ""))[0])
        if with_board or all(len(ln.split()) <= 6 for ln in lines):
            return "firms", f"{len(lines)} short lines" + (
                f", {with_board} with a job-board link" if with_board else "")
    return "other", "one person, or a message"


def _demo() -> None:
    to_field = "Dana Lee <dana@acme.test>, \"Roe, Sam\" <sam@beta.test>; x@cora.test"
    assert classify(to_field)[0] == "people"
    got = people(to_field)
    assert [(p["name"], p["email"]) for p in got] == [
        ("Dana Lee", "dana@acme.test"), ("Sam", "sam@beta.test"), ("", "x@cora.test")], got
    listed = people("Ann Poe  ann@acme.test\njsmith@beta.test\nBob Ray - bob@cora.test")
    assert [(p["name"], p["email"]) for p in listed] == [
        ("Ann Poe", "ann@acme.test"), ("", "jsmith@beta.test"), ("Bob Ray", "bob@cora.test")]

    block = ("Acme Staffing\nBeta Recruiting | https://boards.greenhouse.io/betarec\n"
             "https://jobs.lever.co/cora")
    assert classify(block)[0] == "firms", classify(block)
    f = firms(block)
    assert [(x["name"], x["board_type"], x["board_slug"]) for x in f] == [
        ("Acme Staffing", "", ""), ("Beta Recruiting", "greenhouse", "betarec"),
        ("", "lever", "cora")], f                      # a bare link names no firm

    sig = ("Thanks & Regards,\nDana Lee\nSenior Technical Recruiter | Motion Recruitment Inc.\n"
           "(312) 555-0144")
    assert classify(sig)[0] == "other"                  # a signature is not a list of firms
    assert classify("Acme Staffing\nBeta Recruiting\nCora Partners")[0] == "firms"
    assert classify("Hi, can we talk Tuesday about the role?")[0] == "other"

    post = ("Senior ML Engineer\nCompany: Globex\nRate: $80/hr on W2, hybrid.\n"
            "Responsibilities: build data pipelines in Python and Spark. " + "x " * 150
            + "\nRequirements: PyTorch, SQL, 5 years of experience with AWS.")
    assert classify(post)[0] == "job_post"
    j = job_post(post)
    assert (j["title"], j["company"]) == ("Senior ML Engineer", "Globex")
    assert "Python" in j["skills"] and {x["label"] for x in j["facts"]} >= {"Hourly rate", "Terms"}
    assert classify(post) == classify(post)             # the same text, the same answer
    print("pastekinds self-check ok")


if __name__ == "__main__":
    _demo()
