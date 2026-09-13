# Setup Guide

Complete setup from a clean machine. Every command below was executed
successfully on the delivered system.

**Platform note:** verified on **Windows 10/11** with Python 3.11.9. Commands
are shown in Windows form with the Linux/macOS equivalent noted.

---

## 1. Prerequisites

| Requirement | Version | Why |
| ----------- | ------- | --- |
| Python | 3.11 or newer (3.11.9 verified) | Runtime |
| pip | bundled with Python | Package install |
| Outbound HTTPS | to `www.kayak.com` | Live scraping |
| Disk | ~700 MB | ~150 MB Chromium + ~400 MB venv + artifacts |
| RAM | 4 GB+ | Chromium needs headroom |

Optional:

| Requirement | Needed for |
| ----------- | ---------- |
| n8n (any recent version) | Running the provided workflow |
| Node.js 18+ | Self-hosting n8n only — **not** needed for this project |

> `TODO — Requires confirmation`: target OS for company deployment. Linux and
> macOS are expected to work (platform-neutral Python) but were **not**
> tested.

---

## 2. Required software installation

### Python

Download from <https://www.python.org/downloads/> (3.11.x recommended).

**During install on Windows, tick "Add Python to PATH."**

Verify:

```bash
python --version
# Expected: Python 3.11.x  (or newer)
```

### Git (recommended)

<https://git-scm.com/downloads> — needed to create the repository described
in `docs/security.md`.

---

## 3. Dependency installation

```bash
# From the project root
cd path\to\ram-competitor-intel

# Create the virtual environment
python -m venv .venv

# Activate it
.venv\Scripts\activate                 # Windows
# source .venv/bin/activate            # Linux / macOS

# You should now see (.venv) in your prompt

# Install Python dependencies
pip install -r requirements.txt
```

This installs: pandas, openpyxl, pydantic, pydantic-settings, SQLAlchemy,
alembic, tenacity, PyYAML, beautifulsoup4, lxml, playwright, fast-flights,
fastapi, uvicorn, python-multipart, pytest.

### Install the browser

The Kayak scraper drives a real Chromium via Playwright:

```bash
pip install playwright
playwright install chromium
```

`playwright install chromium` downloads ~150 MB. **This is mandatory for live
scraping** — without it the Kayak adapter raises `FatalError: Playwright is
not installed`.

> Behind a corporate proxy? Set `HTTPS_PROXY` / `HTTP_PROXY` before running
> `playwright install`.

### Verify installation

```bash
python -c "import fastapi, playwright, bs4, pandas, sqlalchemy, yaml; print('core imports OK')"
```

---

## 4. Environment setup

```bash
copy .env.example .env          # Windows
# cp .env.example .env          # Linux / macOS
```

Then edit `.env` if you need to change defaults. **All values are optional** —
every setting has a working default in `config/settings.py`.

See [`configuration.md`](configuration.md) for the full parameter table.

### Where the directories come from

`config/settings.py` creates these automatically on import, so you do not
need to:

```
input/                  RAM flight list files
output/reports/         Generated .xlsx + .csv
output/raw_captures/    Debug HTML/screenshots
logs/                   app.log
database/               ram_intel.db
```

The SQLite database file and all tables are created on first run.

---

## 5. Environment variables

Minimal `.env` — the defaults are fine for most deployments:

```env
DATABASE_URL=sqlite:///database/ram_intel.db
LOG_LEVEL=INFO
PLAYWRIGHT_HEADLESS=true
MAX_RETRIES_PER_JOB=3
JOB_TIMEOUT_SECONDS=45
```

> **Note:** `active_sources` (which sources run) is **not** set via `.env`.
> pydantic-settings does not parse a comma-separated string into a list
> field without a custom parser, so it is set directly in
> `config/settings.py`. This is a known rough edge — see
> `docs/maintenance.md` if you want to make it env-driven.

---

## 6. Choosing which sources run

Edit `config/settings.py`:

```python
active_sources: list[str] = ["kayak"]     # live scraping (default)
# active_sources: list[str] = ["mock"]    # offline fixtures, no network
# active_sources: list[str] = ["mock", "kayak"]   # both
```

| Value | Behaviour |
| ----- | --------- |
| `["mock"]` | Deterministic fixture data. No network, no browser. Proves the pipeline. |
| `["kayak"]` | **Live scraping.** Default and the verified source. |
| `["google_flights"]` | Works, but **unverified** — prints a loud warning. Not for decisions. |

---

## 7. First verification — offline (recommended first step)

Confirms the whole pipeline before depending on Kayak.

```bash
# 1. Set the mock source (edit config/settings.py)
#    active_sources: list[str] = ["mock"]

# 2. Run the unit tests (no network, no browser needed)
python -m pytest tests -q
# Expected: 17 passed

# 3. Run the pipeline end to end
python main.py run-and-report --input input/ram_flights_sample.csv
```

Expected output:

```
Session completed: <uuid>
Report written to: D:\...\output\reports\competitor_report_<id>.xlsx
```

