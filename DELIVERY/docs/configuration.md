# Configuration Reference

Every configurable parameter in the project. All values below were read from
the source.

Configuration lives in three places:

| Location | Applies to | How changed |
| -------- | ---------- | ----------- |
| `.env` (from `.env.example`) or real environment variables | Runtime behaviour | Edit `.env`, restart |
| `config/settings.py` | Defaults, and `active_sources` | Edit the file |
| `config/sources.yaml` | Per-source URLs, selectors, cabin codes | Edit the file |

---

## 1. Environment variables (`.env`)

Loaded by `config/settings.py` via pydantic-settings. **Every value is
optional** — each has a working default.

| Variable | Type | Required | Default | Purpose |
| -------- | ---- | -------- | ------- | ------- |
| `DATABASE_URL` | string | No | `sqlite:///<project>/database/ram_intel.db` | SQLAlchemy connection string. Change to PostgreSQL for multi-user use. |
| `MAX_CONCURRENT_JOBS` | int | No | `3` | Concurrency cap. **Defined but not enforced by any code path.** |
| `MAX_RETRIES_PER_JOB` | int | No | `3` | Attempts per scraping job before it is marked failed. |
| `JOB_TIMEOUT_SECONDS` | int | No | `45` | Per-job timeout. **Defined but not enforced by any code path.** |
| `PLAYWRIGHT_HEADLESS` | bool | No | `true` | Run Chromium headless. Set `false` to watch the browser (debugging only). |
| `REQUEST_MIN_DELAY_SECONDS` | float | No | `1.5` | Intended minimum politeness delay. **Defined but not read by any code path.** |
| `REQUEST_MAX_DELAY_SECONDS` | float | No | `4.0` | Intended maximum politeness delay. **Defined but not read by any code path.** |
| `LOG_LEVEL` | string | No | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

Recognised boolean strings: `true`, `false`, `1`, `0`, `yes`, `no` (and
case variants).

### `active_sources` — not settable via environment

| Setting | Why | How to change |
| ------- | --- | ------------- |
| `active_sources` | It is a `list[str]`; pydantic-settings will not parse a comma-separated string into a list field without a custom parser | Edit `config/settings.py` directly |

Verified: setting `ACTIVE_SOURCES=kayak,mock` raises
`pydantic_settings.exceptions.SettingsError: error parsing value for field
"active_sources" from source "EnvSettingsSource"`. Do not attempt it.

### Path settings — settable, but not in the table above

These five are `pathlib.Path` fields, so pydantic-settings **will** read them
from the environment, and they are deliberately omitted from the table in §1:

| Variable | Default |
| -------- | ------- |
| `INPUT_DIR` | `<project>/input` |
| `OUTPUT_DIR` | `<project>/output` |
| `REPORTS_DIR` | `<project>/output/reports` |
| `RAW_CAPTURES_DIR` | `<project>/output/raw_captures` |
| `LOGS_DIR` | `<project>/logs` |

They work — verified by setting `LOGS_DIR` and reading back the resolved value
— but overriding them moves where the application writes data, which affects
the backup and retention guidance in [`security.md`](security.md). Prefer the
defaults unless you have a reason (for example, reports must land on a network
share).

Note that `config/settings.py` creates `input/`, `output/reports/`,
`output/raw_captures/`, `logs/` and `database/` at import time, so these
directories appear after the first run rather than shipping in the package.

> `TODO — Requires confirmation`: whether the unused settings
> (`MAX_CONCURRENT_JOBS`, `JOB_TIMEOUT_SECONDS`, `REQUEST_*_DELAY_SECONDS`)
> were intended to be wired in. They exist in `Settings` but no module
> imports them.

> `TODO — Requires confirmation`: whether the company wants the directory
> overrides above documented as supported. They work, but they were almost
> certainly not intended as part of the supported configuration surface.

---

## 2. `config/settings.py`

```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'database' / 'ram_intel.db'}"
    max_concurrent_jobs: int = 3
    max_retries_per_job: int = 3
    job_timeout_seconds: int = 45
    playwright_headless: bool = True
    request_min_delay_seconds: float = 1.5
    request_max_delay_seconds: float = 4.0
    input_dir: Path = PROJECT_ROOT / "input"
    output_dir: Path = PROJECT_ROOT / "output"
    reports_dir: Path = PROJECT_ROOT / "output" / "reports"
    raw_captures_dir: Path = PROJECT_ROOT / "output" / "raw_captures"
    logs_dir: Path = PROJECT_ROOT / "logs"
    log_level: str = "INFO"
    active_sources: list[str] = ["kayak"]
```

`extra="ignore"` means unknown keys in `.env` are silently ignored rather
than erroring.

### `active_sources` — the one setting you will change most

