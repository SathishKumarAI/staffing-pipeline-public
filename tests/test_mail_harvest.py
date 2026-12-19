"""Harvesting recruiter signatures out of an exported mailbox.

The failure this whole path exists to prevent: **a signature below a quote
marker belongs to somebody else.** A thread's bottom usually carries the
signature of whoever wrote the first message, so parsing a whole body files
recruiter A's direct line under recruiter B — and it looks right, because both
are real recruiters with real signatures.

Each test is named for the failure it catches.
"""

from __future__ import annotations

import mailbox
import sys
from email.message import Message
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import crm_ingest  # noqa: E402
import mailread  # noqa: E402

SIGNED = (
    "Hi Alex,\n\nWe have a Senior ML Engineer role in Chicago.\n\n"
    "Best regards,\nDana Lee\nSenior Technical Recruiter\nAcme Staffing Inc\n"
    "dana@acmestaffing.com | (312) 555-0143\n"
)
QUOTED = (
    "Sounds good.\n\nOn Tue, 11 Mar 2024, Priya Raman <priya@othercorp.com> wrote:\n"
    "> Regards,\n> Priya Raman\n> Head of Talent\n> OtherCorp LLC\n"
    "> (312) 555-0144\n"
)


def _msg(frm: str, subject: str, body: str, date: str, ctype: str = "text/plain") -> Message:
    m = Message()
    m["From"] = frm
    m["Subject"] = subject
    m["Date"] = date
    m["Message-ID"] = f"<{abs(hash(frm + subject + date))}@test>"
    m.set_type(ctype)
    m.set_payload(body, charset="utf-8")
    return m


def _mbox(tmp_path: Path, messages: list[Message]) -> Path:
    path = tmp_path / "test.mbox"
    box = mailbox.mbox(str(path))
    for m in messages:
        box.add(m)
    box.flush()
    box.close()
    return path


def _harvest(tmp_path: Path, messages: list[Message], me=("you@example.com",)):
    path = _mbox(tmp_path, messages)
    tally = dict.fromkeys(crm_ingest.MAIL_TALLY_KEYS, 0)
    records = crm_ingest.read_mailbox([path], {a.lower() for a in me}, tally)
    people = [crm_ingest.merge(g) for g in crm_ingest.resolve(records).values()]
    return people, tally


def test_a_signature_in_the_quoted_thread_is_never_harvested(tmp_path):
    """The whole reason this path is shaped the way it is. Priya's block sits
    under a quote marker in a message YOU sent; harvesting it would file her
    details as a person who wrote to you, from a message she did not send."""
    people, _ = _harvest(tmp_path, [
        _msg("you@example.com", "Re: chat", QUOTED, "Thu, 02 May 2024 08:00:00 +0000"),
    ])
    assert people == []


def test_the_quoted_persons_number_does_not_reach_a_real_recruiters_record(tmp_path):
    """The worse shape of the same bug: a genuine signature on top and somebody
    else's underneath. The record must carry the sender's number and not theirs."""
    people, _ = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "Role", SIGNED + "\n" + QUOTED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    assert len(people) == 1
    f = people[0].fields
    assert f["phone"] == "(312) 555-0143"
    assert "222-0244" not in str(f)
    assert "priya" not in str(f).lower()


def test_the_role_being_pitched_is_not_filed_as_the_senders_own_title(tmp_path):
    """Measured while building: handed a whole body, the parser returned
    "We have a Senior ML Engineer role in Chicago" as the sender's title,
    because that line carries a word from TITLE_WORDS. Not a crash, not a
    blank — a plausible value that is somebody else's job."""
    people, _ = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "Role", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    assert people[0].fields["title"] == "Senior Technical Recruiter"


