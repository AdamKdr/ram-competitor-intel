# RAM Competitor Flight Intelligence

Competitor fare monitoring for Royal Air Maroc (RAM). The system takes RAM's
flight schedule, searches public travel-search sites for competing airlines on
the same routes and dates, and produces a priced comparison report.

---

## Project overview

Given a list of RAM flights (flight number, origin, destination, date), the
system searches Kayak for **every** airline flying that route on that date,
filters out RAM's own capacity, and reports what competitors are charging.

**The business problem it solves.** Knowing what competitors charge on a given
route/date currently means opening a travel site and searching manually, route
by route. That does not scale across a daily schedule, produces no
machine-readable record, and no history. This system automates the search,
normalizes results into one schema, deduplicates the same physical flight seen
across sources, and writes an Excel/CSV report — plus an append-only price
history in the database.

**Main purpose.** Give RAM's pricing/revenue function a repeatable,
auditable daily view of competitor fares on the routes RAM operates.

### Two ways to use it

| Mode | Entry point | Input | Output |
| ---- | ----------- | ----- | ------ |
| **Batch** (n8n / CLI) | `POST /sessions/from-text` or `main.py run` | A file/list of RAM flights | Excel (3 sheets) + flat CSV |
| **Live dashboard** | Browser at `http://<host>:8000/` | One route + date, typed in | On-screen table, printable to PDF |

Both run the same scrape → parse → normalize → match → dedup chain
(`services/live_search.py` reuses the batch pipeline's modules), so the two
can never disagree on what counts as a competitor.

---

## Features

Implemented and verified in this codebase:

- **Live Kayak scraping** via Playwright/Chromium, including active scrolling
  to defeat lazy-loading of results (`scrapers/kayak.py`).
- **Batch pipeline** over a list of RAM flights, with per-job retry with
  exponential backoff and a per-source circuit breaker
  (`services/search_orchestrator.py`).
- **Live single-route dashboard** — origin/destination/date/cabin, no flight
  number required; RAM's own fares are captured from the same result set and
  used as the comparison baseline.
- **Cabin selection** — economy / premium economy / business / first, applied
  as a real search parameter (`?fs=cabin=<code>`), not a guessed per-row field.
- **Baggage allowances** — cabin bag and checked bag, each as a
  *(count, state)* pair where state is `included` / `not_included` /
  `prohibited` / `unknown`, because "0 bags, not included" and "prohibited"
  are different commercial facts.
- **Competitor matching** — exact IATA origin/destination + date, excluding
  RAM and RAM-operated codeshares (`services/matching_service.py`).
- **Cross-source deduplication** — highest confidence wins, cheapest breaks
  ties (`CompetitorFlight.signature()`).
- **Confidence scoring** — 1.0 minus 0.2 for each of flight number, departure
  time, price that is missing; low-confidence rows are highlighted amber in
  the Excel report.
- **Excel + CSV reporting** — 3 sheets (Competitor Overview, Competitor
  Detail, Run Summary) with styled headers and frozen panes.
- **Price history** — every persisted fare also writes a row to
  `historical_prices` for trend tracking.
- **HTTP API for n8n** — polling-style endpoints designed not to time out
  behind proxies/tunnels.
- **PDF export** from the dashboard via the browser's print-to-PDF (A4
  landscape, tuned stylesheet).
- **Diagnostics** — `main.py debug-scrape` saves full page HTML plus a
  pretty-printed result item for selector debugging; failed scrapes
  automatically save a screenshot + HTML.
- **Structured JSON-line logging** to `logs/app.log`, rotated daily, 14-day
  retention.

### Not implemented

- No authentication/authorization on the API or dashboard (see
  `docs/security.md`).
- No scheduler — triggers are manual or n8n-driven (`Manual Trigger` node).
- No nearby-airport matching (e.g. ORY does not count as a CDG competitor);
  matching is exact IATA code only.
- Google Flights adapter exists but is **unverified** (see below).

---

## Technology stack

