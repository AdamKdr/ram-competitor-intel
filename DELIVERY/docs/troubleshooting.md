# Troubleshooting

Every entry follows **Problem → Possible cause → Diagnosis → Solution**.

All error messages quoted here come from the actual source code. All
diagnostic commands were run against the delivered system.

---

## Quick triage

```mermaid
flowchart TD
    START["Something is wrong"] --> Q1{"Is the service up?"}
    Q1 -->|"No / connection refused"| A["See §1 Service unreachable"]
    Q1 -->|Yes| Q2{"GET /health responds?"}
    Q2 -->|No| A
    Q2 -->|Yes| Q3{"Which path?"}
    Q3 -->|"Dashboard search"| Q4{"Rows returned?"}
    Q3 -->|"Batch / n8n"| Q5{"Session status?"}
    Q4 -->|"0 rows"| B["See §5 Zero results"]
    Q4 -->|"Some rows, wrong data"| C["See §7 Wrong prices"]
    Q5 -->|failed| D["See §4 Job failures"]
    Q5 -->|partial| D
    Q5 -->|completed but empty| B
```

**First two commands, always:**

```bash
curl http://127.0.0.1:8000/health
tail -50 logs/app.log
```

---

## 1. Service unreachable

### Problem

Browser shows "This site can't be reached", or `curl` returns
`Connection refused`.

### Possible causes

- Uvicorn is not running.
- Uvicorn is bound to a different host/port.
- A firewall is blocking the port.
- The process crashed on startup.

### Diagnosis

```bash
# Is anything listening on 8000?
netstat -ano | findstr :8000        # Windows
# ss -ltnp | grep 8000              # Linux

# Try the health endpoint
curl http://127.0.0.1:8000/health
```

If the process starts then immediately exits, run it in the foreground and
read the traceback:

```bash
uvicorn api:app --host 127.0.0.1 --port 8000
```

### Solution

Start the service:

```bash
uvicorn api:app --host 127.0.0.1 --port 8000
```

If binding to `127.0.0.1`, it is **not** reachable from other machines — use
`--host 0.0.0.0` for that (trusted networks only; there is no
authentication).

**Note:** `api.py` serves the dashboard from the project's `web/` directory,
so Uvicorn must be started from the project root.

---

## 2. `FatalError: Playwright is not installed`

### Problem

```
FatalError: Playwright is not installed. Run `pip install playwright`
and `playwright install chromium` to use the live Kayak scraper.
```

### Cause

Either the `playwright` package or the Chromium browser binary is missing.

### Diagnosis

```bash
python -c "import playwright; print('package OK')"
python -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); p.chromium.launch(); print('browser OK'); p.stop()"
```

### Solution

```bash
pip install playwright
playwright install chromium
```

Behind a proxy, set `HTTPS_PROXY`/`HTTP_PROXY` before `playwright install`.

**Workaround** if you only need to prove the pipeline: set
`active_sources: ["mock"]` in `config/settings.py` — no browser needed.

---

## 3. Missing Python dependency / import error

### Problem

`ModuleNotFoundError: No module named 'xxx'`

### Cause

Dependencies not installed, or installed into a different environment than the
one you are running.

### Diagnosis

```bash
# Confirm the venv is active - prompt should show (.venv)
where python                 # Windows: must point into .venv
# which python               # Linux/macOS

pip list
```

### Solution

```bash
.venv\Scripts\activate
pip install -r requirements.txt
```

If pandas 3.x or another major version causes trouble, the verified-working
set is listed in `README.md` under "Versions verified working".

---

## 4. Job / session failures

### Problem

`GET /sessions/{id}` returns `"status": "failed"`, or the CLI logs
`job_failed`.

Batch sessions that had **any** failure finish as `partial`, not `failed` — a
session is only `failed` if the background thread itself raised.

### Possible causes

- Kayak blocked the request (captcha / bot detection).
- Kayak timed out.
- Kayak's layout changed (parser can no longer read the page).
- No outbound network access.

### Diagnosis

```bash
# Read the structured log
grep '"event":"job_failed"' logs/app.log | tail -20

# Look for the circuit breaker (5 consecutive failures trips it)
grep 'circuit_breaker_tripped' logs/app.log | tail -5
```

Open `output/raw_captures/` — **every failed scrape saves a screenshot and the
full page HTML.** Open the `.png` to see what Kayak actually returned.