def test_your_own_mail_is_skipped_and_counted(tmp_path):
    """Half an export is messages you sent, each ending in your own signature.
    Harvesting those files you as a recruiter, repeatedly."""
    people, tally = _harvest(tmp_path, [
        _msg("you@example.com", "Mine", SIGNED, "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    assert people == []
    assert tally["yours"] == 1


def test_a_no_reply_address_is_not_a_person(tmp_path):
    people, tally = _harvest(tmp_path, [
        _msg("noreply@jobalerts.com", "Alert", "Jobs.\n\nRegards,\nThe Team\n",
             "Fri, 03 May 2024 08:00:00 +0000"),
    ])
    assert people == []
    assert tally["not_a_person"] == 1


def test_many_messages_from_one_person_become_one_record_with_the_best_parse(tmp_path):
    """Forty messages from one recruiter must not become forty members of the
    union-find set, and the parse kept must be the most COMPLETE one rather
    than the first or the last seen."""
    people, _ = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "One",
             "Hi,\n\nA role.\n\nThanks,\nDana Lee\nAcme Staffing Inc\n",
             "Mon, 03 Feb 2020 10:00:00 +0000"),
        # The middle message is the complete one, and it must win.
        _msg("Dana Lee <Dana@AcmeStaffing.com>", "Two", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
        _msg("dana@acmestaffing.com", "Three", "Hi,\n\nAnother.\n\nThanks,\nDana\n",
             "Wed, 01 May 2024 08:00:00 +0000"),
    ])
    assert len(people) == 1, [p.fields.get("name") for p in people]
    p = people[0]
    assert p.fields["title"] == "Senior Technical Recruiter"
    assert p.fields["phone"] == "(312) 555-0143"
    assert p.extra["messages seen"] == "3"
    # The dates bracket every message, not just the one whose parse was kept.
    assert p.extra["first seen"] == "2020-02-03"
    assert p.extra["last seen"] == "2024-05-01"


def test_an_html_only_signature_keeps_its_lines(tmp_path):
    """Flattened to one line, every line-based heuristic in paste.py sees
    nothing and an HTML signature yields an empty record."""
    people, _ = _harvest(tmp_path, [
        _msg("Ravi Menon <ravi@bluepeak.io>", "Opening",
             "<div>Hello,</div><div>An opening.</div>"
             "<div>Best regards,<br>Ravi Menon<br>Principal Recruiter<br>"
             "BluePeak Technologies<br>(646) 555-9912</div>",
             "Sat, 04 May 2024 08:00:00 +0000", ctype="text/html"),
    ])
    f = people[0].fields
    assert f["name"] == "Ravi Menon"
    assert f["title"] == "Principal Recruiter"
    assert f["phone"] == "(646) 555-9912"


def test_a_sender_with_no_signature_is_still_the_person_who_wrote_to_you(tmp_path):
    """"Extract everything, triage on screen" — the From header alone is a
    real, checkable fact, and the record says the signature block was `none`
    rather than implying one was read."""
    people, tally = _harvest(tmp_path, [
        _msg("Kim Ito <kim@nova.co>", "quick q", "Are you available?\n",
             "Sun, 05 May 2024 08:00:00 +0000"),
    ])
    assert people[0].fields["name"] == "Kim Ito"
    assert people[0].extra["signature block"] == "none"
    assert tally["no_signature"] == 1


def test_every_message_lands_in_exactly_one_category(tmp_path):
    """A harvest whose categories do not sum to the messages read is one whose
    "nothing found" cannot be told apart from "never looked"."""
    _, tally = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "Role", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
        _msg("you@example.com", "Re: chat", QUOTED, "Thu, 02 May 2024 08:00:00 +0000"),
        _msg("noreply@jobalerts.com", "Alert", "Jobs.\n", "Fri, 03 May 2024 08:00:00 +0000"),
        _msg("Kim Ito <kim@nova.co>", "q", "Are you free?\n", "Sun, 05 May 2024 08:00:00 +0000"),
    ])
    counted = sum(tally[k] for k in crm_ingest.MAIL_TALLY_KEYS if k != "messages")
    assert tally["messages"] == 4
    assert counted == 4, tally


def test_a_mailbox_source_refuses_to_run_without_me(tmp_path, capsys):
    """Guessing which address is yours is wrong in two silent ways: harvest
    yourself, or drop a real recruiter using the address guessed."""
    _mbox(tmp_path, [_msg("a@b.com", "x", "hi\n", "Sun, 05 May 2024 08:00:00 +0000")])
    assert crm_ingest.main(["--src", str(tmp_path), "--report"]) == 2
    assert "--me is required" in capsys.readouterr().err