| Technology | Purpose |
| ---------- | ------- |
| Python 3.11 | Runtime (developed and verified on 3.11.9) |
| FastAPI | HTTP API layer for n8n + dashboard |
| Uvicorn | ASGI server |
| Playwright (Chromium) | Headless browser driving live Kayak searches |
| BeautifulSoup4 + lxml | HTML parsing of Kayak result pages |
| Pydantic v2 | Domain models (`models/flight.py`) |
| pydantic-settings | Environment-driven configuration |
| SQLAlchemy 2.0 | ORM / persistence |
| SQLite | Default database (`database/ram_intel.db`) |
| pandas | Input loading (CSV/Excel) and report assembly |
| openpyxl | Excel writing and cell styling |
| PyYAML | Per-source selector configuration |
| tenacity | Retry/backoff helper (`utils/retry.py`) |
| fast-flights | Google Flights adapter (reverse-engineered protobuf) |
| pytest | Unit test runner |
| n8n | Optional external orchestration (workflow provided) |
| Vanilla JS / CSS | Dashboard frontend (no build step) |

### Versions verified working

Installed and exercised at delivery time:

```
pandas 3.0.3        openpyxl 3.1.5      pydantic 2.13.4
pydantic-settings 2.14.2   SQLAlchemy 2.0.51   alembic 1.18.5
tenacity 9.1.4      PyYAML 6.0.3        beautifulsoup4 4.15.0
lxml 6.1.1          playwright 1.61.0   fast-flights 3.0.2
fastapi 0.139.0     uvicorn 0.51.0      python-multipart 0.0.32
pytest 9.1.1
```

`requirements.txt` pins minimums (`>=`), not exact versions.

---

## Requirements

### Operating system

Developed and verified on **Windows 10/11**. The code is platform-neutral
Python; Linux/macOS should work but has **not** been tested.

> `TODO — Requires confirmation`: target OS for the company deployment. If
> Linux, the `.venv\Scripts\` paths in this document become `.venv/bin/`.

### Runtime

- **Python 3.11+** (3.11.9 verified). Not tested on 3.12/3.13.

### External services

| Service | Required? | Purpose |
| ------- | --------- | ------- |
| Kayak (`www.kayak.com`) | Yes, for live data | Sole verified data source |
| Google Flights (`fast-flights`) | No | Optional second source; **unverified** |
| n8n | No | Optional external orchestration |

### Network

Outbound HTTPS to `www.kayak.com` from the machine running the scraper. For
n8n: inbound HTTP to port 8000 from wherever n8n runs (or a tunnel).

### Local software

- **Chromium** browser binary, installed via `playwright install chromium`
  (~150 MB download, one-time).
- **n8n** (any recent version) — only if using the provided workflow.
- **Node.js** — only to run n8n itself, not this project.

### API accounts / credentials

**None.** The system scrapes public, unauthenticated search pages. There are
no API keys, no OAuth, no paid services, and no LLM/AI components anywhere in
the project. See `docs/security.md`.

---

## Architecture

```mermaid
flowchart TB
    subgraph Triggers
        CLI["CLI<br/>main.py"]
        N8N["n8n workflow<br/>Manual Trigger"]
        UI["Web dashboard<br/>browser"]
    end

    subgraph API["api.py — FastAPI"]
        S1["POST /sessions/from-text<br/>POST /sessions"]
        S2["GET /sessions/{id}"]
        S3["GET /sessions/{id}/report"]
        D1["POST /api/search"]
        D2["GET /api/search/{id}"]
        D3["GET /api/config"]
        H["GET /health"]
    end

    subgraph Batch["Batch pipeline"]
        IN["input_service<br/>load + validate"]
        ORCH["search_orchestrator<br/>retry + circuit breaker"]
        SCR["scrapers/kayak.py<br/>Playwright"]
        PAR["parsers/kayak.py<br/>BeautifulSoup"]
        NORM["normalization_service"]
        MATCH["matching_service<br/>filter + dedup"]
        STORE["storage_service<br/>SQLAlchemy"]
        REP["reporting_service<br/>pandas + openpyxl"]
    end

    subgraph Live["Live dashboard path"]
        LS["live_search.py<br/>same chain, no storage"]
    end

    EXT[["Kayak<br/>www.kayak.com"]]
    DB[("SQLite<br/>ram_intel.db")]
    OUT[["output/reports/<br/>.xlsx + .csv"]]

    CLI --> IN
    N8N -->|HTTP| S1
    S1 --> IN
    S2 --> ORCH
    S3 --> REP
    UI --> D1 --> LS
    UI --> D3
    UI --> D2
    IN --> ORCH
    ORCH --> SCR --> EXT
    EXT --> PAR --> NORM --> MATCH --> STORE --> DB
    STORE --> REP --> OUT
    LS --> SCR