| What the screenshot shows | Meaning |
| ------------------------- | ------- |
| A captcha or "Are you a robot" | Bot detection — see §4.1 |
| "Access denied" | IP blocked — see §4.1 |
| A normal results page | Parsing problem — see §6 |
| Blank / half-rendered page | Timeout or blocked resources — retry |

### 4.1 Captcha or bot block

**Cause:** Kayak actively detects automated browsers. This is **expected
operation**, not a bug.

**Diagnosis:** the log shows `CaptchaDetectedError`, or the captured page
title contains `captcha` / `are you a robot` / `access denied`.

**Solution:**

- The system already retries transient failures up to `MAX_RETRIES_PER_JOB`
  (default 3) with backoff of `min(2^attempt, 20)` seconds.
- Captchas are `FatalError` and are **deliberately not retried** — retrying
  increases block risk.
- If it persists, reduce scrape frequency.
- Run with a visible browser to see what happens:
  `PLAYWRIGHT_HEADLESS=false`
- After 5 consecutive failures the circuit breaker disables the source for
  the rest of the run. Restart for a fresh run.

> `TODO — Requires confirmation`: if blocking becomes chronic, a proxy or
> session-rotation strategy would need to be added — **not currently
> implemented**.

### 4.2 Timeout

**Cause:** page load or selector wait exceeded `timeout_seconds` (30,
configurable in `config/sources.yaml`).

**Diagnosis:** log shows `RetryableError: Timed out waiting for Kayak results`.

**Solution:**

- Retried automatically.
- If chronic, raise `timeout_seconds` in `config/sources.yaml`.
- Check network latency to kayak.com.

---

## 5. Zero results but no error

### Problem

The search completes, but 0 competitors and 0 RAM offers. On the dashboard:
*"No competitor fares were returned for this route and date."*

### Possible causes

1. **The date is in the past.** Check this first. Only the dashboard
   endpoint rejects past dates; the batch endpoint does not (see below).
2. Genuinely no competitors on that route/date.
3. The date is too far in the future for published fares.
4. Kayak's layout changed and the parser found nothing.
5. Selectors no longer match.

### The two endpoints disagree about past dates

This asymmetry is a common cause of a "successful" run that returns nothing:

| Endpoint | Past date | Behaviour |
| -------- | --------- | --------- |
| `POST /api/search` (dashboard) | Rejected | HTTP 400, `date must not be in the past: 2020-01-01` |
| `POST /sessions/from-text` (batch / n8n) | **Accepted** | Parses normally, scrapes, returns zero competitors |

`services/input_service.py` parses the `Date` column with `pd.to_datetime`
and never compares it to today. Verified: a CSV dated `2026-07-15` submitted
through the batch path is accepted and produces two `RAMFlight` rows with no
warning of any kind.

**Consequence:** an n8n run against a stale flight list completes green and
writes an empty report. Nothing in the logs says the date was the problem.

**If you are running the batch path, check the dates yourself.** If you want
the batch path to reject past dates too, the check belongs in
`load_ram_flights()` in `services/input_service.py`, next to the existing
column validation.

### Diagnosis

**Step 1 — is it real?** Open the same search in a browser:

```
https://www.kayak.com/flights/CMN-CDG/2026-10-15
```

If that page shows flights but our tool found none, it is a parsing problem.

**Step 2 — run the diagnostic:**

```bash
python main.py debug-scrape --input input/ram_flights_sample.csv --source kayak --limit 1
```

This prints how many elements each selector matched and writes:

- `output/raw_captures/debug_kayak_<flight>.html` — the full page
- `output/raw_captures/debug_kayak_<flight>_single_item.html` — one result
  row, pretty-printed
- A "structure check" telling you whether price is nested inside the item
  container or in a parallel column

**Step 3 — read the counts.** If `results_container` matches `0`, the
selector is wrong. Open the saved HTML and find the real one.

### Solution

Update the selectors in `config/sources.yaml` — **not** the parser code, for
anything a selector can express:

```yaml
selectors:
  results_container: "li.hJSA-item"
  price: ".e2GB-price-text"
  # ...
```

Only edit `parsers/kayak.py` if the structural change is too deep for
selectors alone.

Then re-run `debug-scrape` to confirm.

---

## 6. Parsing broke after a Kayak update

### Problem

Previously working, now returns 0 rows or garbage. Prices missing, times
wrong, airline names blank.

### Cause

Kayak regenerates its CSS class names. The selectors in
`config/sources.yaml` are auto-generated, non-semantic strings
(`li.hJSA-item`, `.e2GB-price-text`) and change without notice.

### Diagnosis