def test_a_signature_outranks_a_spreadsheet_and_the_disagreement_is_kept(tmp_path):
    """A signature is what the person wrote about themselves; a spreadsheet
    cell is third-hand. The signature wins, and the other value survives as a
    conflict rather than disappearing."""
    path = _mbox(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "Role", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    tally = dict.fromkeys(crm_ingest.MAIL_TALLY_KEYS, 0)
    records = crm_ingest.read_mailbox([path], {"you@example.com"}, tally)
    records.append(crm_ingest.to_record(
        "Master_Recruiters.xlsx#Sheet1",
        ["name", "title", "email"],
        ["Dana Lee", "Junior Sourcer", "dana@acmestaffing.com"]))
    people = [crm_ingest.merge(g) for g in crm_ingest.resolve(records).values()]

    assert len(people) == 1, "the two sources describe one person"
    p = people[0]
    assert p.fields["title"] == "Senior Technical Recruiter"
    assert any(c["dropped"] == "Junior Sourcer" for c in p.conflicts), p.conflicts


@pytest.mark.parametrize("body,marker", [
    ("My reply.\n\n> Dana Lee\n> Acme\n", ">"),
    ("Forwarding.\n\n-----Original Message-----\nFrom: Dana Lee\n", "original"),
    ("Hi.\n\nOn Tue, Dana Lee <d@a.com> wrote:\nDana Lee\n", "on ... wrote"),
])
def test_each_quote_marker_is_a_boundary(body, marker):
    assert "Dana" not in mailread.top_segment(body), marker


# --- only unique signatures are kept -----------------------------------------

# A footer that names the FIRM and no person. It parses - which is the danger.
FIRM_FOOTER = (
    "Hi,\n\nPlease see the role below.\n\n"
    "Regards,\nAcme Staffing Inc\nThis e-mail is confidential.\n"
)
# A footer that names nobody and nothing. It parses to {}.
DISCLAIMER = (
    "Hi,\n\nPlease see the role below.\n\n"
    "Regards,\nThis e-mail is confidential and intended solely for the "
    "addressee.\n"
)


def test_the_same_signature_forty_times_is_stored_once_and_the_rest_counted(tmp_path):
    """The ask: only unique signatures are saved. Identical text gives an
    identical parse, so a second copy adds nothing and only inflates every
    count a human would read as corroboration. It is discarded AND counted -
    a silent discard cannot be checked."""
    msgs = [_msg("Dana Lee <dana@acmestaffing.com>", f"Role {i}", SIGNED,
                 f"Tue, {10 + i:02d} Mar 2024 09:14:00 +0000") for i in range(5)]
    people, tally = _harvest(tmp_path, msgs)

    assert len(people) == 1
    assert tally["signatures"] == 1, "only the first copy is a unique signature"
    assert tally["duplicate_signature"] == 4
    assert people[0].extra["duplicate signatures discarded"] == "4"
    # Still seen five times - the discard is of the SIGNATURE, not the evidence
    # that they wrote to you five times.
    assert people[0].extra["messages seen"] == "5"


def test_formatting_alone_does_not_make_a_signature_unique(tmp_path):
    """Case, indentation and the wrapping a mail client applied are formatting;
    the words are the signature. Treating a re-wrapped copy as new would store
    the same person twice over."""
    rewrapped = SIGNED.replace("Dana Lee", "  DANA LEE  ").replace(
        "Acme Staffing Inc", "Acme Staffing Inc\n")
    people, tally = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "One", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
        _msg("Dana Lee <dana@acmestaffing.com>", "Two", rewrapped,
             "Wed, 12 Mar 2024 09:14:00 +0000"),
    ])
    assert tally["signatures"] == 1, tally
    assert tally["duplicate_signature"] == 1
    assert len(people) == 1


