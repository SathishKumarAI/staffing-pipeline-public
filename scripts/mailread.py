#!/usr/bin/env python
"""Read an exported mailbox into plain messages. Nothing about recruiters here.

    python scripts/mailread.py                 # the self-check
    python scripts/mailread.py <path> --peek 5 # look at a real export

Takes a Gmail Takeout `.mbox`, a single `.eml`, or a directory holding either,
and yields one `Message` at a time. It decodes MIME, picks a body part, unfolds
and decodes headers, strips HTML, and cuts the quoted thread off the bottom.
It does **not** know what a signature is — `staffing.paste` does that, and the
direction of that arrow is the point: the reader calls the parser, never the
other way round. `paste.py` has no network import and no file import, and that
is what keeps it a reader of text you handed it.

**There is no network import in this file either.** It opens local files. An
export is a file you exported; nothing here fetches anything, and nothing here
can be pointed at a server.

## The rule this file exists to enforce

A signature below a quote marker belongs to **somebody else**. A thread's
bottom usually carries the signature of whoever wrote the *first* message, not
the sender of the one you are reading, so parsing a whole body files recruiter
A's direct line under recruiter B — and it looks right, because both are real
recruiters with real signatures.

So `top_segment()` cuts at the first quote marker and everything below it is
**discarded, not parsed**. Mining the quoted history would find more people and
would be the most likely way to file a wrong one.

## What a message can be, and the three states that matter

Signatures arrive as text, as HTML, or as a picture of text. The third is real
and common, and it must not be indistinguishable from "this message had no
signature" — the same reason `companies.board_checked` keeps three states in
one column. `had_inline_image` carries it: a message whose text yielded nothing
*and* had an inline image is one whose signature could not be read, which is a
different fact from one that never had a signature, and only one of them is
worth going back to by hand.
"""
from __future__ import annotations

import argparse
import email
import email.policy
import mailbox
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from email.header import decode_header, make_header
from email.message import Message as EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

# --- the quote boundary ------------------------------------------------------

# `staffing.paste` already owns most of this pattern and has it proved against
# real mail, so it is imported rather than copied — two copies of a boundary
# rule is how one of them silently stops matching.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from staffing.paste import QUOTED_REPLY_RE, SIGNOFFS  # noqa: E402

# What QUOTED_REPLY_RE does not cover: a run of `>` quoting, which is what most
# clients actually emit, and Gmail's own collapsed-history div in the HTML part.
GT_QUOTE_RE = re.compile(r"^\s*>", re.MULTILINE)
# Gmail wraps the quoted thread in one of these before the text ever reaches us.
HTML_QUOTE_RE = re.compile(
    r'<(?:div|blockquote)[^>]*(?:class="(?:gmail_quote|moz-cite-prefix)"'
    r'|type="cite")',
    re.IGNORECASE,
)


def top_segment(text: str) -> str:
    """Everything above the first quote marker. The rest is somebody else's.

    Earliest match wins across every marker, because a message can carry more
    than one shape of them and cutting at the *last* would keep quoted text.
    """
    cuts = [m.start() for m in (QUOTED_REPLY_RE.search(text), GT_QUOTE_RE.search(text))
            if m is not None]
    return text[:min(cuts)].rstrip() if cuts else text.rstrip()


# --- the signature block, which is not the whole message ---------------------

# How far above the end a signature can start. Twelve lines covers a generous
# one (name, title, firm, two numbers, an address, a booking link, a legal
# footer) without reaching back into the paragraph above it.
SIG_MAX_LINES = 12


def signature_block(text: str) -> tuple[str, bool]:
    """The trailing block, and whether a sign-off actually marked it.

    **This is why the whole body is not handed to the parser.** `paste.py` was
    built for text that IS a signature — a profile or a block you copied — so
    every line competes on equal terms. An email body is prose, and prose wins
    the wrong competitions: measured on a real-shaped message, a first line
    reading "We have a Senior ML Engineer role in Chicago" was returned as the
    sender's TITLE, because it contains a word from TITLE_WORDS. The signature
    three lines below said "Senior Technical Recruiter".

    A wrong title is exactly the failure this repo keeps naming: not a crash,
    not a blank, but a plausible value that is somebody else's — here, the role
    they are pitching filed as the job they hold.

    So: cut at the LAST sign-off ("Best regards,", "Thanks," …), which is the
    one immediately above the signature; earlier ones belong to sentences. With
    no sign-off at all, fall back to the trailing lines and SAY SO — the caller
    keeps the two apart, because a block found by a marker is evidence and a
    block found by position is a guess.
    """
    lines = text.splitlines()
    last = -1
    for i, line in enumerate(lines):
        if line.casefold().strip(" ,.!:") in SIGNOFFS:
            last = i
    if last >= 0:
        return "\n".join(lines[last + 1:]).strip(), True
    tail = [ln for ln in lines if ln.strip()][-SIG_MAX_LINES:]
    return "\n".join(tail).strip(), False