```bash
python main.py debug-scrape --input input/ram_flights_sample.csv --source kayak --limit 1
```

Compare the `--- Structure check ---` counts against expectations. Then open
`debug_kayak_<flight>_single_item.html` and find the current class names.

### Solution

1. Update the affected selectors in `config/sources.yaml`.
2. Re-run `debug-scrape` to confirm the counts look right.
3. Run a full search and **manually cross-check 3–5 rows against kayak.com**.

**Prevention:** add a daily canary search that alerts when a known-busy route
returns 0 rows. See `docs/maintenance.md` §7.

---

## 7. Prices look wrong

### Problem

Prices in the report do not match what you see on kayak.com.

### Possible cause — most often, this is not a bug

**Airfares move constantly.** Two searches minutes apart can differ. In
handover verification, live-vs-live comparisons showed 10–41% drift between
two scrapes seconds apart.

### Diagnosis

1. Re-run the search now.
2. Immediately open the same route/date on kayak.com.
3. Compare **airline + departure time + arrival time + price**.

| Observation | Verdict |
| ----------- | ------- |
| Same airline and times, price differs by a few % | **Normal drift** — not a bug |
| Same airline and times, price differs by >50% | Investigate |
| Airline/time not present on the live page at all | **Real problem** — see §6 |
| Price is a round, implausible number | Real problem |

### Solution

- Drift: no action. Note that reports are point-in-time snapshots.
- Real mismatch: check whether the selector is picking up the wrong element
  (e.g. a "from" price, or a different fare tier) via `debug-scrape`.

**If using the `google_flights` source:** it is **unverified** and confirmed
to return implausible prices. Switch to `["kayak"]`.

---

## 8. Excel report missing or malformed

### Problem

`GET /sessions/{id}/report` returns 500 `Report file not found at expected
path`, or the file will not open.

### Possible causes

- The session never completed (report is generated on first request, after
  completion).
- The reports directory was cleared.
- Disk full.

### Diagnosis

```bash
curl "http://127.0.0.1:8000/sessions/<id>"
# status must be "completed" before requesting the report

dir output\reports          # Windows
# ls -la output/reports     # Linux
```

### Solution

Poll until `status` is `completed`, then request the report. Requesting while
`running` returns **409**.

---

## 9. n8n workflow failures

### 9.1 "ECONNREFUSED" on Start Session

**Cause:** n8n cannot reach `api.py`.

**Diagnosis:** from the machine running n8n:

```bash
curl http://<api-host>:8000/health
```

**Solution:**

- Confirm the API is running.
- Set `API_BASE_URL` in n8n (**Settings → Variables**) to a reachable
  address. `http://localhost:8000` **only** works when n8n and `api.py` are on
  the same machine.
- For n8n Cloud against an on-premises API, you need a tunnel or an inbound
  firewall rule.

### 9.2 The workflow loops forever

**Cause:** the session never leaves `running`.

**Diagnosis:** check the API directly.

**Solution:** the **Is Done? → Wait Before Poll** loop is **intentional
polling — do not remove it.** But if a session genuinely hangs, check
`logs/app.log` for `job_failed` / `circuit_breaker_tripped`. A batch run takes
roughly **15 s per flight**, so a 20-flight list needs ~5 minutes; make sure
the Wait node's interval and your expectations match.

> n8n executions have their own timeout. Very large flight lists may exceed
> it — consider splitting the list.

### 9.3 Fetch Report returns garbage

**Cause:** the node is not configured to treat the response as a file.

**Solution:** open **Fetch Report** → **Options** → **Response** → set
**Response Format** to **File**. It should already be set on import; re-check
it if a node showed a warning icon.

### 9.4 Save Report To Disk fails

**Cause:** the output path is not writable. Default is
`/data/ram_competitor_report_<id>.xlsx`; `/data/` is n8n's container
convention and may not exist in your deployment.

**Solution:** change it to a directory the n8n process can write to.

---

## 10. Invalid input

### Problem

HTTP 400 with a validation message.

### Verified error messages

| Input | Response (400) |
| ----- | -------------- |
| `"origin":"XXXX"` | `origin must be a 3-letter IATA code, got 'XXXX'` |
| `"date":"2020-01-01"` | `date must not be in the past: 2020-01-01` |
| `"cabin":"spaceship"` | `cabin must be one of ['business', 'economy', 'first', 'premium_economy'], got 'spaceship'` |
| origin == destination | `Origin and destination must differ` |
| Bad date format | `date must be YYYY-MM-DD, got '<value>'` |

