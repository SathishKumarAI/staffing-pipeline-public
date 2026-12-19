# web

The UI. No build step: the server serves these files as they are.

| Change | File |
|---|---|
| Markup of every screen, the sidebar, the icons | `index.html` |
| Anything visual | `css/` (`app.css` is only the import list; see `css/README.md`) |
| The bundled fonts and their OFL licences | `fonts/` |
| Behaviour of a screen | `js/views/`; wiring in `js/main.js` (see `js/README.md`) |
| The help beside each heading, and `docs/MANUAL.md` | `help.json` |
| The Playbook's advice and templates | `playbook.json` |
| The Status screen's checklist items and sources | `checklist.json` |
| The bookmark buttons and their setup page | `bookmarklet*.js`, `bookmarklet.html` |
| The static demo's stand-in for the server (not loaded by the app) | `static-demo.js` |
