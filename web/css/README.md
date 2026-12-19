# web/css

The stylesheet, in ten parts. `../app.css` imports them and sets the order.

## Change, then file

| Change | File |
|---|---|
| A colour, a radius, a spacing step, a font stack, a shadow | `tokens.css` |
| How a bare button, input, link or focus ring looks everywhere | `base.css` |
| The rail, the top bar, the crumb, `h2`, `.hint` | `shell.css` |
| `.card`, the tier chip, tables, the sticky actions column, the stat strip, the toast | `lists.css` |
| Forms, drafts, Review groups, the status control, Today, the history log; My materials, Playbook, Roles, Activity, Applications | `panels.css` |
| The stage board, the CRM import screen, flags | `board-crm.css` |
| A breakpoint, one table's column widths, the copy button, the Paste screen; less scrolling (a list in its own box, two columns, the info icon) | `late.css` |
| The Insights charts, the notice centre | `insights.css` |
| The Recruiters screen, Columns and Views popovers, contact points, the avatar | `recruiters.css` |
| Ctrl+K, the recruiter and firm records, the shortcut sheet, Settings, the help dialog, the sidebar's foot chip | `overlays.css` |
| The redesign's shared look: type scale, sidebar groups, Capture, page tabs, the ? panel, buttons, chips, segmented control, stat card, badge, focus ring. Imported last | `system.css` |
| The two bundled faces, Inter and Space Grotesk (`../fonts/`) | `fonts.css` |
| Today (redesign 01): actions, stat cards, two columns, Your day timeline, Due segments | `today.css` |
| Recruiters (redesign 07): chips, the name's second line, Reach, Not in Companies badge, ⋯ menu, pager | `contacts.css` |
| Companies (redesign 06): stage tabs, five-column rows, stage badge; the firm's record docked at the right on every screen | `companies.css` |
| Board (redesign 03): head row, 280px columns with a stage dot, drop zones, the folded empty stages, card foot | `board.css` |
| Insights (redesign 13): four stat cards, a 2 by 2 grid of equal-height chart cards | `insights-grid.css` |
| My materials (redesign 15): the pitch and Ready to send cards, round checks, the tool cards | `materials.css` |
| Journal (redesign 02): the five-week calendar, the day's chips, the What happened timeline | `journal.css` |
| This week (redesign 04): the due banner, picked count and tier mix, the firms-to-start table | `queue.css` |
| Review (redesign 05): What moved cards, the stuck tables, Next week | `review.css` |
| Network (redesign 08): stat cards, the table with a learned line, the add dialog, the empty card | `network.css` |
| Capture, the /paste screen (redesign 09): the box and its kind chips, What I found beside it | `capture.css` |
| CRM import (redesign 10): the funnel band, the group switch and More, the mini completeness bar | `crm.css` |
| Roles (redesign 11): the Keywords side panel (`.side-panel`), chips, the roles table | `roles.css` |
| Applications (redesign 12): the job list as a table, stage badges, the Track a job dialog | `jobs.css` |
| Strategy (redesign 14): the week's cards, the plan card and callout, the stepper, Read next cards | `strategy.css` |
| Status (redesign 16): countdown cards, the dates card, checklist groups, the note at the foot | `status.css` |
| Practice (redesign 17): the status chip, skill and question cards, the STAR helper, answers that open | `practice.css` |
| Library > Playbook (redesign 18): the section list with counts, rows with a chevron, the reading measure | `playbook.css` |
| Library > Docs (redesign 19): search and handbook row, For developers fold, 720px reader, On this page | `docs.css` |
| Settings > Activity (redesign 20): the result switch, the one-line what, the technical-detail switch | `activity.css` |
| Settings (redesign 21): vertical tabs, label-left rows, Compact density for every table | `settings.css` |
| The command palette (redesign 22): a screen row's route, the keys at the foot | `palette.css` |

## Rules

- **The order in `../app.css` is load-bearing.** Each part is a contiguous slice
  of the old single file, imported in the old order. `late.css` overrides
  `lists.css` and `panels.css` by coming after them. Move an import and a
  screen changes, and nothing fails.
- **No literal colour outside `tokens.css`.** `scripts/check_palette.py` reads
  that one file and measures every theme in it. A hex code in another file is
  a colour nobody measured.
- **A theme is only colour tokens**, and the light palette is written twice in
  `tokens.css`. The checker fails if the two disagree.
- **Prove a move.** Before merging two parts or reordering them, snapshot every
  element's computed style on every screen in both themes, and diff it after.
  The 2026-12-11 split did: 0 differences.
- **A new part needs three things**: the file, its `@import` in `../app.css` in
  the right place, and its row in the table above.
  `tests/test_screen_urls.py` fails if an import names a file that is not
  there.
