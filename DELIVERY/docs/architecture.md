# Architecture

Technical architecture of the RAM Competitor Flight Intelligence system.

This document describes what the code actually does. Anything not inferable
from the source is marked `TODO — Requires confirmation`.

---

## 1. Overview

A layered Python application with one verified external data source (Kayak),
a SQLite database, and two front doors: an HTTP API (for n8n and the browser
dashboard) and a CLI.

The same core pipeline serves both use cases:

```mermaid
flowchart LR
    A[RAM flight list] --> B[scrape]
    B --> C[parse]
    C --> D[normalize]
    D --> E[match]
    E --> F[dedup]
    F --> G[store]
    G --> H[report]
```

The **batch** path drives this from a file of RAM flights and persists
everything. The **live dashboard** path runs the identical chain for one
route/date and persists nothing (`services/live_search.py`).

---

## 2. Components

### 2.1 Entry points

| Component | File | Role |
| --------- | ---- | ---- |
| CLI | `main.py` | `run`, `report`, `run-and-report`, `debug-scrape` subcommands |
| HTTP API | `api.py` | FastAPI app; n8n endpoints + dashboard endpoints + static dashboard |
| Dashboard | `web/` | Vanilla JS single page, no build step |

`api.py` is deliberately thin — it contains no scraping/parsing/matching
logic. It translates HTTP requests into calls to the same functions the CLI
uses (`main.run_search_session`, `main.generate_report`,
`services.live_search.run_live_search`).

### 2.2 Adapter layer

Each source is a `(scraper, parser)` pair built by `main.build_adapters()`:

```mermaid
flowchart TB
    BA["build_adapters(source_names, cabin)"]
    BA --> M["mock<br/>MockScraper + MockParser"]
    BA --> K["kayak<br/>KayakScraper + KayakParser"]
    BA --> G["google_flights<br/>GoogleFlightsScraper + GoogleFlightsParser"]
    K -.->|requires| PW["Playwright + Chromium"]
    G -.->|requires| FF["fast-flights lib"]
    M -.->|fixtures only| NONE["no network"]
```

| Source | Scraper | Parser | Status |
| ------ | ------- | ------ | ------ |
| `mock` | `scrapers/mock.py` | `parsers/mock.py` | Fixture data; used for offline pipeline verification |
| `kayak` | `scrapers/kayak.py` (Playwright) | `parsers/kayak.py` (BeautifulSoup) | **Verified** against live site |
| `google_flights` | `scrapers/google_flights.py` (fast-flights) | `parsers/google_flights.py` | **Unverified** — prints a warning when enabled |

Real adapters are imported **lazily** inside `build_adapters()`, so an
environment without Playwright can still run the mock demo.

`cabin` is passed to **both** halves of the kayak pair on purpose: the
scraper needs it to request that cabin, the parser needs the same value to
report it back. Sending it to only one would let scraped prices and the
stated cabin disagree.

### 2.3 Service layer

| Service | File | Responsibility |
| ------- | ---- | -------------- |
| Input | `services/input_service.py` | Read CSV/Excel, validate columns and rows, dedupe by (flight_number, date) |
| Orchestration | `services/search_orchestrator.py` | Batch loop; per-job retry with backoff; per-source circuit breaker |
| Normalization | `services/normalization_service.py` | Raw source dict → typed `CompetitorFlight`; confidence scoring |
| Matching | `services/matching_service.py` | Filter out RAM capacity; deduplicate across sources |
| Storage | `services/storage_service.py` | **Only** module touching SQLAlchemy |
| Reporting | `services/reporting_service.py` | Build 3 dataframes; write styled Excel + flat CSV |
| Live search | `services/live_search.py` | Dashboard path — same chain, dicts out, nothing persisted |

### 2.4 Models

Two parallel model sets, deliberately separate:

- **Domain** (`models/flight.py`) — Pydantic v2 objects flowing through the
  pipeline in memory: `RAMFlight`, `CompetitorFlight`, `ScrapingJob`,
  `SearchSession`, `SearchResult`, `RawResponse`.
- **Persistence** (`models/orm.py`) — SQLAlchemy ORM: `SearchSessionORM`,
  `RAMFlightORM`, `SearchJobORM`, `CompetitorFlightORM`,
  `HistoricalPriceORM`.

`StorageService` is the only module that imports both and translates between
them. This is what keeps the SQLite→PostgreSQL move a one-line change.

---

## 3. Data flow — batch pipeline