# --- HTML, when that is all there is -----------------------------------------

class _Text(HTMLParser):
    """HTML to text, keeping the line breaks.

    The breaks are the whole reason this is not a tag-stripping regex: every
    heuristic in `paste.py` is line-based, and an HTML signature flattened to
    one line parses as nothing at all. `<br>` and the close of a block element
    become newlines BEFORE any tag is dropped.
    """

    BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self._skip = 0          # inside <style>/<script>, which are not content

    def handle_starttag(self, tag, attrs):
        if tag in ("style", "script"):
            self._skip += 1
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("style", "script"):
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.out.append(data)


def html_to_text(html: str) -> str:
    # Cut Gmail's quoted-history container before parsing rather than after:
    # once it is text, its own `On … wrote:` line is the only thing left to cut
    # at, and a forwarded message does not always have one.
    m = HTML_QUOTE_RE.search(html)
    if m:
        html = html[:m.start()]
    p = _Text()
    p.feed(html)
    text = "".join(p.out)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n\s*\n+", "\n\n", text).strip()


# --- one message -------------------------------------------------------------

@dataclass
class Message:
    """One message, decoded. `body` is already the top segment."""

    message_id: str
    date: str               # ISO date, '' when the header was missing or junk
    from_name: str
    from_email: str
    subject: str
    body: str               # the top segment: everything above the first quote
    signature: str          # the trailing block only — what the parser is given
    signed_off: bool        # True when a sign-off marked it, False when guessed
    had_inline_image: bool
    source_file: str

    @property
    def looks_empty(self) -> bool:
        return not self.body.strip()


def _header(msg: EmailMessage, name: str) -> str:
    """Decoded, unfolded, and never an exception.

    A malformed header in one message out of 30,000 must not lose the run, and
    encoded-word headers are the norm rather than the exception.
    """
    raw = msg.get(name)
    if not raw:
        return ""
    try:
        return str(make_header(decode_header(str(raw)))).replace("\n", " ").strip()
    except Exception:
        return str(raw).replace("\n", " ").strip()


def _body_and_images(msg: EmailMessage) -> tuple[str, bool]:
    """The best body text, and whether an image rode along inside it.

    text/plain wins when present: it is what the sender's client generated for
    readers without HTML, and it needs no stripping. text/html is the fallback.
    Attachments are never read as body — a résumé's text is not a signature.
    """
    plain, html, image = "", "", False
    for part in msg.walk() if msg.is_multipart() else [msg]:
        ctype = (part.get_content_type() or "").lower()
        disp = (part.get_content_disposition() or "").lower()
        if ctype.startswith("image/"):
            # inline, or referenced by cid: — either way it is part of the body
            # rather than something the sender attached on purpose.
            if disp != "attachment":
                image = True
            continue
        if disp == "attachment" or not ctype.startswith("text/"):
            continue
        try:
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            text = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        except Exception:
            continue
        if ctype == "text/plain" and not plain:
            plain = text
        elif ctype == "text/html" and not html:
            html = text
    body = plain if plain.strip() else html_to_text(html)
    return body, image


def _one(raw: EmailMessage, source: str) -> Message:
    name, addr = "", ""
    pairs = getaddresses([_header(raw, "From")])
    if pairs:
        name, addr = pairs[0]
    when = ""
    try:
        d = parsedate_to_datetime(raw.get("Date"))
        when = d.date().isoformat() if d else ""
    except Exception:
        when = ""
    body, image = _body_and_images(raw)
    top = top_segment(body)
    sig, signed = signature_block(top)
    return Message(
        message_id=_header(raw, "Message-ID"),
        date=when,
        from_name=name.strip().strip('"'),
        from_email=addr.strip().lower(),
        subject=_header(raw, "Subject"),
        body=top,
        signature=sig,
        signed_off=signed,
        had_inline_image=image,
        source_file=source,
    )


