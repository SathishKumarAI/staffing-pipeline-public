"""Reading an exported mailbox: one `Record` per sender, from their signature.

Decoding mail is `mailread.py`; parsing a signature is `staffing.paste`. This
owns choosing which message speaks for a sender and what is discarded.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import mailread
from rows import Record, to_record

# The signature parser, and the "this address reaches a system, not a person"
# test. Both imported rather than reimplemented: paste.py is the single source
# of truth for reading a signature, and it has no network import, which is what
# keeps this whole path a reader of files you already have.
from staffing.paste import NOT_A_PERSON_RE
from staffing.paste import parse as paste_parse

# A mailbox is another source of rows describing recruiters, so it enters at the
# READER layer and everything below it — identity, merge, conflicts, provenance,
# flags, the database — is reused untouched. That reuse is the whole design: it
# is already proved on 52,220 rows resolving to 7,473 people, and it is why a
# signature and a spreadsheet row about the same person MERGE into one person
# instead of becoming two.

MAIL_SUFFIXES = {".mbox", ".eml"}

# What the harvest measures about itself. Every message lands in exactly one of
# these, so the counts add up to the messages read — a run that silently drops
# a category is a run whose numbers cannot be checked.
MAIL_TALLY_KEYS = ("messages", "yours", "no_sender", "not_a_person",
                   "image_only", "no_signature", "boilerplate",
                   "duplicate_signature", "signatures")


def _sig_score(f: dict) -> int:
    """How complete one parse is. Used only to choose between several messages
    from the SAME person — never across people."""
    return sum(1 for k in ("name", "title", "company", "phone", "linkedin",
                           "scheduling_link") if f.get(k))


def _identifies(f: dict) -> bool:
    """Does this block name a PERSON, or is it just the firm's boilerplate?

    A confidentiality notice, a legal footer or a "follow us" block names a
    company and nothing else, and `_sig_score` happily scores it 1 for that
    company. Filed as a signature it is worse than nothing: it says a signature
    was read when nobody was identified, and the same notice sits under every
    message the firm ever sent, so it looks like overwhelming evidence.

    A signature identifies somebody. A title and a firm do not — thousands of
    people share those.
    """
    return bool(f.get("name") or f.get("phone") or f.get("linkedin") or f.get("email"))


def signature_fingerprint(block: str) -> str:
    """What makes two signatures the same signature.

    Case, indentation, the wrapping a client applied and whether the last line
    ended in a full stop are all formatting; the words are the signature. So
    the text is casefolded, its runs of whitespace collapsed, and its blank
    lines dropped before hashing.

    This is NOT identity — `resolve()` owns that, through email, LinkedIn,
    phone and name+company. This only answers "have I stored this exact block
    already", so the fortieth copy of one signature is discarded instead of
    re-parsed and re-scored. Where the same block turns up under a DIFFERENT
    sender it is recorded rather than merged: a shared team mailbox and a firm
    template look identical from here, and only one of them means one person.
    """
    lines = [" ".join(ln.split()) for ln in block.casefold().splitlines()]
    return hashlib.sha1("\n".join(ln for ln in lines if ln).encode()).hexdigest()


def read_mailbox(paths: list[Path], me: set[str], tally: dict[str, int]) -> list[Record]:
    """Every distinct human who wrote to you, from their signature.

    **One record per sender, not per message.** Forty messages from one
    recruiter must not become forty members of a union-find set, or every count
    in the report is meaningless. They are grouped by normalised From address,
    and the parse kept is the MOST COMPLETE one, breaking ties by the most
    recent — a title and a firm change over years, and the newest is the one you
    would write to today. `messages seen`, `first seen` and `last seen` ride
    along in `extra`: a recruiter who last wrote in 2021 is not a warm contact,
    and that is worth knowing before you draft anything.

    **Your own mail is skipped, and counted.** Half an export is messages you
    sent, each ending in your own signature; harvesting those files you as a
    recruiter, repeatedly. `me` is required by `main()` for exactly this — the
    run refuses to start without it rather than guessing, because guessing wrong
    either harvests you or drops a real recruiter and both are silent.

    **A no-reply address is not a person.** `paste.NOT_A_PERSON_RE` already
    knows the shapes — noreply@, jobs@, careers@, mailer-daemon — and they are
    counted rather than filed.

    The From header is the identity. The signature's own address, when it
    differs, is kept in `extra` as evidence and never silently preferred: a
    recruiter mailing through an ATS relay and signing with their direct address
    looks exactly like a forwarded message, and only a human can tell those
    apart.
    """
    best: dict[str, dict] = {}
    # fingerprint -> the first sender it was seen under. Not an identity map:
    # resolve() owns identity. This only answers "stored already?".
    seen_fp: dict[str, str] = {}
    for path in paths:
        for m in mailread.read_messages(path):
            tally["messages"] += 1
            if not m.from_email:
                tally["no_sender"] += 1
                continue
            if m.from_email in me:
                tally["yours"] += 1
                continue
            if NOT_A_PERSON_RE.search(m.from_email):
                tally["not_a_person"] += 1
                continue

            parsed = paste_parse(m.signature)["fields"] if m.signature.strip() else {}
            ident = _identifies(parsed)
            fp = signature_fingerprint(m.signature) if ident else ""
            dup_of = seen_fp.get(fp) if fp else None
            # An identical block under a DIFFERENT sender is not this sender's
            # signature. It is a shared team mailbox, a firm's template, or an
            # assistant sending on somebody's behalf, and attributing the block
            # to whoever pressed send would file one person's name and direct
            # line under another's address - the same failure as reading a
            # signature out of a quoted thread. So the From header is kept, the
            # block is NOT, and the collision is recorded for a human. Merging
            # them instead would fold every recruiter at a firm that uses a
            # template into one person.
            shared = dup_of if dup_of and dup_of != m.from_email else ""
            # A block that names nobody is DISCARDED, not merely scored zero.
            # Zeroing the score alone still let its fields onto the record:
            # measured, "Regards, / Acme Staffing Inc" put the firm's name in
            # the person's TITLE, from a footer that identified no one. A value
            # that reached the row is a value you will read as a fact, whatever
            # bucket the tally put the message in.
            if not ident or shared:
                keep: dict = {}
                found = 0
            else:
                keep, found = parsed, _sig_score(parsed)

            # Exactly one bucket per message, and the totals are checked
            # against the messages read: a harvest whose categories do not sum
            # cannot tell "nothing found" from "never looked".
            if ident and dup_of is not None:
                # THE SAME SIGNATURE AGAIN. Discarded rather than re-parsed:
                # identical text gives an identical parse, so a second copy
                # adds no information and only inflates every count that a
                # human would read as corroboration.
                tally["duplicate_signature"] += 1
            elif ident:
                tally["signatures"] += 1
                seen_fp[fp] = m.from_email
            elif m.had_inline_image:
                tally["image_only"] += 1
            elif any(parsed.values()):
                # Words were parsed, but none of them identify a person: a
                # confidentiality notice, a legal footer, a "follow us" block.
                tally["boilerplate"] += 1
            else:
                # No signature to read. The sender is still a person who wrote
                # to you, so the From header alone is kept — that is the
                # "extract everything, triage on screen" decision, and the
                # display name plus the address is a real, checkable fact.
                tally["no_signature"] += 1

            prev = best.get(m.from_email)
            score = (found, m.date or "")

            if prev is None:
                best[m.from_email] = {
                    "fields": keep, "score": score, "seen": 1,
                    "first": m.date, "last": m.date,
                    "image_only": bool(not found and m.had_inline_image),
                    "guessed": bool(found and not m.signed_off),
                    "from_name": m.from_name, "source_file": m.source_file,
                    "dupes": 1 if (dup_of is not None and not shared) else 0,
                    "shared_with": shared,
                }
                continue
            if dup_of is not None and not shared:
                prev["dupes"] += 1
            if shared and not prev["shared_with"]:
                prev["shared_with"] = shared
            prev["seen"] += 1
            if m.date:
                prev["first"] = min(prev["first"] or m.date, m.date)
                prev["last"] = max(prev["last"] or m.date, m.date)
            if score > prev["score"]:
                prev.update({"fields": keep, "score": score,
                             "image_only": bool(not found and m.had_inline_image),
                             "guessed": bool(found and not m.signed_off),
                             "from_name": m.from_name or prev["from_name"],
                             "source_file": m.source_file})

    out: list[Record] = []
    for addr, b in best.items():
        f = b["fields"]
        # The From header's display name is the fallback: a message signed with
        # nothing still tells you who sent it.
        header = ["name", "title", "company", "email", "phone", "linkedin",
                  "scheduling link", "messages seen", "first seen", "last seen",
                  "signature block", "signature address",
                  "duplicate signatures discarded", "same signature as"]
        sig_addr = f.get("email", "")
        row = [
            f.get("name") or b["from_name"], f.get("title", ""), f.get("company", ""),
            addr,                       # the From header IS the identity
            f.get("phone", ""), f.get("linkedin", ""), f.get("scheduling_link", ""),
            str(b["seen"]), b["first"], b["last"],
            "image only, not readable" if b["image_only"]
            else "found by position, no sign-off" if b["guessed"]
            else "after a sign-off" if b["score"][0] else "none",
            sig_addr if sig_addr and sig_addr != addr else "",
            str(b["dupes"]) if b["dupes"] else "",
            b["shared_with"],
        ]
        rec = to_record(f"mailbox#{b['source_file']}", header, row)
        if rec:
            out.append(rec)
    return out