```mermaid
sequenceDiagram
    participant N as n8n / CLI
    participant API as api.py
    participant IN as input_service
    participant ORCH as search_orchestrator
    participant SCR as KayakScraper
    participant K as Kayak.com
    participant PAR as KayakParser
    participant NRM as normalization
    participant MAT as matching
    participant DB as StorageService
    participant REP as reporting

    N->>API: POST /sessions/from-text {csv_content}
    API->>IN: load_ram_flights(path)
    IN-->>API: [RAMFlight]
    API->>ORCH: run_session() in background thread
    API-->>N: 202 {session_id, status:running}

    loop for each RAM flight × each source
        ORCH->>SCR: execute(job)
        SCR->>K: Playwright: goto URL, scroll, capture HTML
        K-->>SCR: rendered page
        SCR-->>ORCH: RawResponse(html)
        ORCH->>PAR: parse(raw)
        PAR-->>ORCH: [raw dict]
        ORCH->>NRM: normalize(dict) for each row
        NRM-->>ORCH: [CompetitorFlight]
        ORCH->>MAT: find_competitors() + deduplicate()
        MAT-->>ORCH: [CompetitorFlight]
        ORCH->>DB: save_job() + save_results()
    end

    ORCH->>DB: complete_session(status, count)
    N->>API: GET /sessions/{id}  (poll)
    API-->>N: {status: completed}
    N->>API: GET /sessions/{id}/report
    API->>REP: generate_report(session_id)
    REP->>DB: get_session_data()
    DB-->>REP: plain dicts
    REP-->>API: output/reports/competitor_report_<id>.xlsx
    API-->>N: file
```

### Why polling instead of one blocking call

A real Kayak run takes ~15 s per flight (measured: 2 flights ≈ 28 s; a live
dashboard search took 18.1 s). Holding an HTTP request open that long risks
timeouts on the n8n side or in any reverse proxy or tunnel in front of the
service. Hence: **POST returns immediately with a job id → client polls →
client downloads the report.**

Two independent in-memory registries back this:

- `_jobs` — batch sessions (prompted by n8n)
- `_searches` — dashboard route searches

Both are plain dicts in `api.py`. **Single-process only.**

### Pipeline stage detail

**1. Input validation** (`input_service.py`)

Required columns (case-insensitive): `Flight`, `Origin`, `Destination`,
`Date`. Optional: `Scheduled Departure`, `Scheduled Arrival`. Rows failing
validation are collected and raised together. Duplicate
`(flight_number, flight_date)` pairs are silently dropped.

**2. Scrape** (`scrapers/kayak.py`)

```
https://www.kayak.com/flights/{ORI}-{DST}/{YYYY-MM-DD}?fs=cabin%3D{code}
```

Cabin codes: `e` economy, `p` premium economy, `b` business, `f` first.
The plain `?cabin=` form is **silently ignored by Kayak** — only `fs=cabin=`
works.

The scraper uses a desktop Chrome user-agent and **actively scrolls**,
because Kayak lazy-loads results. It scrolls until the result count stops
growing for 2 consecutive checks, or 15 scroll attempts, or 60 results.

**3. Parse** (`parsers/kayak.py`)

Selectors from `config/sources.yaml`:

| Field | Selector |
| ----- | -------- |
| Result rows | `li.hJSA-item` |
| Airline | `.c5iUd-leg-carrier img` (alt attribute) |
| Times | `.vmXl-mod-variant-large` |
| Stops | `.JWEO .vmXl-mod-variant-default` |
| Duration | `.xdW8 .vmXl-mod-variant-default` |
| Row wrapper | `.nrc6-inner` |
| Price | `.e2GB-price-text` |
| Baggage tooltip | `.xcyr` → `.ac27-fee-box` |

Two non-obvious structural facts that drove the parser's design:

- **Price is not inside the result row.** It lives in a parallel column,
  joined only by a shared ancestor `.nrc6-inner`. The parser resolves it via
  that wrapper, not by nesting.
- **Baggage is in a tooltip**, one per row, and the only reliable source is
  the `aria-label` (visible text is just "0"/"1"). Classified by keyword
  ("carry-on" vs "checked"), never by position.

**4. Normalize** (`normalization_service.py`)

Converts source strings into typed values: `"2h 35m"` → minutes,
`"1 stop"` → `1`, `"8:30 am+1"` → next-day datetime. Handles both
string-based (HTML sources) and pre-parsed (structured sources) inputs.

Confidence scoring:

```
score = 1.0
-0.2 if no flight number
-0.2 if no departure time
-0.2 if no price
floor 0.0
```

**Kayak never exposes flight numbers, so 0.8 is the normal maximum.**