# --- reading a whole export --------------------------------------------------

def _files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    found = sorted(p for p in path.rglob("*") if p.suffix.lower() in (".mbox", ".eml"))
    if not found:
        raise SystemExit(f"no .mbox or .eml under {path}")
    return found


def read_messages(path: Path | str) -> Iterator[Message]:
    """Every message under `path`, one at a time.

    Streamed on purpose. A five-year Gmail export runs to gigabytes, and the
    whole point of a generator here is that the caller can group and discard as
    it goes instead of holding 30,000 decoded messages at once.

    A message that will not parse is **skipped and counted by the caller**, not
    fatal: losing a 30,000-message run to one malformed message would be the
    worst possible trade.
    """
    for f in _files(Path(path)):
        if f.suffix.lower() == ".eml":
            try:
                raw = email.message_from_bytes(f.read_bytes(), policy=email.policy.compat32)
            except Exception:
                continue
            yield _one(raw, f.name)
            continue
        box = mailbox.mbox(str(f), create=False)
        try:
            # .keys() is NOT redundant here, whatever SIM118 says:
            # mailbox.Mailbox.__iter__ yields MESSAGES, not keys, so
            # `for key in box` would silently bind a message and the
            # next line would subscript the mailbox with it.
            for key in box.keys():  # noqa: SIM118
                try:
                    raw = box[key]
                except Exception:
                    continue
                yield _one(raw, f.name)
        finally:
            box.close()


# --- the self-check ----------------------------------------------------------

