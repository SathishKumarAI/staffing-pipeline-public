"""Reading [serai](https://github.com/useserai/serai)'s local output into companies.

A bridge, not a merge. serai answers *which companies should I look at*; this
repo answers *how do I work the list I have*. You run serai separately, and this
reads what it left on disk — nothing here calls an LLM, a search API or Notion.

**The format is taken from serai's own source, not guessed** (`company_registry.py`
and `company_discovery.py`, read 2026-08-20). It writes two files beside itself:

| File | Shape | Holds |
|---|---|---|
| `active_companies.json` | JSON **list** | Firms it keeps monitoring — its picks |
| `discovered_companies.json` | JSON **dict** | Raw candidates, mostly unreviewed |

Both are accepted, because handing this the wrong one would otherwise be a
crash or a silent no-op, and they differ by four lines of parsing. Each row
records which file it came from, so "serai is monitoring this" and "serai
turned this up and has not looked at it yet" never read the same.

What this refuses to do:

- **Invent a name.** A record with no `company_name` gets its slug turned into
  words, and the slug is kept in the notes so you can see what it was.
- **Guess a board.** `source` + `board_token` is a board serai read off a real
  posting, so it is carried across for the four boards `postings.py` can fetch.
  Workable and Workday are recorded in the notes and left unconfigured — this
  repo has no fetcher for them, and a board_type it cannot fetch would read as
  "nothing open".
- **Touch your triage.** A company you already have keeps its tier, priority,
  status and notes; the only thing an import may fill in is a board it did not
  have. See `db.add_discovered_company`.
"""

from __future__ import annotations

import json
from pathlib import Path

from .postings import BOARDS, board_from_url

# serai's vocabulary. The first four are boards `postings.py` can actually
# fetch; the last two it cannot, and are kept as a note rather than a setting.
SOURCES = ("greenhouse", "ashby", "lever", "smartrecruiters", "workable", "workday")


def _name_from(record: dict) -> str:
    """`company_name` if serai had one, else the slug turned back into words."""
    named = (record.get("company_name") or "").strip()
    if named:
        return named
    slug = (record.get("company_slug") or "").strip()
    return " ".join(w.capitalize() for w in slug.replace("_", "-").split("-") if w)


def _board(record: dict) -> tuple[str, str]:
    """The board this firm posts on, only where we can fetch it."""
    source = (record.get("source") or "").strip().lower()
    token = (record.get("board_token") or "").strip()
    if source in BOARDS and token:
        return source, token
    # A board_url is the same fact written differently; the shared parser decides,
    # so there is one definition of what a board URL is.
    kind, slug = board_from_url(record.get("board_url") or "")
    return (kind, slug) if kind else ("", "")


def _company(record: dict, origin: str) -> dict | None:
    name = _name_from(record)
    source = (record.get("source") or "").strip().lower()
    if not name or source not in SOURCES:
        return None
    if record.get("enabled") is False:
        return None                       # serai switched it off; respect that
    board_type, board_slug = _board(record)
    note = [f"discovered by serai ({origin})"]
    if record.get("discovered_at"):
        note.append(str(record["discovered_at"])[:10])
    if source not in BOARDS:
        note.append(f"posts on {source}, which this tool cannot fetch")
    if record.get("board_url"):
        note.append(str(record["board_url"]))
    slug = (record.get("company_slug") or "").strip()
    if slug and slug.lower() != name.lower():
        note.append(f"slug {slug}")
    return {"name": name, "board_type": board_type, "board_slug": board_slug,
            "notes": " · ".join(note), "source": source}


def read_companies(path: Path | str) -> list[dict]:
    """Companies from either serai file. Raises on anything that is not one.

    Refusing an unrecognised file matters more than it looks: silently reading
    zero companies out of the wrong JSON would report a clean run that imported
    nothing, which is the failure this repo keeps designing against.
    """
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        records, origin = data, "active_companies.json — its picks"
    elif isinstance(data, dict):
        records = list(data.values())
        origin = "discovered_companies.json — candidates, not yet reviewed"
    else:
        raise ValueError(f"{path.name} is neither serai file: expected a JSON list or object")
    if records and not any(isinstance(r, dict) and r.get("source") for r in records):
        raise ValueError(f"{path.name} has no serai records in it — every entry lacks `source`")
    out = []
    seen: set[str] = set()
    for record in records:
        if not isinstance(record, dict):
            continue
        c = _company(record, origin)
        if c and c["name"].lower() not in seen:
            seen.add(c["name"].lower())
            out.append(c)
    return out


def demo() -> None:
    """Runnable check against records shaped exactly like serai's own writer."""
    assert _name_from({"company_slug": "acme-staffing"}) == "Acme Staffing"
    assert _name_from({"company_slug": "x", "company_name": "Acme Ltd"}) == "Acme Ltd"

    ok = _company({"company_slug": "acme", "source": "greenhouse", "board_token": "acmeco",
                   "enabled": True, "discovered_at": "2026-08-01T10:00:00+00:00"}, "test")
    assert (ok["name"], ok["board_type"], ok["board_slug"]) == ("Acme", "greenhouse", "acmeco")
    assert "2026-08-01" in ok["notes"]

    # a board this tool cannot fetch must not be stored as one
    wd = _company({"company_slug": "beta", "source": "workday", "workday_host": "beta",
                   "workday_site": "careers"}, "test")
    assert wd["board_type"] == "" and "cannot fetch" in wd["notes"]

    off = {"company_slug": "gamma", "source": "greenhouse", "enabled": False}
    assert _company(off, "t") is None
    assert _company({"company_slug": "delta", "source": "notaboard"}, "t") is None
    print("serai reader OK")


if __name__ == "__main__":
    demo()
