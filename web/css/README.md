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