def _demo() -> None:
    """Asserts over the cases that would silently file the wrong person."""
    sig = ("Hi Alex,\n\nWe have a Senior ML Engineer role.\n\n"
           "Best regards,\nDana Lee\nSenior Technical Recruiter\nAcme Staffing Inc\n"
           "dana@acmestaffing.com | (312) 555-0143\n")
    quoted = ("Thanks — sending my resume now.\n\n"
              "On Tue, 11 Mar 2024 at 09:14, Dana Lee <dana@acmestaffing.com> wrote:\n"
              "> Best regards,\n> Dana Lee\n> Senior Technical Recruiter\n"
              "> Acme Staffing Inc\n> (312) 555-0143\n")

    # 1. The rule. Everything below the quote marker is gone.
    top = top_segment(quoted)
    assert "Dana Lee" not in top, top
    assert "555-0143" not in top, top
    assert top.startswith("Thanks"), top

    # 2. A `>` run alone is a boundary, with no "On … wrote:" line above it.
    assert top_segment("My reply.\n\n> Dana Lee\n> Acme\n") == "My reply."

    # 3. "-----Original Message-----" is a boundary too.
    assert "Dana" not in top_segment(
        "Forwarding.\n\n-----Original Message-----\nFrom: Dana Lee\n")

    # 4. An unquoted signature survives whole — the cut must not be greedy.
    assert "dana@acmestaffing.com" in top_segment(sig)
    assert "Senior Technical Recruiter" in top_segment(sig)

    # 5. HTML keeps its line breaks. Flattened to one line, every line-based
    #    heuristic in paste.py sees nothing.
    html = ("<div>Best regards,<br>Dana Lee<br>Senior Technical Recruiter</div>"
            "<div>Acme Staffing Inc</div><style>.x{color:red}</style>")
    out = html_to_text(html)
    assert out.count("\n") >= 3, repr(out)
    assert "color:red" not in out, out
    assert "Dana Lee" in out

    # 6. Gmail's quoted container is cut before it ever becomes text.
    assert "Dana" not in html_to_text(
        '<div>My reply.</div><div class="gmail_quote">Dana Lee<br>Acme</div>')

    # 7. A whole message, end to end: headers decoded, body cut, image seen.
    raw = email.message_from_string(
        "From: =?utf-8?q?Dana_Lee?= <Dana@AcmeStaffing.com>\n"
        "Subject: =?utf-8?q?A_role?=\n"
        "Date: Tue, 11 Mar 2024 09:14:00 +0000\n"
        "Message-ID: <abc@mail>\n"
        "Content-Type: text/plain; charset=utf-8\n\n" + quoted,
        policy=email.policy.compat32)
    m = _one(raw, "test.eml")
    assert m.from_email == "dana@acmestaffing.com", m.from_email   # lowercased
    assert m.from_name == "Dana Lee", m.from_name                  # decoded
    assert m.subject == "A role", m.subject
    assert m.date == "2024-03-11", m.date
    assert "Dana Lee" not in m.body, m.body                        # still cut
    assert m.had_inline_image is False

    # 8. An inline image is seen; an ATTACHED one is not a signature.
    inline = email.message_from_string(
        "From: a@b.com\nContent-Type: multipart/related; boundary=X\n\n"
        "--X\nContent-Type: text/plain\n\nRegards,\n\n"
        "--X\nContent-Type: image/png\nContent-Disposition: inline\n\nZm9v\n--X--\n",
        policy=email.policy.compat32)
    assert _one(inline, "t").had_inline_image is True
    attached = email.message_from_string(
        "From: a@b.com\nContent-Type: multipart/mixed; boundary=X\n\n"
        "--X\nContent-Type: text/plain\n\nRegards,\n\n"
        "--X\nContent-Type: image/png\nContent-Disposition: attachment; filename=x.png\n\n"
        "Zm9v\n--X--\n",
        policy=email.policy.compat32)
    assert _one(attached, "t").had_inline_image is False

    # 9. A message with no usable text is empty rather than an exception, and
    #    an image beside that emptiness is the "could not be read" state.
    only_img = email.message_from_string(
        "From: a@b.com\nContent-Type: multipart/related; boundary=X\n\n"
        "--X\nContent-Type: image/png\nContent-Disposition: inline\n\nZm9v\n--X--\n",
        policy=email.policy.compat32)
    m = _one(only_img, "t")
    assert m.looks_empty and m.had_inline_image, m

    # 10. A junk Date does not raise; it is simply unknown.
    bad = email.message_from_string("From: a@b.com\nDate: not a date\n\nhi\n",
                                    policy=email.policy.compat32)
    assert _one(bad, "t").date == ""

    # 11. The signature block, not the body. This is the measured failure:
    #     handed the whole body, the parser returned the ROLE BEING PITCHED as
    #     the sender's own title, because that line carries a TITLE_WORDS word.
    from staffing.paste import parse
    whole = ("Hi Alex,\n\nWe have a Senior ML Engineer role in Chicago.\n\n"
             "Best regards,\nDana Lee\nSenior Technical Recruiter\n"
             "Acme Staffing Inc\ndana@acmestaffing.com | (312) 555-0143\n")
    still_broken = "the body-prose failure this guards has changed shape; re-read it"
    assert parse(whole)["fields"]["title"].startswith("We have a"), still_broken
    block, signed = signature_block(whole)
    assert signed is True
    assert "We have a" not in block, block
    got = parse(block)["fields"]
    assert got["title"] == "Senior Technical Recruiter", got["title"]
    assert got["name"] == "Dana Lee", got["name"]
    assert got["company"] == "Acme Staffing Inc", got["company"]
    assert got["email"] == "dana@acmestaffing.com", got["email"]

    # 12. The LAST sign-off wins. An earlier "Thanks" on its own line must not
    #     become the boundary, or the real signature is cut in half.
    two = ("Thanks\nfor the note.\n\nWe have a role.\n\n"
           "Regards,\nDana Lee\nAcme Staffing Inc\n")
    block, _ = signature_block(two)
    assert block.splitlines()[0] == "Dana Lee", block

    # 13. No sign-off at all is a GUESS, and says so rather than pretending.
    block, signed = signature_block("Dana Lee\nAcme Staffing Inc\n(312) 555-0143")
    assert signed is False
    assert "Dana Lee" in block

    print("mailread OK")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", nargs="?", help="a .mbox, an .eml, or a directory of either")
    ap.add_argument("--peek", type=int, default=0, help="print the first N messages")
    args = ap.parse_args(argv)
    if not args.path:
        _demo()
        return 0
    n = 0
    for m in read_messages(args.path):
        n += 1
        if n <= args.peek:
            print(f"--- {n} {m.date} {m.from_name} <{m.from_email}> "
                  f"{'[inline image]' if m.had_inline_image else ''}")
            print(m.body[:400])
        elif not args.peek:
            break
    print(f"{n} messages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