Batch input file errors (`InputValidationError`) — all five messages below
were produced by actually calling `load_ram_flights()` with each input:

| Condition | Verified message |
| --------- | ---------------- |
| File missing | `Input file not found: C:\...\nope.csv` |
| Wrong extension | `Unsupported input file type: .txt` |
| Missing columns (header only had `Flight,Origin,Destination`) | `Input file is missing required columns: ['date']` |
| One or more rows invalid | `1 row(s) failed validation in x.csv:` then a newline and `Row 3: Unknown datetime string format, unable to parse: notadate` |
| Header present, **zero** data rows | `No valid flight rows found in empty.csv` |

Note the distinction in the last two rows: a file where *every* row is
invalid reports the row-level error (`N row(s) failed validation`), not
"No valid flight rows found". The "No valid flight rows" message only
appears when there are literally no data rows to validate.

**Not an error — silently accepted:** lowercase IATA codes. `origin: "cmn"`
is normalised to `"CMN"` by `.strip().upper()` before validation, so the
request succeeds. Only codes whose *length or character class* is wrong
(`CMNX`, `C1N`, `12`) are rejected.

### Solution

Fix the input. Required CSV columns: `Flight, Origin, Destination, Date`
(case-insensitive).

---

## 11. Database issues

### Problem

`sqlite3.OperationalError: unable to open database file`, or
`database is locked`.

### Possible causes

- Directory does not exist or is not writable.
- Multiple processes writing concurrently (SQLite limitation).

**Note:** `config/settings.py` creates `database/` on import, so a missing
directory is unlikely.

### Diagnosis

```bash
dir database                 # Windows
python -c "
from services.storage_service import StorageService
from config.settings import settings
s=StorageService(settings.database_url)
print('connected OK')
"
```

### Solution

- Confirm the directory is writable.
- **Run only one worker process.** Multiple Uvicorn workers break both the
  in-memory job registry and SQLite writes.
- For concurrency, switch to PostgreSQL via `DATABASE_URL`.

---

## 12. Log file not appearing

### Problem

`logs/app.log` is missing or empty.

### Cause

The logger is configured by `main.py` at import (`get_logger("ram_intel", ...)`).
The `api.py` path does not call `get_logger` directly, so **log records from
Uvicorn-driven runs may not be written to the file** — orchestrator events are
emitted by module-level loggers (`logging.getLogger("ram_intel.orchestrator")`)
that rely on the root/`ram_intel` logger configuration.

### Diagnosis

```bash
dir logs
python main.py run --input input/ram_flights_sample.csv
dir logs
```

### Solution

Use the CLI for full file logging, or add explicit logger configuration to
`api.py` at startup:

```python
from utils.logger import get_logger
logger = get_logger("ram_intel", settings.logs_dir, settings.log_level)
```

> `TODO — Requires confirmation`: whether the company wants the API path to
> configure file logging on startup. Currently the CLI does, the API does not.

---

## 13. Dashboard shows stale or missing data

### Problem

The dashboard behaves oddly after a restart — polls return 404, or results
disappear.

### Cause

**Job state is in-memory.** `_jobs` and `_searches` in `api.py` are plain
dicts. Restarting the service discards them; polling a pre-restart job id
returns **404 `No search found with id`**.

### Solution

Re-run the search after a restart. Reports already written to
`output/reports/` survive.

**Prevention:** persist job state in the database (see `PROJECT-HANDOVER.md`
§10, improvement 2).

---

## 14. Getting more help

### Enable debug logging

```env
LOG_LEVEL=DEBUG
```

Restart the service.

### Watch the browser

```env
PLAYWRIGHT_HEADLESS=false
```

Restart, then run one search and watch what Kayak actually does. **Do not
leave this on** — it is slow and not suitable for unattended runs.

### Useful commands

```bash
# Health
curl http://127.0.0.1:8000/health

# Config
curl http://127.0.0.1:8000/api/config

# Recent failures
grep -E '"level":"(ERROR|CRITICAL)"' logs/app.log | tail -30

# Circuit breaker events
grep 'circuit_breaker_tripped' logs/app.log

# Scrape + parse only, with diagnostics
python main.py debug-scrape --input input/ram_flights_sample.csv --source kayak --limit 1

# Tests (no network)
python -m pytest tests -q
```

### Information to include when escalating

- Route, date, cabin
- The exact error text
- Relevant lines from `logs/app.log`
- The screenshot from `output/raw_captures/` if a scrape failed
- What the same search shows on kayak.com right now