**5. Match** (`matching_service.py`)

A candidate is a competitor when:

- origin matches exactly (IATA), **and**
- destination matches exactly, **and**
- date matches, **and**
- it is not RAM: `airline_iata != "AT"` and the name does not contain
  `ROYAL AIR MAROC` / `RAM EXPRESS` and the operating airline is not RAM
  (catches RAM-operated codeshares).

**6. Deduplicate**

Keyed on `CompetitorFlight.signature()`:

```
airline_iata | flight_number OR itinerary_key | origin | destination | date
```

where `itinerary_key` = `"HHMM-HHMM-s{stop_count}"`.

> **Historical bug worth knowing:** the fallback used to be the literal
> string `"UNKNOWN"` when no flight number existed. Since Kayak never
> provides one, every itinerary from one airline on one route/date collapsed
> to a single signature and dedup kept one arbitrary row per airline —
> measured at **33 competitors silently reduced to 10** on CMN→CDG. The
> itinerary fallback fixes this.

Tie-break: highest confidence wins; then cheapest (`_is_better`).

**7. Store** (`storage_service.py`)

Writes `search_jobs`, `competitor_flights`, and — for every row with a price
— a `historical_prices` row for trend tracking.

**8. Report** (`reporting_service.py`)

Three sheets:

| Sheet | Contents |
| ----- | -------- |
| Competitor Overview | One row per RAM flight: competitor count, cheapest competitor, cheapest price, nearest-departure competitor |
| Competitor Detail | One row per competitor flight: 13 columns |
| Run Summary | Session ID, status, flights processed, jobs succeeded/failed/retried, sources used, total found, duration |

Styling: bold white-on-`1F4E78` headers, frozen panes, auto column widths
(12–40), and amber fill on `Confidence < 0.5`. A flat CSV of the detail
sheet is written alongside.

---

## 4. Data flow — live dashboard

```mermaid
sequenceDiagram
    participant U as Browser
    participant API as api.py
    participant LS as live_search
    participant AD as kayak adapter

    U->>API: GET /api/config
    API-->>U: active_sources, cabins
    U->>API: POST /api/search {origin,destination,date,cabin}
    API->>API: validate route + date + cabin
    API-->>U: {job_id, status:running}
    API->>LS: run_live_search(...) in thread
    LS->>AD: scrape + parse
    AD-->>LS: raw rows
    LS->>LS: normalize → split RAM vs competitors
    LS->>LS: dedup each side, sort cheapest first
    LS-->>API: dict result
    loop poll GET /api/search/{job_id}
        U->>API: GET /api/search/{id}
        API-->>U: {status, result}
    end
    U->>U: render table; print → PDF
```

### How "your flight" is determined without a flight number

The dashboard **does not ask for a RAM flight number**. A Kayak route search
returns every airline on that route including RAM, so RAM's own fares are
taken from the same result set and reported separately as the baseline
(`_split_offers` in `live_search.py`).

This removes an input field **and** guarantees the baseline comes from the
same page, at the same moment, in the same currency as the competitors it is
compared against.

### Nothing is persisted on this path

The dashboard is a live view, not a record of runs. Historical tracking is
the batch pipeline's job. Consequence: a dashboard result cannot be
re-downloaded later, and does not appear in the database.

---

## 5. Database

SQLite by default at `database/ram_intel.db`. Schema auto-created at startup
via `Base.metadata.create_all()`.

```mermaid
erDiagram
    SEARCH_SESSIONS ||--o{ RAM_FLIGHTS : contains
    SEARCH_SESSIONS ||--o{ SEARCH_JOBS : has
    RAM_FLIGHTS ||--o{ SEARCH_JOBS : "scraped by"
    SEARCH_JOBS ||--o{ COMPETITOR_FLIGHTS : yields
    RAM_FLIGHTS ||--o{ COMPETITOR_FLIGHTS : "compared against"
    COMPETITOR_FLIGHTS ||--o{ HISTORICAL_PRICES : "records price"

    SEARCH_SESSIONS {
        string session_id PK
        datetime started_at
        datetime completed_at
        int ram_flights_count
        int total_competitors_found
        string status
    }
    RAM_FLIGHTS {
        int id PK
        string flight_number
        string origin
        string destination
        date flight_date
        time scheduled_departure
        time scheduled_arrival
        string session_id FK
    }
    SEARCH_JOBS {
        string job_id PK
        string session_id FK
        int ram_flight_id FK
        string source
        string status
        int attempts
        string last_error
        datetime started_at
        datetime finished_at
    }
    COMPETITOR_FLIGHTS {
        int id PK
        string job_id FK
        int ram_flight_id FK
        string airline_name
        string airline_iata
        string flight_number
        string origin
        string destination
        date flight_date
        datetime departure_time
        datetime arrival_time
        int duration_minutes
        int stop_count
        string cabin
        float price_amount
        string price_currency
        bool is_codeshare
        string operating_airline
        string source_website
        float confidence_score
    }
    HISTORICAL_PRICES {
        int id PK
        string flight_signature
        float price_amount
        string price_currency
        string cabin
        datetime recorded_at
        string source_website
    }
```

