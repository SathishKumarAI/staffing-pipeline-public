# `src/staffing/` — the package

**Read the table, not the code.** It answers "my change goes where?" in one
line. Every file's own docstring then says what it owns and what it does not.

| Change | File |
|---|---|
| A tier rule, a status, the follow-up interval, a path, a screen name, a drop reason, the daily read's window and role words | `constants.py` |
| The package docstring and `__version__` | `__init__.py` |
| What `python -m staffing` runs. Its `__main__` guard is needed: a spawned worker imports it again | `__main__.py` |
| Which tier a firm gets, or which firms this week picks | `tiers.py` |
| The shape of the database, a migration, backups | `db/schema.py` |
| SQL that more than one caller needs (a route's own SQL sits in that route) | `db/queries.py` |
| A captured profile becoming a recruiter, or what counts as identity | `contacts.py` |
| Reading pasted text — a profile, a signature, a job post | `paste.py` |
| What an outreach draft says | `outreach.py` (and `docs/OUTREACH.md` for why) |
| Job-post keywords, found or missing in the resume; the facts a recruiter's message states | `ats.py` |
| Turning the resume file into text; which file types are allowed | `resumefile.py` |
| The list of direct employers with a checked job board | `employers.py` |
| The activity log: what an entry holds, the table and the file | `activity.py` |
| What a pasted reply proposes: a step and a day | `replyread.py` |
| Which kind of thing was pasted, and reading several people, several firms, a job post | `pastekinds.py` |
| One pay figure as the W2 salary it is roughly worth | `payterms.py` |
| The day plan: what goes first, the clock, practice, the weekday pattern | `dayplan.py` (minutes in `constants.py` `PLAN_*`) |
| Resume wording from the local model, each line checked against the resume | `tailor.py` |
| Fetching a board's roles, with or without descriptions | `postings.py` |
| Fetching anything off the open web — guards, news, careers pages | `research.py` |
| Job-board fetchers (Greenhouse, Lever, Ashby, SmartRecruiters) | `postings.py` |
| Asking the local model about a role | `scoring.py` |
| Reading the .xlsx workbook | `importer.py` |
| Reading serai's JSON output in as companies | `serai.py` |
| Reading the imported recruiter CRM | `crm.py` |
| CORS, the error shape, static files, which paths are screens | `api.py` |
| A command-line verb (`import`, `serai`, `lists`, `serve`, `dev`, `daily`, `schedule`) | `cli.py` |
| Reading LinkedIn's Company Follows or the employers-by-major workbook; the firm name key | `firmlists.py` |
| Which docs the Docs screen lists, their order, and the handbook file | `handbook.py` |
| Reading LinkedIn's data download (.zip): connections, follows, applications, saved jobs | `linkedinarchive.py` |
| The public demo: sample data, refused routes, allowed hostnames | `demo.py` |
| A setting: its default, its allowed values, what a job level drops (the one defaults file) | `settings.py` |
| The work-status dates (OPT window, unemployment days left, STEM OPT window) and which checklist items apply | `studentstatus.py` (the items' words and sources: `web/checklist.json`) |
| A doc's Markdown as safe HTML | `mdhtml.py` |
| What the daily read does, and when it runs | `daily.py` (the window is `DAILY_WINDOW` in `constants.py`) |
| An HTTP route | `routes/` — see its own README |

## Rules that hold across this package

- **`paste.py` has no network import, and that is the guarantee.** It reads text
  you already had on screen. An import that can fetch turns a reader into a
  scraper, which is the line LinkedIn's terms draw.
- **`research.py` is the only door to the open web.** https only, global
  addresses only, robots honoured, one redirect with the destination re-checked,
  a 2 MB ceiling that **fails** rather than returning what fits, one company per
  click and never a batch.
- **SQL lives in `db/` and in the route that owns the endpoint.** `db/queries.py`
  holds what more than one caller needs; a route's own statements sit beside
  it. Outside `db/` and `routes/`, only `contacts.py`, `crm.py`, `activity.py`,
  and the entry modules `daily.py` and `cli.py` (one count after an import)
  touch the database. Measured in [`docs/LAYOUT.md`](../../docs/LAYOUT.md).
- **The model is local and optional.** With nothing listening, every other route
  still answers 200 and scoring answers 503 with the reason. A model that does
  not answer in JSON is an error, never a number.
- **Never guess a job-board slug from a domain**, and never automate LinkedIn.
