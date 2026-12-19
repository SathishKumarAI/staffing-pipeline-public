# `web/js/views/` — one file per screen

Each screen file exports a `draw…()` that `main.js` calls, and registers its own actions.
The panel files (`taskcard.js`, `timeline.js`, `drafts.js`, `record.js` and the rest below it)
draw no screen; they hang off rows and records.

| Change | File |
|---|---|
| Today's work and the gone-quiet list | `today.js` |
| Your day: the timeline on Today, its start time and hours | `plan.js` (the order is `src/staffing/dayplan.py`) |
| The Docs screen: the list, the reader, the handbook buttons | `docs.js` |
| Settings: every setting on one page, saved on change; the tools | `settingspage.js` |
| The Journal: the days, one day's page, the note | `journal.js` |
| Status: your work-status dates, warnings and checklist | `status.js` |
| Practice: today's skill and question, your answer, your history | `practice.js` |
| Network: people you are building connections with, notes, follow-ups | `network.js` |
| Strategy: this week against its targets, your plan, the order of a day | `strategy.js` |
| This week's queue | `queue.js` |
| The stage board | `board.js` |
| Friday's review | `review.js` |
| The company table | `companies.js` |
| The recruiter table, add-by-hand, drop and restore, the export link | `contacts.js` |
| Recruiters' chips, Reach cell, row ⋯ menu and paging (markup only) | `contactlist.js` |
| The imported CRM screen | `crm.js` |
| Paste: the one box and the six kinds it draws | `paste.js` |
| Applications: the add form, a job's stage, notes and interview rounds | `jobs.js` |
| The charts | `insights.js` |
| My materials | `materials.js` |
| Open roles from the firms' job boards: refresh, search, hand-off to the resume check, the once-a-day read when the box is ticked | `roles.js` |
| The "Their reply" box in a recruiter's and a firm's record | `reply.js` |
| The Activity screen: the log of every change, its filters and colours | `activity.js` |
| The Playbook screen (the words are in `web/playbook.json`) | `playbook.js` |
| **The task card, rendered by Today AND This week** | `taskcard.js` |
| The history panel under a company or a person | `timeline.js` |
| The signal panel — news, boards, pinning | `research.js` |
| The draft panel under a task | `drafts.js` |
| The clipboard button | `copy.js` |
| One recruiter's record: the panel over the list | `record.js` |
| One firm's record: facts, the three chips, its people, its open work, history, signal | `firm.js` |
| A recruiter's other addresses, numbers and links, and the actions on them | `points.js` |
| Ticking several recruiters, then dropping, restoring or exporting them | `bulk.js` |
| Saved views on Recruiters: a named search, filter, sort and column set | `savedviews.js` |

## Rules

- **`taskcard.js` is one file and stays one file.** It was two copies that had
  silently diverged on the date cell. What differs between the screens arrives
  as an **argument** (`cls`, `due`, `firm`), never as a second version.
- **`timeline.js`, `research.js`, `copy.js` and `drafts.js` register handlers
  several screens use.** Import them for the side effect; do not re-register.
- **Scope panel lookups to the clicking button's own `<section>`** — see
  `../README.md`.
- A heading equal to the screen's own nav label is dropped from the breadcrumb
  by **equality, not substring**: `/review`'s "Recruiters captured 505" is a
  different place and must still show.
- **A list screen exports what is filtered, never the whole table**, and the
  link says which.
