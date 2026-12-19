"""Log sent and received mail from a mailbox export into the pipeline's history.

So that a touch does not have to be typed in. For each message between you and
a recruiter who is on file, it writes one history row on the day of the
message: `in` when they wrote, `out` when you did.

    python scripts/mail_log.py --me you@example.com --report  PATH   # writes nothing
    python scripts/mail_log.py --me you@example.com --db pipeline.db PATH

What it stores is the day, the direction and the subject line. **Never the
body.** What it matches on is the address: the sender for a message to you,
each recipient for a message from you. A message that matches nobody on file is
counted and left alone.

`--me` is required, for the reason `read_mailbox` gives: half an export is your
own sent mail, and guessing which address is yours logs your notes as replies.

A second run adds nothing: a row with the same person, day, direction and
subject is already there.
"""

from __future__ import annotations

import argparse
import email
import email.policy
import sqlite3
import sys
from email.utils import getaddresses, parsedate_to_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import mailbox as _mbox  # noqa: E402

from mailread import _files, _header  # noqa: E402

from staffing import db  # noqa: E402


def messages(path: Path):
    """(day, from address, to addresses, subject) for every message under `path`.

    Read here and not through `mailread.read_messages`: that one keeps the
    sender only, because a signature is the sender's. A sent message is found
    by who it went TO.
    """
    for f in _files(Path(path)):
        if f.suffix.lower() == ".eml":
            raws = [email.message_from_bytes(f.read_bytes(), policy=email.policy.compat32)]
        else:
            raws = _mbox.mbox(str(f))
        for raw in raws:
            try:
                day = parsedate_to_datetime(raw.get("Date")).date().isoformat()
            except Exception:       # noqa: BLE001 - no usable date: counted, not logged
                day = ""
            sender = (getaddresses([_header(raw, "From")]) or [("", "")])[0][1].strip().lower()
            to = [a.strip().lower() for _, a in getaddresses(
                [_header(raw, "To"), _header(raw, "Cc")]) if a.strip()]
            yield day, sender, to, " ".join(_header(raw, "Subject").split())[:200]


def log(con: sqlite3.Connection, path: Path, me: set[str], write: bool) -> dict[str, int]:
    people = {r["email"].strip().lower(): r for r in db.rows(
        con, "SELECT id, company_id, email FROM contacts WHERE email != ''")}
    tally = {"messages": 0, "matched": 0, "unmatched": 0, "added": 0, "already": 0,
             "undated": 0}
    seen: set[tuple] = set()        # this run's rows: a report writes none to find
    for day, sender, to, subject in messages(path):
        tally["messages"] += 1
        if not day:
            tally["undated"] += 1
            continue
        if sender in me:
            hits = [(people[a], "out") for a in to if a in people]
        else:
            hits = [(people[sender], "in")] if sender in people else []
        if not hits:
            tally["unmatched"] += 1
            continue
        tally["matched"] += 1
        for person, direction in hits:
            body = f"Email: {subject}" if subject else "Email"
            key = (person["id"], day, direction, body)
            if key in seen or db.one(
                    con, "SELECT 1 FROM interactions WHERE contact_id = ? AND at = ? "
                         "AND direction = ? AND body = ?", key):
                tally["already"] += 1
                continue
            seen.add(key)
            tally["added"] += 1
            if write:
                db.add_interaction(con, person["company_id"], "email", direction, body,
                                   at=day, contact_id=person["id"], commit=False)
    if write:
        con.commit()
    return tally


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("path", help="an .mbox file, an .eml file, or a folder of them")
    p.add_argument("--me", action="append", required=True,
                   help="your own address; give it once for each address you send from")
    p.add_argument("--db", default=None, help="the pipeline database (default: the app's own)")
    p.add_argument("--report", action="store_true", help="count, and write nothing")
    args = p.parse_args(argv)
    from staffing.constants import DB_PATH

    con = db.connect(args.db or DB_PATH)
    t = log(con, Path(args.path), {a.strip().lower() for a in args.me}, write=not args.report)
    verb = "would add" if args.report else "added"
    print(f"{t['messages']} messages read. {t['matched']} are with a recruiter on file, "
          f"{t['unmatched']} are not, {t['undated']} have no date. {verb} {t['added']} "
          f"history rows; {t['already']} were already there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