Indexes: `idx_competitor_route_date` (origin, destination, flight_date),
`idx_historical_signature` (flight_signature, recorded_at), `idx_jobs_session`.

Unique constraint: `ram_flights(flight_number, flight_date)`.

`historical_prices` is **written but never read** by current code — it is the
seeded basis for trend reporting.

> **Note:** no Alembic migrations exist despite `alembic` being a declared
> dependency. Schema is created from the models at startup; there is no
> upgrade path for an existing database.

---

## 6. External APIs

| Aspect | Detail |
| ------ | ------ |
| Service | Kayak public flight search |
| Base URL | `https://www.kayak.com/flights` (configurable in `config/sources.yaml`) |
| Method | HTML page load in headless Chromium, then DOM parsing |
| Authentication | **None** |
| Rate limiting | Not published; handled reactively via retry/backoff + circuit breaker |
| Timeout | 30 s per page load (`timeout_seconds` in `sources.yaml`) |
| Politeness delay | `request_min_delay_seconds` / `request_max_delay_seconds` are **defined in settings but not currently used by any code path** |

> `TODO — Requires confirmation`: whether the intended rate-limiting/politeness
> behaviour was meant to be wired into the scraper. The settings exist; no
> module reads them.

### Google Flights (optional, unverified)

Uses the third-party `fast-flights` library, which reverse-engineers
Google's internal Base64-encoded protobuf endpoint rather than scraping HTML.

Risks documented in `scrapers/google_flights.py`:

- Depends on unofficial reverse-engineering; Google can change the protobuf
  schema at any time.
- Confirmed in testing to **miss results** the real site shows and to return
  **at least one implausible price**.
- Returns itinerary *groups*, not individual flight numbers.

`main.build_adapters()` prints a prominent warning when this source is
enabled.

---

## 7. AI/LLM components

**There are none.** No LLM, no embedding model, no vector store, no AI API
call, and no prompt anywhere in the project. All extraction is deterministic
DOM parsing plus regex/string handling.

---

## 8. Error handling

### Exception hierarchy (`utils/errors.py`)

```mermaid
flowchart TD
    SE[ScrapingError] --> RE["RetryableError<br/>timeout, 5xx, 429, empty render"]
    SE --> FE["FatalError<br/>captcha, bot-block, 4xx, parser exception"]
    FE --> PSE["ParserStructureError<br/>page loaded but structure missing"]
    FE --> CDE["CaptchaDetectedError<br/>bot challenge detected"]
```

- **Retryable** → retried up to `max_retries_per_job` (default 3) with
  exponential backoff `min(2^attempt, 20)` seconds.
- **Fatal** → no retry. Retrying a captcha wastes time and increases block
  risk.

### Circuit breaker

After **5 consecutive** fatal or exhausted-retry failures on one source
within a session, that source is disabled for the remainder of the run
(`CIRCUIT_BREAKER_THRESHOLD` in `search_orchestrator.py`). Logged at CRITICAL
as `circuit_breaker_tripped`.

### Session vs job status

A session finishes as:

- `completed` — every job succeeded
- `partial` — at least one job failed (`SessionStatus.PARTIAL`)

Job failures never abort the whole session.

### Dashboard error handling

`live_search.py` collects per-source failures and only raises
`LiveSearchError` when **no source produced any results at all**. A single
source failing while another succeeds yields partial results with the
failure listed in `result.failures` — better than an empty table.

### Diagnostics

- **Automatic:** every failed scrape saves a full-page screenshot and HTML to
  `output/raw_captures/`.
- **Manual:** `python main.py debug-scrape --input <file> --source kayak`
  runs scrape+parse only, prints raw parsed rows, and writes pretty-printed
  diagnostics including a shared-ancestor analysis that proves whether items
  and prices are position-aligned parallel lists.

---

## 9. Logging

`utils/logger.py` produces JSON lines to `logs/app.log` (rotated at midnight,
14 backups) plus human-readable console output.

