# `src/staffing/routes/` — one module per group of endpoints

Nothing here wires the app; `api.py` does. Each module exposes a `router(con)`; `workbook.py` takes the database path as well.

| Change | File |
|---|---|
| The recruiter list, filters and sorts, drop/restore, the CSV export, the bookmarklet's landing route | `contacts.py` |
| The company table, inline edits, adding a firm by hand, a firm's job board | `companies.py` |
| This week's picks, what is due, Friday's review | `queue.py` |
| Tasks, and ticking one done | `tasks.py` |
| The logged history of what actually happened | `interactions.py` |
| Today's plan as time blocks, `GET /api/plan` | `plan.py` |
| The Docs screen: the list, one doc, the handbook (`/api/library`) | `docs.py` |
| Your settings, read and changed (`/api/settings`) | `settings.py` |
| The journal: a day's done work and note, the streak (`/api/journal`) | `journal.py` |
| Status: your dates and checklist, ticking an item (`/api/status`) | `status.py` |
| Practice: today's pair, your answers, the counts (`/api/practice`) | `practice.py` |
| Network: connections, added and changed; follow-ups due (`/api/connections`) | `connections.py` |
| Strategy: the week's counts and the plan from your answers (`/api/strategy`) | `strategy.py` |
| Importing LinkedIn's data download, preview then apply (`/api/linkedin/archive`) | `linkedin.py` |
| My materials, the resume check and its kept job posts, the counts, the tracker CSV | `profile.py` |
| Open roles from the firms' job boards: refresh one board, search, rank by fit, a role to a task | `roles.py` (`refresh_board` and `add_listed_employers` are module-level, so `../daily.py` calls them too) |
| Where a firm sent you, and the refusal of a second firm for one client | `submissions.py` |
| Reading the activity log (writing it is `../activity.py`, called by `../api.py`) | `activity.py` |
| The insights figures | `insights.py` |
| News and careers-page lookups for a firm | `research.py` |
| The read-only imported CRM, and filing from it | `crm.py` |
| Reading pasted text: one person, or any of six kinds (`/api/paste/smart`) | `paste.py` |
| A tracked job, its stage and its interview rounds | `jobs.py` |
| Re-import and re-tier the whole list, a backup on request | `workbook.py` |
| Which modules `api.py` can mount (re-exports the modules only) | `__init__.py` |

## Traps this directory has already paid for

- **`__init__.py` re-exports the modules, not their `router` functions.**
  `from .queue import router as queue` shadows the submodule, so
  `import staffing.routes.queue` returns a function.
- **A literal path must be registered BEFORE a path parameter that could match
  it.** `/contacts/export.csv` under `/contacts/{pid}` is parsed as an integer
  id and fails. Same for `/crm/export.csv`. Both are pinned by tests.
- **An allow-listed value that is not on the list is a 400, never a default.**
  `FILTERS.get(name, "1 = 1")` answered 200 with every row for any name it did
  not know, so a typo showed wrong data with nothing saying so. These values are
  interpolated into SQL, which is why the allow-list exists; failing loudly is
  the other half of it. It applies to the **export** too, where a wrong filter
  outlives the screen that produced it.
- **A new route needs a sentence in `activity.WHAT`**, or the log names it by
  its function. A route that can change something is logged by `api.py`
  without any code in the route.
- **The catch-all `/{asset:path}` mounts last**, or it swallows every `/api/*`.
