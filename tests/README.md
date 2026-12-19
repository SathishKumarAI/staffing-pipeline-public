# `tests/`

**Every test is named for the failure it catches**, not for the function it
calls. `test_shard_composition_counts_what_it_holds`, never `test_composition_2`.
A name that describes the failure tells the next session what broke without
reading the body — and a test whose name you cannot write is usually a test that
does not know what it is for.

| I broke / I am changing | Run |
|---|---|
| The recruiter list, its filters or sorts (an unknown one is a 400) | `test_contact_points.py`, `test_contact_drop.py`, `test_crm_import.py` |
| Editing a recruiter: their firm, their profile URL, an empty name | `test_contact_edit.py` |
| Who a captured profile *is* | `test_contact_identity.py` |
| A recruiter's other addresses and numbers | `test_contact_points.py` |
| Dropping or restoring a recruiter, the drop export | `test_contact_drop.py` |
| The schema, a migration, a database ahead of the code | `test_migrations.py` |
| The stage board | `test_board.py` |
| The weekly queue, tier mix, exclusions | `test_tiers.py`, `test_exclusions.py` |
| Re-import keeps your triage; a capture queues one outreach; a firm matched by email domain; exactly one follow-up | `test_pipeline.py` |
| Friday's review | `test_review.py` |
| The logged history | `test_interactions.py` |
| The drafts | `test_outreach.py` |
| Fetching the open web | `test_research.py` |
| The local model | `test_scoring.py` |
| The workbook or serai import; a hand-set tier surviving it; the tracker CSV; My materials round trip | `test_importer_and_api.py`, `test_serai_import.py` |
| The pasted-export CRM | `test_crm_import.py` |
| A skills list read as a recruiter in an export row | `test_ingest_rows.py` |
| Reading a mailbox, harvesting signatures, the dedupe | `test_mail_harvest.py` |
| A screen's URL | `test_screen_urls.py` |
| Threading, the shared connection | `test_concurrent_requests.py` |
| The insights figures | `test_insights.py` |
| The resume check, the resume file, kept job posts | `test_resume_match.py` |
| Roles: a refresh, a dead board, search, a role to a task | `test_roles.py` |
| The daily read: a dead board, the activity line, the random time | `test_daily.py` |
| Submissions, a task with a day, closing a firm, an exclusion by word, fit | `test_gaps_second_half.py` |
| A firm added by hand | `test_add_company.py` |
| The activity log, and that nothing typed reaches it | `test_activity.py` |
| Which kind a paste is read as, and that reading writes nothing | `test_smart_paste.py` |
| A job as its own record: duplicates, links, stages, rounds, the week's count | `test_jobs.py` |
| A pasted reply, last contact, keep-in-touch, reply rate, the role notice, the calendar file, the mail log, offers | `test_less_strain.py` |
| A foreign Host or Origin, the bookmark scripts, an unknown field, a crash as a sentence | `test_api_hardening.py` |
| Help for every screen, and the manual being current | `test_screen_urls.py` |
| Putting a task off | `test_snooze.py` |
| Your day: the order, practice always kept, the route's 400s | `test_dayplan.py` |
| Outside lists of firms: which file is which, a refused file, a mark that never edits a firm | `test_firm_lists.py` |
| The Docs screen: what it lists, a path it refuses, links, the handbook | `test_docs_screen.py` |
| Settings: the defaults, a refused value, the level reaching a board read | `test_settings.py` |
| The journal: a day's page, a note, a future day refused, the streak | `test_journal.py` |
| Status: every item sourced, the OPT window, days left, ticks | `test_student_status.py` |
| Practice: today's pair, a saved answer counted here and in the Journal, refusals | `test_practice.py` |
| Network: a connection added and closed, bad values refused, a due follow-up in Your day | `test_network.py` |
| Strategy: the week's counts, and a plan that follows your answers | `test_strategy.py` |
| LinkedIn's data download: a preview that writes nothing, an import with no task, refusals | `test_linkedin_archive.py` |
| The public demo: off unless asked, its hostnames only, risky routes refused | `test_demo.py` |

## What these tests cannot tell you

**They use two-row fixtures.** They cannot tell you a migration is safe for the
file that matters. Anything touching the schema is run against a **copy of the
real database** — counts, tier mix, `PRAGMA integrity_check` and
`PRAGMA foreign_key_check` before and after.

**They do not render anything.** A passing suite says nothing about whether a
button is reachable: three screens shipped with their entire actions column
clipped off the right edge and every test passed. UI changes are checked in a
browser, against a copy, on a restarted server — and measured as rectangles,
not eyeballed. See `docs/UI-AUDIT.md`.

**A refactor is not believed because the tests pass.** Diff the rendered output
with `scripts/snapshot_routes.py` before and after, comparing per route key.

## The self-checks that are not pytest

Nine modules carry their own `__main__` assertions, in the style this repo
prefers for a parser you want to run by hand:

```bash
python -m staffing.outreach      # the drafts
python -m staffing.research      # the fetch guards
python -m staffing.paste         # the signature parser
python -m staffing.ats           # the keyword matcher
python -m staffing.replyread     # the reply reader
python -m staffing.pastekinds    # which kind a paste is
python -m staffing.payterms      # W2 against C2C
python -m staffing.tailor        # the local model's wording check
python scripts/mailread.py       # the mailbox reader
```
