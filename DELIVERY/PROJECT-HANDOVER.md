# Project Handover — RAM Competitor Flight Intelligence

Handover document for internal transfer of the project to the company.

**Handover date:** 2026-09-01
**Prepared for:** company technical staff taking ownership
**Document status:** reflects the code as delivered; everything asserted here
was read from the codebase or observed in a real execution. Anything not
verifiable from the project is marked `TODO — Requires confirmation`.

---

## 1. Project information

| Field | Value |
| ----- | ----- |
| **Project name** | RAM Competitor Flight Intelligence |
| **Version** | API reports `1.1.0` (`api.py`); no version file or git tags exist |
| **Purpose** | Automated daily monitoring of competitor airfares on routes RAM operates, delivered as an Excel/CSV report or a live browser dashboard |
| **Language / runtime** | Python 3.11 (3.11.9 verified) |
| **Key technologies** | FastAPI, Playwright/Chromium, BeautifulSoup4, Pydantic v2, SQLAlchemy 2.0, pandas, openpyxl, n8n (optional) |
| **Data source** | Kayak public search pages (scraped) |
| **Database** | SQLite (`database/ram_intel.db`), PostgreSQL-ready via `DATABASE_URL` |
| **External credentials** | **None** |
| **AI/LLM components** | **None** |
| **Delivery status** | Working system, verified end-to-end against the live Kayak site. Not yet production-hardened (no auth, single-process state, scraping is maintenance-sensitive) |

### What "working" means here

The following were executed successfully during handover preparation, against
the **live** Kayak site:

| Check | Result |
| ----- | ------ |
| Unit tests (`pytest tests -q`) | 17 passed |
| Live dashboard search CMN→CDG 2026-10-15 economy | completed in 18.1 s; 51 raw rows → 28 competitors + 20 RAM offers |
| Batch CLI run on `input/ram_flights_sample.csv` (2 flights, kayak) | completed in ~28 s; report written, 49 detail rows |
| n8n HTTP path (POST → poll → download) | completed after 5 polls / 20 s; .xlsx 8,393 bytes, .csv 2,427 bytes |
| Offline mock path (no network/browser) | completed; 3-sheet report generated |
| API input validation (bad IATA, past date, bad cabin) | all rejected with HTTP 400 and specific messages |

---

## 2. Scope

### Delivered

A complete, runnable system that:

1. Accepts a list of RAM flights (CSV or Excel, or a CSV string over HTTP).
2. Searches Kayak for each route/date/cabin using a real headless browser.
3. Parses and normalizes results into one typed schema.
4. Filters out RAM's own capacity and RAM-operated codeshares.
5. Deduplicates the same physical flight seen more than once.
6. Persists flights, jobs, and a price history to SQLite.
7. Produces a 3-sheet Excel report plus a flat CSV.
8. Additionally offers a live browser dashboard for ad-hoc single-route
   lookups, with print-to-PDF export.
9. Exposes HTTP endpoints so n8n can drive the batch pipeline.
10. Includes an n8n workflow implementing the full POST → poll → download
    cycle.

### Not delivered / out of scope

- Authentication, authorization, user accounts, or audit trail of who ran
  what.
- A scheduler or cron configuration (the n8n workflow uses a manual trigger).
- Hosting, reverse proxy, TLS, or containerization.
- Monitoring/alerting infrastructure beyond local log files.
- Data retention policy implementation.
- Multi-user concurrency (see limitation 8 below).
- Legal review of scraping terms of service (flagged in `docs/security.md`).

---

## 3. Delivered components