| Value | Effect |
| ----- | ------ |
| `["kayak"]` | Live Kayak scraping (default, verified) |
| `["mock"]` | Offline fixture data — no network, no browser |
| `["mock", "kayak"]` | Both, useful when developing a new adapter |
| `["google_flights"]` | Works but **unverified**; prints a warning on startup |

Any unrecognised name raises `ValueError: Unknown source: '<name>'` from
`main.build_adapters()`.

---

## 3. `config/sources.yaml`

Per-source scraping configuration. **This is the first file to check when
parsing breaks** — Kayak's class names are auto-generated and change without
notice.

### `mock`

```yaml
mock:
  description: "Deterministic fixture-based source used for pipeline demos and tests."
```

No parameters.

### `kayak`

| Key | Value | Purpose |
| --- | ----- | ------- |
| `base_url` | `https://www.kayak.com/flights` | Search URL prefix |
| `timeout_seconds` | `30` | Page-load and selector-wait timeout |
| `cabin` | `economy` | Default cabin when none is requested |
| `cabin_codes` | see below | Maps cabin names to Kayak's URL codes |
| `selectors` | see below | CSS selectors for every extracted field |

**Cabin codes:**

| Cabin | Code |
| ----- | ---- |
| `economy` | `e` |
| `premium_economy` | `p` |
| `business` | `b` |
| `first` | `f` |

URL form: `{base_url}/{ORI}-{DST}/{YYYY-MM-DD}?fs=cabin%3D{code}`

> **Confirmed against the live site:** the plain `?cabin=business` form is
> **silently ignored** by Kayak. Only `fs=cabin=<code>` works.

**Selectors:**