Events emitted:

| Event | Level | Emitted by |
| ----- | ----- | ---------- |
| `search_started` | INFO | orchestrator |
| `search_completed` | INFO | orchestrator |
| `job_started` | INFO | orchestrator |
| `job_completed` | INFO | orchestrator |
| `job_retrying` | WARNING | orchestrator |
| `job_failed` | ERROR | orchestrator |
| `circuit_breaker_tripped` | CRITICAL | orchestrator |
| `live_search_source_failed` | ERROR | live_search |

Example line:

```json
{"timestamp":"2026-09-01T21:24:26+0100","level":"INFO","logger":"ram_intel.orchestrator","message":"job_completed","event":"job_completed","job_id":"...","source":"kayak","duration_ms":13605,"raw_row_count":51,"matched_count":27}
```

Every event carries `extra={"event": ...}` so logs are greppable now and
shippable to an aggregator later without changing call sites.

---

## 10. Concurrency & state

| Concern | Current behaviour |
| ------- | ----------------- |
| Job execution | One background `threading.Thread` per job/session, daemon |
| Job registry | In-memory dicts in `api.py` (`_jobs`, `_searches`) |
| Multi-process | **Not supported** — polling breaks if `uvicorn --workers > 1` |
| Restart | All job state lost; reports already on disk survive |
| `max_concurrent_jobs` | **Defined in settings (default 3) but not enforced anywhere** |

> `TODO — Requires confirmation`: whether concurrent execution was intended.
> `max_concurrent_jobs` exists in settings but no code reads it; the
> orchestrator processes flights sequentially.

---

## 11. Frontend architecture

`web/` is a vanilla JS single page with no build step, served by FastAPI's
`StaticFiles` mount.

**Critical detail:** the static mount is registered **last** in `api.py`,
after all API routes, so API routes win over the static handler.

| File | Role |
| ---- | ---- |
| `index.html` | Markup: topbar, search form, KPI cards, results table, print footer |
| `app.js` | Config load, search submit/poll, render, sort, PDF export |
| `styles.css` | Design tokens + print stylesheet (A4 landscape) |

Design language (per project convention for internal tools): system UI font
stack, 3–6 px radii, 1 px hairline borders, a single corporate-blue accent,
`tabular-nums` on figures, monospace on IATA codes, 32–36 px table rows.

**Escaping.** Airline names come from scraped web pages and are treated as
untrusted input — all interpolated values pass through `esc()` in `app.js`.

---

## 12. Dependency graph (internal)

```mermaid
flowchart TD
    API[api.py] --> MAIN[main.py]
    API --> LS[services/live_search.py]
    API --> CFG[config/settings.py]
    MAIN --> CFG
    MAIN --> ORCH[services/search_orchestrator.py]
    MAIN --> SCR[scrapers/*]
    MAIN --> PAR[parsers/*]
    MAIN --> RS[services/reporting_service.py]
    MAIN --> IS[services/input_service.py]
    LS --> MAIN
    LS --> NRM[services/normalization_service.py]
    LS --> MAT[services/matching_service.py]
    ORCH --> NRM
    ORCH --> MAT
    ORCH --> ST[services/storage_service.py]
    RS --> ST
    ST --> ORM[models/orm.py]
    NRM --> MOD[models/flight.py]
    MAT --> MOD
    SCR --> MOD
    PAR --> MOD
    NRM --> UT[utils/time_utils.py<br/>utils/airline_codes.py]
    ORCH --> UE[utils/errors.py]
```

Enforced convention: **only `StorageService` imports `models/orm.py`.**
Every other layer works with the Pydantic domain models or plain dicts.

---

## 13. Design decisions worth preserving

1. **Selectors in YAML, not code.** Kayak's class names are auto-generated
   and change without notice. `config/sources.yaml` is the first place to
   look when parsing breaks.
2. **Storage facade.** One module owns SQLAlchemy, so the database swap is a
   `DATABASE_URL` change.
3. **Lazy adapter imports.** Keeps the mock demo runnable without Playwright.
4. **Cabin passed to both scraper and parser.** Prevents the scraped prices
   and the stated cabin from disagreeing.
5. **Honest data.** No currency conversion, no invented comparisons. Mixed
   currency is flagged; unpriced rows sink to the bottom rather than being
   treated as free.
6. **Polling over long-held requests.** Avoids proxy/tunnel timeouts.
7. **Diagnostics on every failure.** Screenshot + HTML, so a blocked page can
   be diagnosed after the fact without re-running with a visible browser.