| Component | Location | Status |
| --------- | -------- | ------ |
| **Source code** | Project root (`api.py`, `main.py`, `config/`, `models/`, `scrapers/`, `parsers/`, `services/`, `utils/`, `web/`) | Complete |
| **n8n workflow** | `n8n_workflow.json` (copy in `workflows/`) | Complete, 8 nodes, no credentials, inactive on import |
| **HTTP API** | `api.py` — 8 endpoints | Complete |
| **Web dashboard** | `web/` (index.html, app.js, styles.css, logo + favicons) | Complete |
| **CLI** | `main.py` — `run`, `report`, `run-and-report`, `debug-scrape` | Complete |
| **Database schema** | `models/orm.py` — 5 tables | Complete, auto-created on first run |
| **Report generation** | `services/reporting_service.py` | Complete |
| **Configuration templates** | `.env.example`, `config/sources.yaml` | Complete |
| **Tests** | `tests/unit/` — 17 tests, 4 files | Complete, no network required |
| **Documentation** | This package: `README.md`, `PROJECT-HANDOVER.md`, `00-START-HERE.md`, `docs/` | Complete |
| **Logging** | `utils/logger.py` → `logs/app.log` | Complete |
| **AI/LLM components** | — | **None in this project** |

---

## 4. Dependencies

### Python packages

From `requirements.txt` (minimums, `>=`):

```
pandas>=2.2              openpyxl>=3.1         pydantic>=2.7
pydantic-settings>=2.3   SQLAlchemy>=2.0       alembic>=1.13
tenacity>=8.3            PyYAML>=6.0           beautifulsoup4>=4.12
lxml>=5.2

playwright>=1.44         # real (non-mock) scraping
fast-flights>=3.0.2      # Google Flights adapter only
fastapi>=0.111           # HTTP API
uvicorn>=0.30
python-multipart>=0.0.9
pytest>=8.2              # tests only
```

Note: `alembic` is declared but **no migration scripts exist** in the
project — schema changes are applied by `Base.metadata.create_all()` at
startup. `alembic` can be dropped or adopted; currently unused.

### System / external

| Dependency | Required | Notes |
| ---------- | -------- | ----- |
| Python 3.11+ | Yes | 3.11.9 verified |
| Chromium (via Playwright) | Yes for live data | `playwright install chromium`, ~150 MB |
| Outbound HTTPS to kayak.com | Yes for live data | — |
| n8n | No | Only if using the provided workflow |
| Node.js | No (unless self-hosting n8n) | — |

---

## 5. Required accounts & API credentials

**The system requires no API keys, no accounts, and no paid services.** It
reads publicly accessible search pages. There are no AI/LLM services
involved.

| Service | Purpose | Required | Credential needed | Who should own it |
| ------- | ------- | -------- | ----------------- | ----------------- |
| Kayak (`www.kayak.com`) | Sole verified flight-price data source | Yes | None — public pages, unauthenticated | n/a (no account) |
| Google Flights via `fast-flights` | Optional second source | No | None — uses an unofficial reverse-engineered endpoint | n/a |
| n8n instance | Optional workflow orchestration | No | None for this workflow — it uses plain HTTP Request nodes with no credential attached | **Company** (self-hosted or n8n Cloud account) |
| Python package index (PyPI) | Installing dependencies | Yes, at build time | None for public packages | Company (or an internal mirror) |
| Source code repository | Version control | Recommended | Repo access | **Company** |

### Explicit statement on credential ownership

There are **no personal API keys or personal accounts** embedded in this
project. Nothing in the delivered code authenticates as any individual, and
no credential needs to be transferred from the developer to the company.

Two things the company should own going forward, neither of which exists yet:

1. **The source code repository.** The delivered folder is **not** a git
   repository. The company should create one and make the first commit
   (see `docs/security.md` for the `.gitignore` that must be added first).
2. **The n8n instance**, if workflow orchestration is used. The workflow
   itself carries no credentials, so nothing needs re-authenticating — but
   wherever n8n runs becomes part of the company's infrastructure.

The only configuration value that changes between environments is
`API_BASE_URL` (where n8n can reach `api.py`). No secret is involved.

---

## 6. Deployment procedure

Full step-by-step instructions are in [`docs/setup.md`](docs/setup.md).
Summary:

```bash
# 1 — Prerequisites: Python 3.11+, outbound HTTPS
python -m venv .venv
.venv\Scripts\activate

# 2 — Install
pip install -r requirements.txt
pip install playwright
playwright install chromium

# 3 — Configure
copy .env.example .env          # then edit; see docs/configuration.md
#    and confirm active_sources in config/settings.py

# 4 — Verify the pipeline offline (no network)
#     set active_sources = ["mock"] in config/settings.py
python -m pytest tests -q                                   # expect 17 passed
python main.py run-and-report --input input/ram_flights_sample.csv

# 5 — Switch to live data
#     set active_sources = ["kayak"]

# 6 — Start the service
uvicorn api:app --host 127.0.0.1 --port 8000

# 7 — Verify
curl http://127.0.0.1:8000/health      # expect {"status":"ok","active_sources":["kayak"]}
```

Then open `http://127.0.0.1:8000/` and run one search.

### Running as a service

> `TODO — Requires confirmation`: the project contains **no** service
> definition, Dockerfile, systemd unit, or process-manager configuration.
> Running Uvicorn under a supervisor is a company-side task. Options:
> Windows Service (e.g. NSSM), systemd unit on Linux, or a container.
> Note limitation 8 — **run exactly one worker process**.

---

## 7. n8n configuration

The workflow (`n8n_workflow.json`) drives the batch pipeline. It has **8
nodes, zero credentials, and imports as inactive**.

### 7.1 Import

1. Open n8n → **Workflows** → **Add workflow** → **⋯** → **Import from File**.
2. Select `workflows/n8n_workflow.json`.
3. Workflow name: `RAM Competitor Flight Intelligence`.

`docs/setup.md` has screenshots-free, exact click paths and notes on node
type-version auto-adjustment.

### 7.2 Credentials to create

**None.** All three HTTP Request nodes use "None" authentication. No n8n
credential object is referenced anywhere in the workflow.

### 7.3 Nodes using credentials

None.

### 7.4 Environment variables to configure

| Variable | Where set | Purpose |
| -------- | --------- | ------- |
| `API_BASE_URL` | n8n → **Settings** → **Variables** | Base URL n8n uses to reach `api.py`. Referenced by all three HTTP nodes as `$vars.API_BASE_URL`, falling back to `http://localhost:8000` if unset. |

**Set this if n8n does not run on the same machine as `api.py`.** The default
`http://localhost:8000` only works when they are co-located. For n8n Cloud or
a different host, use a reachable URL or a tunnel — see `docs/security.md`
before exposing the API publicly.

### 7.5 Settings to change before first run

| Setting | Node | Default | Change to |
| ------- | ---- | ------- | --------- |
| Flight list | **Build RAM Flight List** | Hardcoded sample: `AT200,CMN,CDG,2026-07-15` / `AT250,CMN,MAD,2026-07-15` | **Replace with the real source** — Google Sheets, Airtable, a database query, or an email attachment. It must output `{ "csv_content": "<CSV text>" }` with header `Flight,Origin,Destination,Date`. |
| Output path | **Save Report To Disk** | `/data/ram_competitor_report_{{session_id}}.xlsx` | A path the n8n process can write to. `/data/` is n8n's conventional container path and may not exist. |
| Poll interval | **Wait Before Poll** | 5 seconds | Raise to 10–15 s for large flight lists. A real run is ~15 s per flight. |

> ### ⚠️ The shipped sample dates are already in the past
>
> The workflow ships with `2026-07-15` hardcoded. That date has passed.
>
> **This will not raise an error.** The batch endpoint
> (`POST /sessions/from-text`) does **not** validate that a date is in the
> future — only the dashboard endpoint (`POST /api/search`) does. Verified:
> submitting `2026-07-15` through the batch path is accepted and parses to
> two `RAMFlight` rows with no warning.
>
> So running the workflow unchanged produces a **green execution and an empty
> report** — the scraper runs, finds nothing for a date that has already
> happened, and reports zero competitors. It looks like success.
>
> Replace the dates with current future dates before the first real run.

### 7.6 Activate

Toggle **Active** (top-right) on. The workflow will not run on a schedule —
it uses a **Manual Trigger**, so activation only makes it available for
manual and (if you add one) scheduled execution.

To schedule it, replace **Manual Trigger** with a **Schedule Trigger** node
and set the cron expression.

### 7.7 Test execution

1. Ensure `api.py` is running and `/health` responds.
2. Open the workflow → **Execute Workflow** (bottom-right).
3. Watch the nodes light up. The **Check Status → Is Done? → Wait Before
   Poll** loop is intentional polling; it may cycle several times.