Verify the report has three sheets:

```bash
python -c "import pandas as pd; print(pd.ExcelFile(r'output/reports/<your-file>.xlsx').sheet_names)"
# Expected: ['Competitor Overview', 'Competitor Detail', 'Run Summary']
```

**Then switch back to live data:**

```python
active_sources: list[str] = ["kayak"]
```

---

## 8. Running the project

Three ways, all sharing the same pipeline.

### 8.1 CLI (batch)

```bash
# Run a session
python main.py run --input input/ram_flights_sample.csv

# Generate a report for an existing session
python main.py report --session-id <session-id>

# Both in one go
python main.py run-and-report --input input/ram_flights_sample.csv

# Diagnose a parsing problem (scrape+parse only, no storage)
python main.py debug-scrape --input input/ram_flights_sample.csv --source kayak --limit 1
```

Measured timing: the 2-flight sample takes **~28 seconds** with live Kayak.

### 8.2 HTTP API + dashboard

```bash
uvicorn api:app --host 127.0.0.1 --port 8000
```

Then:

- **Dashboard:** open <http://127.0.0.1:8000/>
- **API docs:** <http://127.0.0.1:8000/docs> (FastAPI's interactive docs)

> **Run exactly one worker.** Job state is in-memory, so
> `uvicorn --workers 2` breaks polling. Do not add `--workers`.

To bind beyond localhost (needed when n8n runs elsewhere):

```bash
uvicorn api:app --host 0.0.0.0 --port 8000
```

**Only do this on a trusted network** — there is no authentication. See
`docs/security.md`.

### 8.3 n8n (workflow orchestration)

See §10 below.

---

## 9. API endpoint reference

| Method | Endpoint | Purpose |
| ------ | -------- | ------- |
| GET | `/health` | Reachability check |
| POST | `/sessions/from-text` | **Recommended for n8n.** Start a batch run with the flight list as a JSON string |
| POST | `/sessions` | Start a batch run with a file upload (multipart) |
| GET | `/sessions/{job_id}` | Poll until `status` is `completed` or `failed` |
| GET | `/sessions/{job_id}/report` | Download the report (`?format=xlsx` or `?format=csv`) |
| GET | `/api/config` | Which sources are active, and the cabin list |
| POST | `/api/search` | Start a live dashboard search |
| GET | `/api/search/{job_id}` | Poll a dashboard search |

### Quick manual test with curl

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok","active_sources":["kayak"]}
```

Start a batch session:

```bash
curl -X POST http://127.0.0.1:8000/sessions/from-text ^
  -H "Content-Type: application/json" ^
  -d "{\"csv_content\":\"Flight,Origin,Destination,Date\nAT200,CMN,CDG,2026-11-20\n\"}"
```

*(Linux/macOS: replace `^` with `\`)*

Response: `{"session_id":"<uuid>","status":"running"}`

Poll:

```bash
curl http://127.0.0.1:8000/sessions/<session_id>
# {"session_id":"...","status":"completed","error":null,"report_ready":true}
```

Download:

```bash
curl -o report.xlsx http://127.0.0.1:8000/sessions/<session_id>/report?format=xlsx
```

### Input validation (verified responses)

| Bad input | Response |
| --------- | -------- |
| `"origin":"CMNX"` | 400 `origin must be a 3-letter IATA code, got 'CMNX'` |
| `"date":"15/10/2026"` | 400 `date must be YYYY-MM-DD, got '15/10/2026'` |
| `"date":"2020-01-01"` | 400 `date must not be in the past: 2020-01-01` |
| `"cabin":"luxury"` | 400 `cabin must be one of ['business', 'economy', 'first', 'premium_economy'], got 'luxury'` |
| origin == destination | 400 `Origin and destination must differ` |
| `date` key omitted entirely | 400 FastAPI/Pydantic body error: `[{"type":"missing","loc":["body","date"],"msg":"Field required", ...}]` |
| Unknown job id | 404 `No search found with id <id>` / `No session found with id <id>` |

Two behaviours worth knowing, both verified against the running service:

- **The request field is `date`, not `flight_date`.** `flight_date` is the
  name used *inside* the stored job record (`GET /api/search/{job_id}` →
  `query.flight_date`) and in the pipeline's domain models. A request body
  that sends `flight_date` is rejected with the "Field required" error
  above, because Pydantic sees `date` as missing.
- **Lowercase IATA codes are accepted and normalised** (`.strip().upper()`),
  so `"cmn"` → `"CMN"` and the search runs. Only malformed codes are
  rejected.

---

## 10. n8n setup

### 10.1 Install n8n (skip if you already have it)

```bash
npm install -g n8n
n8n start
# Opens on http://localhost:5678
```

Or use n8n Cloud. Nothing in this workflow is version-specific beyond node
type versions, which n8n auto-adjusts on import.

### 10.2 Import the workflow

1. n8n → **Workflows** → **Add workflow**
2. Click **⋯** (top-right) → **Import from File**
3. Choose `workflows/n8n_workflow.json`
4. Save

The workflow imports as **inactive** (`"active": false`).

> Node type versions (`httpRequest` 4.2, `if` 2.2, `code` 2, `wait` 1.1)
> match a recent n8n release. If a node shows a warning icon after import,
> open it and re-check its settings against §10.4 rather than assuming it is
> broken.

### 10.3 Set the API base URL

n8n → **Settings** → **Variables** → add:

| Name | Value |
| ---- | ----- |
| `API_BASE_URL` | Wherever n8n can reach `api.py` — e.g. `http://192.168.1.50:8000` |

