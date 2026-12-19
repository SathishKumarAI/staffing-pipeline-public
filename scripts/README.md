# `scripts/` — tools that are not the app

Run directly; none of these is imported by `src/staffing`.

| I want to | Run |
|---|---|
| Rebuild the imported recruiter CRM from the pasted exports **and/or a mailbox** | `python scripts/crm_ingest.py --src <dir> [--me you@example.com] --out <db>` |
| See what an export holds without writing anything | the same, with `--report` |
| Read LinkedIn's Connections export (`Connections.xlsx`, from Settings, Data privacy, Get a copy of your data) | drop it in `docs/logs_dirs/` and run the import; `CONNECTIONS_ALIASES` in `rows.py` maps its columns |
| Copy your databases into the Docker volume, once | `docker compose --profile seed run --rm seed` (runs `seed_volume.py`) |
| Read an exported mailbox, or check the reader | `python scripts/mailread.py [<path> --peek 5]` |
| Change how a signature becomes a record | `scripts/readers/mailbox.py` |
| Change how a spreadsheet is read | `scripts/readers/sheets.py` |
| Add a new kind of source (a new reader beside those two) | `scripts/readers/` (`__init__.py` is its docstring only) |
| Change a column alias, or how a name/phone/email/company is cleaned | `scripts/rows.py` |
| Change identity, merge, flags, or the output DB | `scripts/crm_ingest.py` |
| Prove a refactor changed no route output | `python scripts/snapshot_routes.py --db <copy>` before and after |
| Check every `web/js` import resolves | `node scripts/check_modules.mjs` |
| Write `docs/MANUAL.md` from `web/help.json`, or check that it is current | `python scripts/build_manual.py [--check]` |
| Log sent and received mail from an export as touches | `python scripts/mail_log.py --me you@example.com [--report] <path>` |
| Check the palette in every theme — contrast, chroma, CVD separation | `python scripts/check_palette.py [-v]` |

## Rules

- **`mailread.py` decodes mail; it does not know what a recruiter is.**
  `staffing.paste` parses signatures, and the reader calls the parser — never
  the other way round. Neither has a network import.
- **A signature below a quote marker belongs to somebody else**, and the block
  handed to the parser is the trailing one from the **last sign-off** down, not
  the whole body: handed a whole body the parser returned the role being
  *pitched* as the sender's own title. See
  `docs/specs/2026-09-26-signature-harvest-design.md`.
- **Only unique signatures are stored.** The same block again is discarded and
  counted; a block naming nobody has its **fields discarded**, not merely its
  score zeroed; and the same block under a different sender is recorded, never
  attributed.
- **`crm_ingest.py` is layered so only its READERS are source-specific.**
  Identity, merge, conflicts, provenance and output are shared — that is why a
  signature and a spreadsheet row about one person merge instead of becoming
  two. Add a source as a reader; change nothing below it.
- **It refuses to run on a mailbox without `--me`.** Half an export is mail you
  sent, each ending in your own signature.
- **Imports point down: `crm_ingest.py` → `readers/` → `rows.py`.** A reader
  builds `Record`s, so `Record`, `to_record()` and the normalisers sit below
  the readers in `rows.py`; putting them back in `crm_ingest.py` is a cycle.
  `crm_ingest.py` re-exports the moved names, so patch them where they are
  read, not there.
- **`snapshot_routes.py` snapshots static assets too**, so a CSS edit shows as a
  difference. Compare per route key.