4. Expected: **Save Report To Disk** completes green, and the .xlsx appears
   at the configured path.

Reference timing from handover testing: **5 polls / 20 seconds** for a
one-flight list.

### 7.8 Workflow stages (what each part does)

| Stage | Node(s) | Purpose |
| ----- | ------- | ------- |
| **Input assembly** | Manual Trigger → Build RAM Flight List | Produces the flight list as CSV text. This is the only node a company needs to customize. |
| **Job submission** | Start Session | `POST /sessions/from-text` with `{"csv_content": "..."}`. Returns a `session_id` and returns immediately — it does not wait for the scrape. |
| **Polling loop** | Wait Before Poll → Check Status → Is Done? | Sleeps 5 s, then `GET /sessions/{id}`. If `status == "running"` it loops back to Wait; otherwise it proceeds. **This cycle is deliberate — do not "fix" it.** |
| **Result retrieval** | Fetch Report | `GET /sessions/{id}/report`, configured with `responseFormat: file` so n8n treats the body as binary rather than trying to parse it as text. |
| **Persistence** | Save Report To Disk | Writes the binary to disk as `ram_competitor_report_<session_id>.xlsx`. |

---

## 8. Verification

How the company confirms the system works after deployment.

### 8.1 Automated

```bash
python -m pytest tests -q
```

Expected: `17 passed`. These tests need no network and no browser.

### 8.2 Service reachability

```bash
curl http://127.0.0.1:8000/health
```

Expected: `{"status":"ok","active_sources":["kayak"]}`

```bash
curl http://127.0.0.1:8000/api/config
```

Expected: `active_sources: ["kayak"]` and four cabins listed.

### 8.3 Offline pipeline check

Set `active_sources = ["mock"]`, run:

```bash
python main.py run-and-report --input input/ram_flights_sample.csv
```

Expected: a 3-sheet .xlsx in `output/reports/`. Confirms the whole pipeline
without depending on Kayak being available.

### 8.4 Live single-route check (dashboard)

Open `http://127.0.0.1:8000/`, enter `CMN` / `CDG` / a date ~6 weeks out /
Economy, press Search.

Expected within ~20–60 s:

- 3 KPI cards: route, cheapest competitor, delta vs you.
- A table with 9 columns, sorted cheapest first.
- Cabin column reading `Economy Cabin` on every row.
- Baggage cells showing a count plus `incl.` / `extra` / `not allowed` /
  `unknown`.

### 8.5 Live batch check (n8n path)

Run the n8n workflow (or the curl sequence in `docs/setup.md`). Expected:
green execution, and a non-empty .xlsx with 3 sheets.

### 8.6 Accuracy spot-check (important)

Automated checks prove the pipeline runs; they do not prove the numbers are
right. Before trusting output, manually verify 3–5 rows:

1. Open <https://www.kayak.com/flights/CMN-CDG/2026-10-15> in a browser
   (substitute the route/date you searched).
2. Compare a few rows against the report: airline, departure time, price.
3. Allow small price differences — **fares move between scrapes**. A price
   that moved a few percent is normal drift; a price that is wrong by an
   order of magnitude, or an airline/time that does not exist on the page,
   indicates a parser problem.

Record what you checked. Repeat after any Kayak layout change or parser
update.

---

## 9. Known limitations

1. **Scraping is fragile by nature.** Kayak changes markup without notice.
   Selectors are centralized in `config/sources.yaml` for fast repair, but
   someone must monitor and fix them. This is the single largest ongoing
   maintenance cost.
2. **Bot detection is normal operation.** Expect intermittent captchas and
   rate limits. Handled by retry/backoff and a circuit breaker (trips after
   5 consecutive failures on one source, disabling it for the rest of the
   run).
3. **No flight numbers available.** Kayak's collapsed rows never expose them.
   The report's `Flight #` column is empty by data limitation, not a bug.
   Dedup keys on itinerary (times + stops) instead.