```

Key design points:

- **Adapter pattern.** Each source is a `(scraper, parser)` pair behind
  `BaseScraper`/`BaseParser`. Adding a source means two new files plus a
  registration in `main.build_adapters()`.
- **Layered pipeline.** scrape → parse → normalize → match → dedup → store →
  report. Raw dicts only cross the parser/normalizer boundary; typed
  `CompetitorFlight` flows through everything after that.
- **Storage facade.** `StorageService` is the only module touching
  SQLAlchemy, so moving to PostgreSQL is a `DATABASE_URL` change.
- **Selectors live in config**, not code — `config/sources.yaml`.

---

## Quick start

Shortest reliable path to a working system.

```bash
# 1. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Linux/macOS: source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Install the browser the scraper drives
pip install playwright
playwright install chromium

# 4. Verify the pipeline works end to end (see "Offline check" below)
python -m pytest tests -q

# 5. Start the API + dashboard
uvicorn api:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000/** , enter an origin (e.g. `CMN`), a
destination (e.g. `CDG`), a future date, and press Search.

### Offline check (no network, no browser)

The `mock` source proves the whole pipeline without touching Kayak. Edit
`config/settings.py`:

```python
active_sources: list[str] = ["mock"]
```

then:

```bash
python main.py run-and-report --input input/ram_flights_sample.csv
```

This writes `output/reports/competitor_report_<id>.xlsx`. Set it back to
`["kayak"]` for live data.

### Live check (one route)

```bash
python main.py run-and-report --input input/ram_flights_sample.csv
```

With `active_sources = ["kayak"]` this scrapes real data. On the sample file
(2 flights) it takes roughly **30 seconds**.

---

## Project structure

```
ram-competitor-intel/
├── api.py                      FastAPI app: n8n endpoints + dashboard endpoints
├── main.py                     CLI entrypoint + adapter factory (build_adapters)
├── config/
│   ├── settings.py             Env-driven settings (Settings class)
│   └── sources.yaml            Per-source URLs, selectors, cabin codes
├── models/
│   ├── flight.py               Pydantic domain models (CompetitorFlight, RAMFlight, …)
│   └── orm.py                  SQLAlchemy persistence models
├── scrapers/
│   ├── base.py                 BaseScraper interface
│   ├── kayak.py                Playwright scraper (verified)
│   ├── google_flights.py       fast-flights adapter (UNVERIFIED)
│   └── mock.py                 Fixture source, no network needed
├── parsers/
│   ├── base.py                 BaseParser interface
│   ├── kayak.py                Kayak HTML → raw dicts (verified)
│   ├── google_flights.py       Google Flights adapter (UNVERIFIED)
│   └── mock.py
├── services/
│   ├── input_service.py        Load + validate the RAM flight list
│   ├── search_orchestrator.py  Batch loop: retry, circuit breaker
│   ├── normalization_service.py Raw dict → CompetitorFlight
│   ├── matching_service.py     Competitor filtering + dedup
│   ├── storage_service.py      Persistence facade (only SQLAlchemy caller)
│   ├── reporting_service.py    Excel + CSV generation
│   └── live_search.py          Dashboard path: same chain, no storage
├── utils/
│   ├── errors.py               RetryableError / FatalError hierarchy
│   ├── logger.py               JSON-lines logging
│   ├── retry.py                tenacity wrapper
│   ├── time_utils.py           Duration / clock-time / stop-count parsing
│   └── airline_codes.py        Airline name → IATA code lookup
├── web/                        Dashboard: index.html, app.js, styles.css,
│                               ram-logo.png, favicon.ico, favicon-32.png,
│                               apple-touch-icon.png
├── tests/unit/                 17 unit tests (no network)
├── .gitignore                  Required — keeps data/artifacts out of version control
├── input/                      RAM flight list files land here
├── output/
│   ├── reports/                Generated .xlsx + .csv
│   └── raw_captures/           Debug HTML/screenshots (see security note)
├── logs/                       app.log, rotated daily, 14-day retention
├── database/                   ram_intel.db (SQLite)
├── n8n_workflow.json           Exported n8n workflow
└── requirements.txt
```

---

## Documentation

| Document | Contents |
| -------- | -------- |
| [`PROJECT-HANDOVER.md`](PROJECT-HANDOVER.md) | **Start here.** Scope, delivered components, deployment, verification, limitations |
| [`docs/architecture.md`](docs/architecture.md) | Technical architecture, data flow, component detail, error handling |
| [`docs/setup.md`](docs/setup.md) | Clean-machine setup, step by step |
| [`docs/configuration.md`](docs/configuration.md) | Every configurable parameter |
| [`docs/user-guide.md`](docs/user-guide.md) | End-user guide (non-developer) |
| [`docs/troubleshooting.md`](docs/troubleshooting.md) | Problem → cause → diagnosis → fix |
| [`docs/testing.md`](docs/testing.md) | Existing tests and recommended test matrix |
| [`docs/security.md`](docs/security.md) | Secrets, data handling, hardening |
| [`docs/maintenance.md`](docs/maintenance.md) | Ongoing upkeep, monitoring, backups |
| [`examples/`](examples/) | Safe example inputs and real captured outputs |
| [`workflows/`](workflows/) | Exported n8n workflow |

---

## Known limitations

Read these before trusting output:

1. **Web scraping is inherently fragile.** Kayak changes its markup without
   notice. Selectors are in `config/sources.yaml` specifically so they can be
   updated without touching code — but someone has to notice and update
   them. Budget for maintenance.
2. **Bot detection is expected.** Kayak actively blocks automated browsers.
   Captchas and rate limits are normal operating conditions, handled by retry
   and the circuit breaker — not bugs.
3. **No flight numbers.** Kayak's collapsed result rows never expose flight
   numbers, so the `Flight #` column is empty and dedup keys on the itinerary
   (times + stops) instead. This also costs 0.2 of confidence score on every
   row, so **0.8 is the normal maximum, not a warning sign**.
4. **Cabin is search-level, not per-row.** One search returns one cabin. The
   cabin shown is the cabin requested — it is not scraped per fare.
5. **Baggage data has gaps.** Kayak publishes "fee unknown" for many fares;
   those show as `unknown` rather than being guessed.
6. **Currency is whatever Kayak returns** (observed USD; mock data is EUR).
   The system never converts. If a result set mixes currencies it is flagged
   (`mixed_currency: true`) and no single "cheapest" is claimed.
7. **Google Flights adapter is unverified.** `main.build_adapters()` prints a
   prominent warning when it is enabled. Confirmed in testing to miss results
   and return implausible prices. Do not use it for decisions without
   independent cross-checking.
8. **Single-process in-memory job state.** `_jobs` / `_searches` in `api.py`
   are plain dicts. Running more than one worker process will break polling.
   Restarting the service loses all job state.
9. **No authentication.** Anyone who can reach port 8000 can use the API and
   dashboard.
10. **Exact-IATA matching only.** ORY is not treated as competing with CDG.

---

## Licence / ownership

> `TODO — Requires confirmation`: no licence file exists in the project.
> Ownership, permitted use, and internal distribution terms to be set by the
> company.
