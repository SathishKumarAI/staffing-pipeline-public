# `web/js/`: the shell

**There is no build step.** Nothing catches a renamed export, so run
`node scripts/check_modules.mjs` after touching imports. A 404 on `/js/typo.js`
is the only thing that will ever tell you a file was renamed, which is why there
is deliberately no index.html fallback for unmatched paths.

| Change | File |
|---|---|
| Startup, the nav, which screen draws, the tab title, `state.redraw` | `main.js` |
| Talking to the API, escaping, `toast`, the copy button, the tier chip | `core.js` |
| Which button runs which handler | `actions.js` |
| Your settings on every screen: load, save, theme and motion applied | `settings.js` |
| The icon before a section heading: which heading gets which | `headicons.js` |
| The collapsible rail, the top bar, the breadcrumb, Settings, the verified-only switch | `chrome.js` |
| The counts beside screens in the sidebar | `stats.js` |
| The ? in the top bar and its side panel, the manual, folding explanations away | `help.js` (the words are `../help.json`) |
| Which sidebar row lights for a screen with no row (Library, Settings tabs, Capture), and the tab strips | `shell.js` |
| Going to another screen from a handler | `goTo` in `core.js` |
| The notice centre | `notices.js` |
| Ctrl+K: find a screen, a firm or a recruiter | `palette.js` |
| Every keyboard shortcut, and when keys are ignored | `keys.js` |
| The rail's Recent list, firms and people | `recents.js` |
| Anything one screen owns | `views/` — see its own README |
| Anything visual | `../css/` (its README says which file) |

## Rules

- **A view owns its own buttons by registering in `actions.js`.** Do not add a
  second global listener; there are exactly three, in `main.js`.
  The exceptions are the `keydown` in `keys.js`, which reads every shortcut, and the click-away and Escape listeners in `notices.js`:
  a shortcut is not a click or a change, so it has no place in the registry.
  Add a shortcut there, never as a second listener.
- **Two views can render the same row**, so find elements within the clicking
  button's own `<section>`. A bare `document.querySelector('[data-x=…]')` opens
  whichever view sits higher in `index.html` and the click looks dead. Fixed
  three times — History, Signal, and `click.draft`.
- **One `data-` name means one thing.** `data-drop` once meant a board drop
  target *and* delete-this-contact; delete is `data-delc` now.
- **`state.redraw` redraws the stats as well as the view.** Every action that
  moves a number must move the sidebar badge with it, or the badge says "21 overdue"
  over a list of 20.
- **Say it once.** A count that is true on every screen lives in its sidebar
  badge and nowhere else; a screen's name lives in the top bar and is not a
  heading. The full table is in `CLAUDE.md`.
- **A new explanatory paragraph needs no id; a status line the app writes
  needs one.** `help.js` folds every `p.hint` without an id behind the i.
- **Adding a screen** means `constants.VIEWS`, `DRAW` in `main.js`, a `g`
  letter in `keys.js` and the shortcut sheet, an entry in `../help.json`, and a
  `<section id="view-…">` plus a nav button in `index.html`.
  `tests/test_screen_urls.py` compares all three, in order.