4. **Confidence 0.8 is normal.** Scoring deducts 0.2 for a missing flight
   number, which is always missing from Kayak. Treat 0.8 as the ceiling, not
   a warning. Rows below 0.5 are highlighted amber in Excel.
5. **Cabin is a search-level parameter.** Kayak returns one cabin per search.
   The cabin column reports what was requested.
6. **Baggage has real gaps.** "Fee unknown" is common; shown as `unknown`
   rather than guessed.
7. **No currency conversion.** Mixed-currency result sets are flagged, not
   converted.
8. **Single-process, in-memory job state.** `_jobs` and `_searches` in
   `api.py` are plain dicts. **Run exactly one worker process** or polling
   breaks. Restarting loses all job state (completed reports on disk
   survive).
9. **No authentication.** Anything that can reach port 8000 can use the API
   and dashboard. See `docs/security.md`.
10. **Exact-IATA matching only.** No nearby-airport logic (ORY ≠ CDG).
11. **Google Flights adapter is unverified** — misses results and has
    returned implausible prices. `main.build_adapters()` prints a loud
    warning if enabled. Not for decision use without cross-checking.
12. **No migrations.** Schema is created by `create_all()`; there is no
    upgrade path for an existing database if models change.
13. **Unbounded local artifacts.** `output/raw_captures/`, `output/reports/`,
    `input/upload_*.csv`, and `logs/` grow without limit. See
    `docs/maintenance.md` and `docs/security.md`.
14. **Timezone handling is naive.** `combine_date_and_clock_time` produces
    naive datetimes from the site's local clock strings; no timezone is
    attached.

---

## 10. Future improvements

Ordered by practical value, all grounded in what the code actually does today.

**Reliability**

1. **Selector-health monitoring.** A daily canary search that asserts a
   minimum row count and alerts on zero rows, so layout breakage is found by
   the system rather than by a user noticing an empty report.
2. **Persist job state.** Move `_jobs`/`_searches` from in-memory dicts into
   `StorageService` — removes the single-worker constraint and survives
   restarts.
3. **Parser regression tests against saved fixtures.** `tests/fixtures/` is
   currently empty. Committing a few sanitized Kayak HTML captures would let
   parser changes be tested without hitting the live site.

**Capability**

4. **Real flight numbers.** Would require expanding each Kayak result row and
   scraping the detail view — significantly slower, but would enable true
   per-flight dedup and historical tracking.
5. **Nearby-airport matching.** An airport-group table so ORY counts against
   CDG.
6. **Scheduled execution.** Replace the n8n Manual Trigger with a Schedule
   Trigger, or add a cron/APScheduler entry.
7. **Price-trend reporting.** `historical_prices` is already populated but
   nothing reads it. A trend sheet would be a small addition.

**Production hardening**

8. **Authentication.** At minimum, put the service behind a reverse proxy
   with auth, or add an API-key middleware.
9. **Alembic migrations.** `alembic` is already a dependency but unused.
10. **Containerization.** A Dockerfile would remove environment drift.
11. **Structured log shipping.** Logs are already JSON-lines, ready for an
    aggregator.
12. **Retention policy + cleanup job** for reports, captures, and uploads.

---

## 11. Security / credentials

Full detail in [`docs/security.md`](docs/security.md). Summary of the audit
performed during handover:

### Audit result