| Selector key | Value | Extracts |
| ------------ | ----- | -------- |
| `results_container` | `li.hJSA-item` | One per flight result row |
| `airline_logo_img` | `.c5iUd-leg-carrier img` | Airline name (from the image's `alt`) |
| `times_container` | `.vmXl-mod-variant-large` | Departure/arrival times |
| `stops` | `.JWEO .vmXl-mod-variant-default` | Stop count text |
| `duration` | `.xdW8 .vmXl-mod-variant-default` | Duration text |
| `row_wrapper` | `.nrc6-inner` | Shared ancestor joining the row to its price and baggage tooltip |
| `price` | `.e2GB-price-text` | Price text |
| `price_breakdown` | `.xcyr` | Baggage tooltip container |
| `fee_box` | `.ac27-fee-box` | One baggage allowance (read from `aria-label`) |

Two structural facts that explain the parser's shape:

- **Price is not inside the result row.** Kayak moved it to a parallel
  column joined only by the `row_wrapper` ancestor.
- **Baggage is only in a tooltip's `aria-label`.** The visible text is just
  "0"/"1", which is ambiguous.

### `google_flights`

| Key | Value | Purpose |
| --- | ----- | ------- |
| `currency` | `MAD` | Currency requested from the fast-flights API |
| `seat` | `economy` | Cabin requested |

No `base_url` or selectors — this adapter uses the `fast-flights` library,
not HTML scraping.

> **Unverified source.** Confirmed in testing to miss results and return at
> least one implausible price. Do not use for decisions without independent
> cross-checking.

---

## 4. Hard-coded constants

Not configurable without editing code. Listed so nobody searches for a
setting that does not exist.

| Constant | Value | Location | Purpose |
| -------- | ----- | -------- | ------- |
| `CIRCUIT_BREAKER_THRESHOLD` | `5` | `services/search_orchestrator.py` | Consecutive failures on one source before disabling it for the run |
| Retry backoff | `min(2 ** attempt, 20)` seconds | `services/search_orchestrator.py` | Wait between retries |
| `KayakScraper.max_scroll_attempts` | `15` | `scrapers/kayak.py` | Scroll attempts before giving up |
| `KayakScraper.max_results` | `60` | `scrapers/kayak.py` | Safety cap on results collected |
| Scroll stable checks | `2` | `_scroll_to_load_more(stable_checks_needed=2)` | Consecutive non-growing counts before stopping |
| Scroll interval | `1.2` s | `_scroll_to_load_more(interval_s=1.2)` | Pause between scrolls |
| Confidence deductions | `0.2` each | `services/normalization_service.py` | Per missing flight number / departure time / price |
| Confidence amber threshold | `< 0.5` | `services/reporting_service.py` | Excel highlight threshold |
| `SessionStatus.PARTIAL` | — | `services/search_orchestrator.py` | Set when any job failed |
| Logging rotation | midnight, 14 backups | `utils/logger.py` | Log retention |
| API server port | `8000` | **Not in code** — passed to `uvicorn` on the command line | — |
| n8n poll interval | `5` s | `n8n_workflow.json` → **Wait Before Poll** node | — |
| n8n output path | `/data/ram_competitor_report_<id>.xlsx` | `n8n_workflow.json` → **Save Report To Disk** | — |

---

## 5. `.env.example`

Delivered as `.env.example` at the root of this package. Copy to `.env` and edit.

```env
# Copy this file to .env and adjust as needed.
# Anything not set here falls back to the defaults in config/settings.py
#
# NOTE: this project requires NO API keys and NO credentials of any kind.
# It scrapes publicly accessible search pages. There are no AI/LLM services.

# --- Storage -------------------------------------------------------------
# SQLAlchemy connection string. Default is a local SQLite file that is
# created automatically on first run.
# For PostgreSQL: postgresql+psycopg2://user:password@host:5432/dbname
DATABASE_URL=sqlite:///database/ram_intel.db

# --- Execution -----------------------------------------------------------
MAX_CONCURRENT_JOBS=3
MAX_RETRIES_PER_JOB=3
JOB_TIMEOUT_SECONDS=45

# --- Scraping ------------------------------------------------------------
# Set to false only for hands-on debugging (opens a visible browser).
PLAYWRIGHT_HEADLESS=true
REQUEST_MIN_DELAY_SECONDS=1.5
REQUEST_MAX_DELAY_SECONDS=4.0

# --- Logging -------------------------------------------------------------
# DEBUG | INFO | WARNING | ERROR | CRITICAL
LOG_LEVEL=INFO

# --- Active sources ------------------------------------------------------
# NOT settable via environment variable (pydantic-settings cannot parse a
# comma-separated string into a list field without a custom parser).
# Configure `active_sources` directly in config/settings.py:
#   active_sources: list[str] = ["mock"]           # offline, no network needed
#   active_sources: list[str] = ["kayak"]          # live scraping (default)
#   active_sources: list[str] = ["mock", "kayak"]  # both
```

---

## 6. Where credentials are configured

### In this application: nowhere

**The application requires no credentials.** There is no API key, no secret,
no token, and no account anywhere in the codebase. It reads publicly
accessible Kayak search pages using an unauthenticated headless browser.

- No `.env` key holds a secret.
- No `api.py` endpoint requires authentication.
- No scraper sends an `Authorization` header.

### In n8n: nowhere

The delivered workflow contains **zero** credential references:

- Every HTTP Request node uses **Authentication: None**.
- No node has a `credentials` object.
- The only external reference is `$vars.API_BASE_URL`, which is a URL, not a
  secret.

**To configure the one n8n variable:**

n8n → **Settings** → **Variables** → **Add variable**

| Name | Value | Example |
| ---- | ----- | ------- |
| `API_BASE_URL` | Base URL where n8n can reach `api.py` | `http://192.168.1.50:8000` |

If unset, all three HTTP nodes fall back to `http://localhost:8000`, which
works only when n8n and `api.py` run on the same machine.

### Future: if authentication is added

> `TODO — Requires confirmation`: no authentication exists today. If the
> company adds an API key, the correct place is a new `api_key` field in
> `Settings` (so it loads from `.env` like everything else) plus middleware
> in `api.py`. n8n would then use **Header Auth** credentials rather than a
> hardcoded value — never put the key in the workflow JSON, since workflow
> exports are plain text.

---

## 7. Configuration precedence

1. Real environment variables (highest)
2. `.env` file
3. Defaults in `config/settings.py` (lowest)

`Settings` is instantiated once at import time
(`settings = Settings()` in `config/settings.py`), so **changing `.env`
requires restarting the process.** There is no hot reload.

---

## 8. Changing the database

The SQLite default is fine for a single user. Move to PostgreSQL when you
need concurrency or multi-host access.

```env
DATABASE_URL=postgresql+psycopg2://<user>:<password>@<host>:5432/<dbname>
```

You must also install the driver: `pip install psycopg2-binary`.

No application code changes are needed — `StorageService` is the only module
touching SQLAlchemy, and all models are driver-agnostic. Tables are created
automatically on first connection.

> **Warning:** there are **no migrations**. The schema is created from the
> models via `create_all()`. Applying model changes to an existing database
> has no supported upgrade path — see `docs/maintenance.md`.

---

## 9. Input file format

Required columns (case-insensitive; extra columns ignored):

| Column | Required | Format | Example |
| ------ | -------- | ------ | ------- |
| `Flight` | Yes | Flight number | `AT200` |
| `Origin` | Yes | 3-letter IATA | `CMN` |
| `Destination` | Yes | 3-letter IATA | `CDG` |
| `Date` | Yes | Any pandas-parsable date | `2026-09-15` |
| `Scheduled Departure` | No | Time | `07:30` |
| `Scheduled Arrival` | No | Time | `11:45` |

Accepted file types: `.csv`, `.xlsx`, `.xls`.

Duplicate `(Flight, Date)` rows are silently deduplicated.

Example — `input/ram_flights_sample.csv`:

```csv
Flight,Origin,Destination,Date
AT200,CMN,CDG,2026-09-15
AT250,CMN,MAD,2026-10-15
```
