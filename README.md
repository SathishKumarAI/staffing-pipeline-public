# staffing-pipeline

A job search worked as a pipeline: staffing firms, recruiters, roles, applications and a
plan for each day. It runs on your own computer. The data is one SQLite file, the API
answers on loopback only, and there is no account and no cloud.

## What it does

| Screen | For |
|---|---|
| Today | The day's plan: tasks by the hour, follow-ups that are due, practice |
| Board, Firms, Recruiters | 200 US staffing firms by tier; the recruiters at each, with every address and number |
| Roles, Applications | Open roles read from the firms' own job boards (Greenhouse, Lever, Ashby, SmartRecruiters); what you applied to, by stage |
| Journal, Practice, Network | A note per day; interview answers; people you met and when to follow up |
| Strategy, Insights | This week against its targets; the funnel and reply rates |
| Status, Playbook | Checklists for international students; sourced advice and templates |
| Settings | Level, degree, theme, and the import of LinkedIn's own data download |

Drafts, scores and resume checks run locally. An optional local model
(any OpenAI-compatible server on loopback, such as Ollama) suggests wording.
LinkedIn is never automated: a bookmarklet reads only the page you opened.

## Run it

With Docker:

```bash
docker compose up -d --build
```

Open <http://127.0.0.1:8040/>. The first start loads the 200 firms in `data/`.

Without Docker (Python 3.12):

```bash
pip install -e .
python -m staffing serve        # http://127.0.0.1:8010/
```

## The public demo

A copy with made-up data, for people to look at the screens:

```bash
docker compose build app
docker compose --profile demo up -d demo tunnel
docker compose logs tunnel | grep trycloudflare.com
```

`STAFFING_DEMO=1` builds sample data on each start and resets it every 24 hours. It
refuses every route that reads a local file, fetches the web, asks the model or takes an
upload. The tunnel is a free Cloudflare quick tunnel with a random address.

## The static demo on Cloudflare

View it: <https://staffing-pipeline-demo.sathishkumar786-ml.workers.dev>. It is
for looking only, with made-up data; nothing a visitor changes is saved. To use
the app, run your own copy (above).

To publish your own, free, with no computer left on:

```bash
python scripts/build_static_demo.py          # writes site/
npx wrangler login                           # once
npx wrangler deploy                          # wrangler.jsonc: a Worker serving site/
```

## Safety

- The API has **no auth**. It binds `127.0.0.1`, and Docker publishes it on
  `127.0.0.1` only. Do not change either.
- A request must name a loopback host, and another site may reach one route only
  (`/api/capture`, for the bookmarklet).
- Fetching the open web is one module (`src/staffing/research.py`): https only, public
  addresses only, robots honoured, one company per click.

## Checks

```bash
pytest tests -q
ruff check src tests scripts
node scripts/check_modules.mjs
```

## Layout

| Folder | Holds |
|---|---|
| `src/staffing/` | The API, the database and the rules; its `README.md` maps each change to a file |
| `src/staffing/routes/` | One file per group of routes |
| `web/` | The UI: HTML, CSS in `web/css/`, JavaScript modules in `web/js/`, no build step |
| `scripts/` | Importers and checks |
| `tests/` | One file per concern, named for the failure it catches |
| `data/` | The starter list of 200 firms |

## License

AGPL-3.0. See `LICENSE`.