| Finding | Severity | Detail |
| ------- | -------- | ------ |
| Application source code contains no secrets | ✅ Clean | Scanned `.py`, `.yaml`, `.json`, `.js`, `.html`, `.css`, `.md`, `.txt`, `.example` for `api_key`, `secret`, `token`, `password`, `bearer`, `authorization`, `private_key`, `sk-*`, `ghp_*`, `xox*-`. **Zero matches.** |
| n8n workflow contains no credentials | ✅ Clean | 0 `credentials` blocks; all HTTP nodes use "None" auth. Only URL is the configurable `$vars.API_BASE_URL` / `http://localhost:8000`. |
| `.env` file | ✅ Absent | Only `.env.example` exists, containing placeholders. |
| **Captured Kayak pages contain third-party session tokens** | ⚠️ **Medium** | `output/raw_captures/*.html` (229 files, of which **106** were found to embed them) contain Kayak's own `utoken`, `sessionId`, and `formToken` values from automated browsing sessions. These are not our credentials, but they are real third-party session tokens sitting on disk in plaintext, and they are not expired by any property we control. **Action: delete the directory and add it to `.gitignore` before the code enters version control.** |
| **No `.gitignore` existed** | ⚠️ **High** (now mitigated) | The project is not a git repository. Counted on 2026-09-01, committing as-is would have put into history: the SQLite database (126,976 bytes of real scraped competitor data), **29** uploaded input CSVs, **66** generated reports, **229** raw HTML captures (106 with embedded session tokens), and **8** log files. **Action taken: a `.gitignore` is in place** at the project root, in `source/` within this package, and at this package's top level. Verify with `git status --ignored` before the first commit — it has not been exercised, because the project is still not a git repository. |
| Database contains real scraped data | ⚠️ Low | `database/ram_intel.db` (126,976 bytes ≈ 124 KB, measured 2026-09-01) holds competitor flight records and price history. Not secret, but is operational data that does not belong in source control. |
| No authentication on the API | ⚠️ **High** | Anyone reaching port 8000 can trigger scrapes, read competitor data, and download reports. Acceptable only on a trusted internal network. See `docs/security.md`. |
| Uploaded input files retained indefinitely | ⚠️ Low | `input/upload_*.csv` (28 files) persist with no cleanup. |

**No secret values are reproduced anywhere in this delivery package.**

### Data sent to external services

- **Outbound:** search requests to `www.kayak.com` — origin, destination,
  date, cabin, and a standard browser user-agent. **No company credentials,
  no passenger data, no payment data, and no RAM internal pricing are sent.**
- **Inbound:** nothing is received from third parties except public search
  results.
- **No telemetry, no analytics, no third-party error reporting.**

---

## 12. Final deployment checklist

```
PREPARATION
☐ Source code delivered                       (project folder / repo)
☐ n8n workflow exported                       (workflows/n8n_workflow.json)
☐ Dependencies documented                     (requirements.txt + README § Technology stack)
☐ Environment variables documented            (.env.example + docs/configuration.md)
☐ Required external services identified       (Kayak public pages — no account needed)
☑ .gitignore created                          ✅ project root + source/ + package root
☐ .gitignore verified with `git status --ignored`  ⚠️ not exercised — project is not yet a repo
☐ output/raw_captures/ purged or ignored      ⚠️ ignored by the new .gitignore; not yet deleted (229 files, 106 with tokens)

CREDENTIALS
☐ No API keys required anywhere              ✅ confirmed — none exist
☐ No personal accounts required              ✅ confirmed — none are used
☐ n8n credentials configured                 ✅ n/a — workflow uses no credentials
☐ API_BASE_URL set in n8n                     ☐ required if n8n is not on the same host
☐ Company owns the code repository           ☐ company action — repo does not exist yet

DEPLOYMENT
☐ Python 3.11+ installed
☐ Virtual environment created
☐ pip install -r requirements.txt
☐ playwright install chromium                ☐ required for live data
☐ .env created from .env.example             ☐ optional — defaults work
☐ active_sources set in config/settings.py   ☐ "mock" for offline test, "kayak" for live
☐ Service started (uvicorn)                  ⚠️ single worker only
☐ n8n workflow imported                      ☐ if used
☐ n8n workflow activated                     ☐ if used

VALIDATION
☐ pytest tests -q → 17 passed
☐ GET /health → {"status":"ok",...}
☐ Offline mock run produced a 3-sheet report
☐ Live dashboard search returned rows
☐ n8n test execution completed green          ☐ if used
☐ 3–5 rows manually cross-checked against kayak.com
☐ Error handling verified (bad IATA / past date → HTTP 400)
☐ Company confirms expected behavior
```

---

## 13. Final deployment readiness summary

### Current status

**Ready to run.** The system is complete and was verified end-to-end against
the live Kayak site during handover: 17/17 unit tests pass, a live dashboard
search returned 28 competitors + 20 RAM offers in 18 seconds, a batch CLI run
produced a 49-row report, and the full n8n HTTP path (POST → poll → download)
completed in 20 seconds.