def test_a_footer_naming_only_the_firm_is_discarded_not_filed_as_a_signature(tmp_path):
    """The dangerous half. "Regards, / Acme Staffing Inc" PARSES - measured, it
    yields company="Acme Staffing Inc" and, worse, title="Acme Staffing Inc",
    filing the firm's name as somebody's JOB. It names no person, it sits under
    every message the firm ever sent, and filed as a signature it claims
    somebody was identified while looking like overwhelming evidence."""
    people, tally = _harvest(tmp_path, [
        _msg("Sam Reed <sam@acmestaffing.com>", "Role", FIRM_FOOTER,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    assert tally["boilerplate"] == 1
    assert tally["signatures"] == 0
    # The sender is still a person who wrote to you - only the footer is gone,
    # and nothing claims a title was read.
    assert people[0].fields["name"] == "Sam Reed"
    assert not people[0].fields.get("title")
    assert people[0].extra["signature block"] == "none"


def test_a_pure_disclaimer_yields_nothing_and_is_simply_no_signature(tmp_path):
    """The other half, and it must land in a DIFFERENT bucket: a block that
    parses to nothing was never a signature, which is not the same fact as a
    block that parsed but named only a firm."""
    _, tally = _harvest(tmp_path, [
        _msg("Sam Reed <sam@acmestaffing.com>", "Role", DISCLAIMER,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
    ])
    assert tally["no_signature"] == 1
    assert tally["boilerplate"] == 0
    assert tally["signatures"] == 0


def test_one_signature_under_two_senders_is_recorded_not_merged(tmp_path):
    """A shared team mailbox and a firm's signature template look identical
    from here, and only one of them means one person. So it is surfaced for a
    human and the two records stay apart - merging on a template would fold
    every recruiter at the firm into one person."""
    people, tally = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "One", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
        _msg("Desk <desk@acmestaffing.com>", "Two", SIGNED,
             "Wed, 12 Mar 2024 09:14:00 +0000"),
    ])
    assert tally["signatures"] == 1
    assert tally["duplicate_signature"] == 1
    shared = [p for p in people if p.extra.get("same signature as")]
    assert shared, [dict(p.extra) for p in people]
    assert shared[0].extra["same signature as"] == "dana@acmestaffing.com"


def test_the_new_categories_still_sum_to_the_messages_read(tmp_path):
    """Adding buckets must not let a message fall between them."""
    _, tally = _harvest(tmp_path, [
        _msg("Dana Lee <dana@acmestaffing.com>", "One", SIGNED,
             "Tue, 11 Mar 2024 09:14:00 +0000"),
        _msg("Dana Lee <dana@acmestaffing.com>", "Two", SIGNED,
             "Wed, 12 Mar 2024 09:14:00 +0000"),
        _msg("Sam Reed <sam@acmestaffing.com>", "Three", FIRM_FOOTER,
             "Thu, 13 Mar 2024 09:14:00 +0000"),
        _msg("you@example.com", "Mine", SIGNED, "Fri, 14 Mar 2024 09:14:00 +0000"),
        _msg("noreply@x.com", "Alert", "Jobs.\n", "Sat, 15 Mar 2024 09:14:00 +0000"),
        _msg("Kim Ito <kim@nova.co>", "q", "Free?\n", "Sun, 16 Mar 2024 09:14:00 +0000"),
    ])
    counted = sum(tally[k] for k in crm_ingest.MAIL_TALLY_KEYS if k != "messages")
    assert tally["messages"] == 6
    assert counted == 6, tally


# --- what the harvest could not read, as flags you can filter on ------------

def _flags(person) -> dict[str, str]:
    return {f["flag"]: f["severity"] for f in crm_ingest.flags_for(person)}


def test_a_signature_that_is_only_an_image_is_flagged_not_hidden(tmp_path):
    """Nothing was read, and that is different from there being nothing: the
    person signed with a picture. It was only in Trace; now the filter has it."""
    import email
    import email.policy
    m = email.message_from_string(
        "From: Dana Lee <dana@acmestaffing.com>\nSubject: role\n"
        "Date: Tue, 11 Mar 2025 10:00:00 +0000\n"
        "Content-Type: multipart/related; boundary=X\n\n"
        "--X\nContent-Type: text/plain\n\nRegards,\n\n"
        "--X\nContent-Type: image/png\nContent-Disposition: inline\n\nZm9v\n--X--\n",
        policy=email.policy.compat32)
    people, _ = _harvest(tmp_path, [m])
    assert _flags(people[0]).get("image-signature") == "low"


def test_a_signature_naming_another_address_is_flagged(tmp_path):
    """Sent from one address, signed with another: a relay, an assistant, or
    a forward. Only a human can tell which, so it is a flag, not a merge."""
    people, _ = _harvest(tmp_path, [_msg("Dana Lee <dana@acme-mailer.com>", "role",
                                         SIGNED, "Tue, 11 Mar 2025 10:00:00 +0000")])
    assert people[0].fields["email"] == "dana@acme-mailer.com"   # the From header
    assert _flags(people[0]).get("signature-address-differs") == "low"


def test_an_ordinary_signature_raises_neither_flag(tmp_path):
    people, _ = _harvest(tmp_path, [_msg("Dana Lee <dana@acmestaffing.com>", "role",
                                         SIGNED, "Tue, 11 Mar 2025 10:00:00 +0000")])
    assert not {"image-signature", "signature-address-differs"} & set(_flags(people[0]))