All three HTTP nodes use `$vars.API_BASE_URL` with a fallback to
`http://localhost:8000`. If n8n runs on the same machine, you can skip this.

> If n8n is in the cloud and `api.py` is on-premises, you need a tunnel or
> an inbound firewall rule. See `docs/security.md` — the API has **no
> authentication**.

### 10.4 Configure the nodes

**Build RAM Flight List** (Code node) — **you must change this.**

Current content:

```javascript
const csv = `Flight,Origin,Destination,Date
AT200,CMN,CDG,2026-07-15
AT250,CMN,MAD,2026-07-15
`;

return [{ json: { csv_content: csv } }];
```

> ⚠️ **`2026-07-15` is in the past.** Do not run the workflow with these
> dates. The batch endpoint does **not** reject past dates, so you will get
> a green execution and an empty report rather than an error. See
> [troubleshooting.md](troubleshooting.md) §5.

Replace with your real source (and current future dates). It must produce
`{ "csv_content": "<CSV text with header Flight,Origin,Destination,Date>" }`.
Options: a Google Sheets node, an Airtable node, a database query, or an
email attachment — any of them feeding a Code node that assembles the string.

**Save Report To Disk** — change the output path:

```
/data/ram_competitor_report_{{ $('Start Session').item.json.session_id }}.xlsx
```

`/data/` is n8n's conventional container path and may not exist in your
deployment. Change it to a writable directory.

**Wait Before Poll** — 5 seconds. Raise to 10–15 s if your flight lists are
large (a live run is ~15 s per flight).

### 10.5 Credentials

**None required.** All HTTP Request nodes use **None** authentication. No
credential object is referenced anywhere in the workflow.

### 10.6 Activate

Toggle **Active** (top-right) to on.

The workflow uses a **Manual Trigger**, so activating does not schedule it.
To schedule: delete **Manual Trigger**, add a **Schedule Trigger**, set the
cron expression, and connect it to **Build RAM Flight List**.

### 10.7 Test execution

1. Confirm `api.py` is running: `curl http://<host>:8000/health`
2. Open the workflow → **Execute Workflow**
3. Watch the nodes execute. The **Is Done? → Wait Before Poll** loop cycles
   several times — **this is intentional polling, not a mistake.**
4. **Save Report To Disk** should finish green.

Reference: a 1-flight list completed after **5 polls / 20 seconds**, producing
an 8,393-byte .xlsx.

---

## 11. Verification checklist

Confirm each of these after setup:

```bash
# 1. Tests
python -m pytest tests -q
# Expected: 17 passed

# 2. Service up
curl http://127.0.0.1:8000/health
# Expected: {"status":"ok","active_sources":["kayak"]}

# 3. Config
curl http://127.0.0.1:8000/api/config
# Expected: active_sources ["kayak"], 4 cabins

# 4. Offline pipeline (with active_sources = ["mock"])
python main.py run-and-report --input input/ram_flights_sample.csv
# Expected: 3-sheet report in output/reports/

# 5. Live dashboard
#    Open http://127.0.0.1:8000/, search CMN -> CDG on a date ~6 weeks out
#    Expected within ~20-60s: rows with airline, times, stops, price, bags

# 6. Live batch
python main.py run-and-report --input input/ram_flights_sample.csv
# Expected: ~28s for 2 flights, report written

# 7. n8n (if used)
#    Execute the workflow; expect a green run and a file on disk
```

### Final step — manual accuracy check

Automated checks prove the pipeline runs, not that the numbers are right.
Before trusting output:

1. Open <https://www.kayak.com/flights/CMN-CDG/2026-10-15> (your route/date).
2. Compare 3–5 rows against your report: airline, departure time, price.
3. Small price differences are normal — **fares move between scrapes**. A
   wrong-order-of-magnitude price, or an airline/time absent from the page,
   indicates a parser problem.

Repeat after any Kayak layout change.

---

## 12. What is not set up by this guide

| Item | Status |
| ---- | ------ |
| Running Uvicorn as a service | **Not configured** — no systemd unit, Windows Service, or Dockerfile exists |
| TLS / reverse proxy | **Not configured** |
| Authentication | **Not implemented** in the application |
| Monitoring / alerting | Local log files only |
| Automated backups | None |
| Log/artifact retention | None — directories grow unbounded |
| Database migrations | None — schema created from models at startup |

> `TODO — Requires confirmation`: each of the above needs a company decision
> before production use.