**Not production-hardened.** No authentication, single-process in-memory job
state, no migrations, no service definition, no monitoring, and no version
control (the project is not a git repository; a `.gitignore` has been
written but not exercised, and debug artifacts containing third-party
session tokens are still sitting in the working tree).

What is genuinely done: the pipeline, the adapters, the API, the dashboard,
the n8n workflow, the reporting, the tests, and this documentation.

What is not: everything that turns a working program into an operated
service.

### Company-provided requirements

| Item | Needed for | Blocking? |
| ---- | ---------- | --------- |
| A host (VM or workstation) with Python 3.11+ and outbound HTTPS to kayak.com | Any live operation | **Yes** |
| Git repository with the recommended `.gitignore` applied before first commit | Version control, team work | **Yes, if the code is to be shared** |
| Decision on where n8n runs (self-hosted vs n8n Cloud) and `API_BASE_URL` accordingly | Workflow orchestration | Only if n8n is used |
| Service supervision (systemd unit, Windows Service, or container) | Unattended operation | Only for unattended operation |
| Network placement — is port 8000 confined to a trusted internal segment? | Safe operation given no auth | **Yes, until auth is added** |
| Named owner for selector maintenance | Keeping Kayak parsing working | **Yes** — this is the top ongoing cost |
| Legal/compliance sign-off on scraping Kayak | Operating within terms of service | **Yes — must be obtained by the company** |

### Credentials required

**None.** No API keys, no accounts, no paid services, no LLM/AI services.
The only environment variable that varies by deployment is `API_BASE_URL`,
and it is a URL, not a secret.

Nothing needs to be transferred, rotated, or re-owned from the developer.

### Deployment steps remaining

1. Provision the host; install Python 3.11+ and dependencies.
2. `playwright install chromium`.
3. Verify the `.gitignore` (created, not yet exercised); purge
   `output/raw_captures/`.
4. Create the repository, run `git status --ignored` to confirm nothing
   sensitive is staged, and commit.
5. Create `.env` from `.env.example` (optional — defaults work).
6. Set `active_sources = ["kayak"]`.
7. Start Uvicorn with **one** worker.
8. Import the n8n workflow; set `API_BASE_URL`; replace the hardcoded flight
   list in **Build RAM Flight List** with the real source; set the output
   path in **Save Report To Disk**.
9. Activate the workflow; run one test execution.
10. Spot-check 3–5 rows against kayak.com.
11. Add service supervision and (if needed) a Schedule Trigger.

### Known limitations the company must accept

- Kayak markup changes will break parsing periodically; someone must own
  fixing selectors in `config/sources.yaml`.
- Flight numbers are unobtainable from Kayak's result rows — the `Flight #`
  column will stay empty and confidence will cap at 0.8.
- Intermittent captchas and rate limits are normal, not failures.
- No authentication — the service must sit on a trusted network until auth
  is added.
- One worker process only.
- Prices move constantly; reports are point-in-time snapshots.
- Scraping Kayak's terms-of-service position needs company legal review.

### Recommended next steps

**Immediately (before any real use)**

1. Run `git status --ignored` against the new `.gitignore`, then commit
   the code to a company repository.
2. Purge `output/raw_captures/` (229 files, 106 containing third-party
   session tokens), `input/upload_*.csv` (29 files), and the shipped
   `database/ram_intel.db`.
3. Confirm the service is not exposed beyond a trusted network.
4. Obtain legal/compliance sign-off on scraping.

**First week**

5. Deploy to the target host; run the validation checklist end to end.
6. Replace the n8n hardcoded flight list with the real RAM schedule source.
7. Name an owner for selector maintenance and book a recurring check.
8. Set up retention/cleanup for reports, captures, and logs.

**First month**

9. Add a daily canary that alerts when a search returns zero rows.
10. Persist job state in the database to lift the single-worker constraint.
11. Add authentication or a reverse proxy with auth.
12. Commit sanitized HTML fixtures and build parser regression tests.
13. Consider the higher-value capability items in §10 (flight numbers,
    nearby-airport matching, price-trend reporting off the already-populated
    `historical_prices` table).
