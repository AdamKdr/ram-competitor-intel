# Maintenance

Whoever runs this system after handover inherits one recurring job above
all others: **the scraper will break, because Kayak will change.**
Everything in this document is organised around that fact.

---

## 1. Maintenance model in one paragraph

The pipeline has one genuinely fragile component — a set of CSS selectors
in `config/sources.yaml` that describe Kayak's current HTML. Those
selectors are extracted from a real page by hand, and Kayak generates
class names that look auto-generated and change without notice. When they
change, parsing silently returns zero or partial rows. The business logic
(the other 90% of the codebase) is stable and covered by 17 unit tests.
So: **most maintenance effort belongs on selector upkeep and monitoring,
not on the code.**

---

## 2. Scheduled tasks

| Frequency | Task | Why | Reference |
| --------- | ---- | --- | --------- |
| **After every deploy** | Live smoke test (one search, one report) | The only thing that proves the scrapers still work | [`testing.md`](testing.md) §7 |
| **Daily** | Check the previous day's runs succeeded | Silent failures produce empty reports, not errors | §7 |
| **Daily** | Check disk usage of `output/` and `input/` | Unbounded retention | §10 |
| **Weekly** | Compare one result against Kayak manually | Catches silent data drift a green run won't | §4.3 |
| **Weekly** | Review `logs/app.log` for `WARNING`/`ERROR` | Early signal of selector drift | §8 |
| **Monthly** | `pip list --outdated`; review and update | Dependency currency | §3 |
| **Monthly** | Verify backups exist and are recent | Backups nobody checks are not backups | [`security.md`](security.md) §10 |
| **Monthly** | Run the retention cleanup | Disk and data-exposure hygiene | §10 |
| **Quarterly** | Rehearse a restore from backup | Untested restores fail when needed | [`security.md`](security.md) §10.4 |
| **Quarterly** | Rotate any credentials that exist | None today | [`security.md`](security.md) §9 |
| **On Kayak layout change** | Recapture HTML, update selectors | The system's main failure mode | §4 |

---

## 3. Dependency updates

### 3.1 Currently installed versions

Verified on 2026-09-01 with `pip freeze` in the project virtual
environment (Python 3.11.9):

| Package | Installed | Required by `requirements.txt` |
| ------- | --------- | ------------------------------ |
| `fastapi` | 0.139.0 | `>=0.111` |
| `uvicorn` | 0.51.0 | `>=0.30` |
| `starlette` | 1.3.1 | (transitive, via FastAPI) |
| `pydantic` | 2.13.4 | `>=2.7` |
| `pydantic-settings` | 2.14.2 | `>=2.3` |
| `SQLAlchemy` | 2.0.51 | `>=2.0` |
| `alembic` | 1.18.5 | `>=1.13` |
| `playwright` | 1.61.0 | `>=1.44` |
| `fast-flights` | 3.0.2 | `>=3.0.2` |
| `beautifulsoup4` | 4.15.0 | `>=4.12` |
| `lxml` | 6.1.1 | `>=5.2` |
| `selectolax` | 0.4.10 | (transitive, via fast-flights) |
| `pandas` | 3.0.3 | `>=2.2` |
| `openpyxl` | 3.1.5 | `>=3.1` |
| `PyYAML` | 6.0.3 | `>=6.0` |
| `tenacity` | 9.1.4 | `>=8.3` |
| `python-multipart` | 0.0.32 | `>=0.0.9` |
| `fast-flights` deps | `primp` 1.3.1, `protobuf` 7.35.1, `pyee` 13.0.1 | transitive |
| `pytest` | 9.1.1 | `>=8.2` |

### 3.2 How to update

```bash
# Windows
.venv\Scripts\python.exe -m pip install --upgrade -r requirements.txt

# Linux / macOS
python -m pip install --upgrade -r requirements.txt
```

Then immediately run the full verification sequence in §11. Requirements
are specified as lower bounds with no upper pins, so `--upgrade` will take
the newest version of everything, including major-version jumps. **Do not
run this unattended on a production system.**

### 3.3 The one update that needs a second step

`playwright` ships browser binaries separately from the Python package.
After upgrading the `playwright` package you **must** reinstall the
browser, or scraping will fail with a "browser not found" error:

```bash
playwright install chromium
```

There is no automated check for this. If searches start failing
immediately after a dependency update and the logs mention a missing
executable, this is why.

### 3.4 Update risk, ranked

| Change | Risk | Why |
| ------ | ---- | --- |
| `playwright` major | **High** | Needs `playwright install chromium` afterwards; browser behaviour can shift. |
| `fast-flights` major | **High** | It is a reverse-engineered protobuf client. A Google protocol change breaks it silently. Only affects the disabled `google_flights` source. |
| `pandas` major | **Medium** | Report generation and CSV loading depend on it. |
| `pydantic` major | **Medium** | All domain models and settings. |
| `SQLAlchemy` major | **Medium** | All persistence goes through `StorageService`. |
| `fastapi` / `starlette` / `uvicorn` | **Low–Medium** | Well-behaved, but the API surface is the integration point for n8n. |
| `beautifulsoup4`, `lxml`, `selectolax` | **Low** | Parsing primitives. |
| `openpyxl` | **Low** | Excel writing only. |
| `tenacity` | **Low** | Retry decorator. |

### 3.5 Recommended additions

- **Pin versions.** Add upper bounds (`fastapi>=0.111,<1.0`) or a fully
  resolved lockfile. Unbounded ranges mean an unattended reinstall can
  silently pull a breaking major version.
- **Add `pip-audit`** (or equivalent) to CI for known-vulnerability
  scanning. Not currently configured.
- **Test against updates before deploying them** — see §11.

---

## 4. Scraper maintenance (the main job)

### 4.1 How you will find out it broke

Usually **not** by an exception. A Kayak layout change typically produces:

- a completed run with **zero** competitors, or
- a completed run with rows that are missing prices, times, or airlines, or
- rows where the price is attached to the wrong flight.

The run reports `status: completed`. The report file is generated. Nothing
errors. The data is simply wrong or empty.

**This is why the weekly manual cross-check (§2) is not optional.**

### 4.2 Recovering from a layout change

1. **Capture current HTML.** Run a search with debug capture enabled. The
   scraper writes to `output/raw_captures/`:
   - `kayak_{flight}_{timestamp}_{jobid}.html` — full page HTML
   - `kayak_{flight}_{timestamp}_{jobid}.png` — screenshot

   If parsing is failing, these are written automatically on failure.
   `main.py debug-scrape` triggers a deliberate capture.

2. **Open the screenshot first.** It answers the most important question in
   one glance: did a real results page load, or did Kayak serve a captcha,
   an error page, or a "no results" page?

3. **Locate the new selectors.** In the HTML, find a result row and
   identify the elements carrying airline, times, stops, duration, price,
   and baggage. Kayak's structure is described in detail in
   [`architecture.md`](architecture.md) — read that section before
   guessing.

4. **Update `config/sources.yaml`, not the Python.** Selectors live in
   config precisely so a layout change does not require a code change.
   Update the `selectors:` block under `kayak:`.

5. **If the structure itself changed** (for example, price is no longer in
   a sibling column joined by a shared ancestor), config cannot express
   it — the parsing logic in `parsers/kayak.py` must change. That file's
   docstring documents the current structure and should be updated
   alongside.

6. **Re-verify against the live site** (§4.3) before declaring it fixed.

7. **Save a sanitised fixture** into `tests/fixtures/` and add a parser
   test. This is the single highest-value test the project does not have —
   see [`testing.md`](testing.md) §8, P1. Strip `<script id="jsonData_*">`
   blocks first: they contain Kayak session tokens
   ([`security.md`](security.md) §5.1).

### 4.3 The weekly cross-check

Take one route and date the system searched within the last 24 hours. Open
Kayak manually in a normal browser with the same route, date, and cabin.
Compare:

| Field | What to check |
| ----- | ------------- |
| Airline names | Do they match, including codeshare wording? |
| Departure / arrival times | Exact match? |
| Stop counts | Match? |
| Duration | Match? |
| **Prices** | Match, in the same currency? |
| Row count | Is the system finding a comparable number of results? |

Record the comparison. If prices are systematically off, or the currency
differs, stop using the output until it is understood.

---

## 5. Workflow updates (n8n)

The workflow is in `workflows/n8n_workflow.json` in this package, and at
`n8n_workflow.json` in the project root. It is **inactive** as delivered
(`"active": false`).

To update it:

1. Edit in the n8n editor.
2. Export: **Workflow → Download** (or `⋮ → Download`).
3. Replace `n8n_workflow.json` in the project root.
4. Commit the new file.
5. Update the copy in this delivery package if this package is the
   distribution channel.

### 5.1 Things that commonly need changing after import

| Item | Where | Notes |
| ---- | ----- | ----- |
| `API_BASE_URL` | n8n variable, referenced as `{{ $vars.API_BASE_URL \|\| 'http://localhost:8000' }}` | Every HTTP node reads it. Set it in n8n Settings → Variables, or the default `localhost:8000` is used. |
| The hardcoded flight list | **Build RAM Flight List** Code node | Ships with sample rows. Replace with the company's real source (Google Sheets, Airtable, database). |
| Poll interval | **Wait Before Poll** node | 5 seconds as delivered. A real run takes ~20–30 s per flight, so expect several polls. |
| Output path | **Save Report To Disk** node | `/data/ram_competitor_report_<id>.xlsx`. `/data/` is a container convention and may not exist — point it somewhere writable. |
| Trigger | **Manual Trigger** node | As delivered it is manual. Replace with a Schedule/Cron node for recurring runs. |

### 5.2 Workflow version drift

n8n auto-adjusts node type versions on import. If the exported JSON is
imported into an n8n instance significantly newer than the one that
exported it, node `typeVersion` values may be upgraded. Re-test the
workflow after import; do not assume a successful import means a working
workflow.

---

## 6. Configuration changes

| Change | How | Risk |
| ------ | --- | ---- |
| Active sources | Edit `active_sources` in `config/settings.py`. **Not** settable via env var. | Enabling `google_flights` activates an unverified source. |
| Selectors, timeouts, cabin codes | `config/sources.yaml` | Changing selectors wrongly breaks parsing silently. |
| Database | `DATABASE_URL` env var | Changing away from SQLite makes the URL secret-bearing. Requires code changes — see [`configuration.md`](configuration.md). |
| Delays, retries, timeouts, log level | Env vars | Lowering `REQUEST_*_DELAY` increases request rate — get sign-off first ([`security.md`](security.md) §11). |

After any change: restart the service (settings are read at import time,
except `active_sources` change requires restart too) and re-run §11.

---

## 7. Monitoring

**There is no monitoring in the delivered system.** No metrics endpoint,
no alerting, no health dashboard, no external uptime check. This section
describes the minimum viable substitute.

### 7.1 What exists

| Check | Endpoint / method | Notes |
| ----- | ----------------- | ----- |
| Liveness | `GET /health` → `{"status":"ok","active_sources":["kayak"]}` | Proves the process is up. **Does not prove scraping works.** |
| Job status | `GET /sessions/{job_id}` | Per-run only. |
| Search status | `GET /api/search/{job_id}` | Per-run only. |
| Logs | `logs/app.log` | JSON lines. |

### 7.2 Minimum monitoring to add

1. **Uptime check** on `GET /health` — catches a dead process. Cheap.
2. **Alert on zero-result runs.** This is the failure mode that matters
   (§4.1) and nothing currently catches it. Add a check on
   `result.stats.competitors_found == 0` after each scheduled run.
3. **Alert on `status: failed`.** Currently a failed job is only visible to
   whoever polls for it.
4. **Disk usage alert** on `output/` and `input/`.
5. **Freshness alert**: if no successful run has completed in 48 hours on a
   schedule that should run daily, something is wrong.

### 7.3 Suggested thresholds

| Metric | Warn | Investigate |
| ------ | ---- | ----------- |
| `competitors_found` for a known-busy route | < 5 | 0 |
| Run duration for one flight | > 60 s | > 120 s |
| `raw_rows_scraped` vs typical (was 51 for CMN→CDG) | < 20 | < 5 |
| Consecutive failed runs | 1 | 2 |
| `logs/app.log` size growth | — | Sudden spike indicating a retry storm |

Baseline figures quoted above come from a single observed run
(2026-09-01) and should be recalibrated against a week of real runs before
being used as alert thresholds.

---

## 8. Logs

### 8.1 Location and format

- Directory: `logs/` (configurable via `settings.logs_dir`).
- Active file: `logs/app.log`.
- Format: **JSON lines**, one object per event, produced by
  `utils/logger.py`.

```json
{"timestamp":"2026-09-01T21:26:03+0100","level":"INFO","logger":"scrapers.kayak",
 "message":"Scraped 51 rows","source":"kayak","job_id":"..."}
```

Anything passed via `extra={...}` is merged into the object as a flat key,
which makes logs grep-able and ready for a log aggregator without changing
call sites.

### 8.2 Rotation

**Already configured and working.** `TimedRotatingFileHandler` with
`when="midnight"` and `backupCount=14`:

- Rotates daily at midnight.
- Keeps 14 backup files (`app.log.2026-08-23`, etc.).
- Older files are deleted automatically by the handler.

No external logrotate configuration is needed. As delivered there were 8
files.

### 8.3 What to look for

```bash
# Errors and warnings (PowerShell)
Select-String -Path logs/app.log -Pattern '"level":"(ERROR|WARNING)"'

# Errors and warnings (Linux/macOS/Git Bash)
grep -E '"level":"(ERROR|WARNING)"' logs/app.log
```

Specific patterns worth grepping for:

| Pattern | Means |
| ------- | ----- |
| `CaptchaDetectedError` | Kayak served a captcha. Stop, slow down, wait. |
| `ParserStructureError` | Expected elements missing — **strong signal of a layout change** (§4). |
| `RetryableError` | Transient failure; expected occasionally. |
| `FatalError` | Non-retryable; the run aborts. |
| `Circuit breaker` | A source has failed 5+ times consecutively and is disabled. |
| `scraped 0 rows` / zero counts | The silent-failure mode. Investigate immediately. |

### 8.4 Log level

Set `LOG_LEVEL=DEBUG` for troubleshooting. **Do not leave it on `DEBUG` in
production** — it logs scraped values and considerably increases volume.

---

## 9. Failure handling

### 9.1 What the system does automatically

| Failure | Built-in response |
| ------- | ----------------- |
| Transient scrape error | Retry with exponential backoff, `min(2**attempt, 20)` seconds, up to `MAX_RETRIES_PER_JOB` (default 3). |
| Non-retryable error (`FatalError`) | Abort that flight; other flights in the batch continue. |
| Captcha detected | `CaptchaDetectedError` — aborts. Does not retry, because retrying a captcha makes things worse. |
| 5+ consecutive failures on one source | Circuit breaker opens; the source is skipped for the rest of the run. |
| Individual flight fails in a batch | The batch continues. Failures are recorded in `result.failures`. |
| Browser timeout | Screenshot + HTML saved to `output/raw_captures/` for diagnosis. |

### 9.2 What a human must do

| Symptom | Action |
| ------- | ------ |
| Run completes with 0 competitors | **Treat as a layout change until proven otherwise.** §4.2. |
| `CaptchaDetectedError` | Stop scheduled runs. Increase delays. Wait before resuming. Repeated captchas indicate request volume is too high. |
| Circuit breaker open | Check whether Kayak is blocking, or whether the selectors broke. The breaker does not distinguish. |
| All searches timing out | Check network egress, proxy settings, and whether Chromium can launch at all. |
| Report missing or empty | `generate_report` runs on first download request. If the session did not complete, there is nothing to generate. Check `GET /sessions/{id}` first. |
| Prices look wrong | Manual cross-check (§4.3). Do not act on the data until resolved. |
| n8n workflow fails at **Fetch Report** | The session was not `completed` yet. Increase the wait or poll more times. |
| n8n fails at **Save Report To Disk** | Output path not writable. §5.1. |
| Service returns 404 for a job id it just created | The service restarted — job state is in memory and is lost on restart. Re-run. Never run with multiple workers. |

### 9.3 Known limitation: job state is lost on restart

`_jobs` and `_searches` in `api.py` are in-memory dictionaries. **Any
restart discards all job state.** In-flight runs are lost, and completed
results become unreachable even if the report file exists on disk.

Consequences for maintenance:
- Do not restart the service while runs are in flight.
- Moving to persistent job storage (the existing database, via
  `StorageService`) is the documented fix
  ([`architecture.md`](architecture.md)).

---

## 10. Retention and cleanup

**No cleanup job exists.** Nothing deletes old uploads, reports, or
captures. Create one.

| Path | Recommended retention | Command (Linux/macOS) |
| ---- | --------------------- | --------------------- |
| `output/raw_captures/` | 7 days | `find output/raw_captures -type f -mtime +7 -delete` |
| `output/reports/` | 90 days | `find output/reports -type f -mtime +90 -delete` |
| `input/upload_*.csv` | 30 days | `find input -name 'upload_*' -type f -mtime +30 -delete` |
| `logs/` | **None needed** | Handled by the application — 14 days (§8.2). |

On Windows, use a scheduled task with PowerShell:

```powershell
Get-ChildItem output\raw_captures -File |
  Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-7) } |
  Remove-Item -Confirm:$false
```

**Test any cleanup command with `-WhatIf` (PowerShell) or by replacing
`-delete` with `-print` before running it for real.**

Do **not** add `output/` or `input/upload_*` to a cleanup job that also
touches `database/` — the database is the historical record
([`security.md`](security.md) §10).

---

## 11. Post-change verification sequence

Run this after **any** change: dependency update, selector change,
configuration change, n8n workflow change, or deployment.

```bash
# 1. Unit tests — fast, catches business-logic regressions
.venv\Scripts\python.exe -m pytest tests/ -v
# Expected: 17 passed

# 2. Start the service
.venv\Scripts\python.exe -m uvicorn api:app --port 8000

# 3. Liveness
curl http://127.0.0.1:8000/health
# Expected: {"status":"ok","active_sources":["kayak"]}

# 4. Live smoke test — the only check that proves scraping works
#    Use the dashboard at http://127.0.0.1:8000, or:
curl -X POST http://127.0.0.1:8000/api/search ^
  -H "Content-Type: application/json" ^
  -d "{\"origin\":\"CMN\",\"destination\":\"CDG\",\"date\":\"<a future date>\",\"cabin\":\"economy\"}"
# Then poll GET /api/search/{job_id} until status is "completed"

# 5. Batch path
curl -X POST http://127.0.0.1:8000/sessions/from-text ^
  -H "Content-Type: application/json" ^
  -d "{\"csv_content\":\"Flight,Origin,Destination,Date\nAT200,CMN,CDG,<future date>\n\"}"
# Then poll GET /sessions/{id} and download GET /sessions/{id}/report

# 6. Manual cross-check against Kayak (weekly, or after any selector change)
```

Reference results for step 4, from a run executed 2026-09-01
(CMN → CDG, 2026-10-15, economy):

| Metric | Observed |
| ------ | -------- |
| Duration | 18.1 s |
| `raw_rows_scraped` | 51 |
| `competitors_found` | 28 |
| `ram_offers_found` | 20 |
| Currency | USD |
| `mixed_currency` | false |
| `failures` | `[]` |

A result materially different from this — particularly zero competitors —
means the change broke something.

---

## 12. Database maintenance

| Task | How | Frequency |
| ---- | --- | --------- |
| Backup | Python `sqlite3` backup API — see [`security.md`](security.md) §10.3 | Daily |
| Verify backup | Open it and count rows | Monthly |
| Rehearse restore | Restore to a scratch location, start the service, run a search | Quarterly |
| Reclaim space | `VACUUM;` after bulk deletions | As needed |
| Check integrity | `PRAGMA integrity_check;` | After any crash or disk error |

Current size: **126,976 bytes** (5 tables). Row counts as of 2026-09-01:
`competitor_flights` 173, `historical_prices` 172, `ram_flights` 5,
`search_jobs` 9, `search_sessions` 5.

At this scale no tuning is needed. The points to watch:

- **SQLite is single-writer.** If the system ever needs multiple workers
  or multiple hosts, migrate to PostgreSQL. The `StorageService` facade
  exists so this is a contained change
  ([`architecture.md`](architecture.md)).
- **Growth is unbounded.** Every run adds rows. If retention matters, add
  a purge job for `historical_prices` and `competitor_flights` older than
  the business needs. No such job exists.

**No migrations have been authored.** Alembic is a dependency and
`database/migrations/` exists, but no migration revision has been created
— the schema is created directly from the ORM models. **TODO — Requires
confirmation:** whether Alembic is intended to be the migration
mechanism going forward. If so, the baseline revision needs to be
generated before any schema change is made.

---

## 13. External integration upkeep

| Integration | Maintenance burden | Notes |
| ----------- | ------------------ | ----- |
| **Kayak** (enabled) | **High** | Selector maintenance (§4). Also: captcha handling, request-rate discipline, and the standing legal question ([`security.md`](security.md) §11). |
| **Google Flights** (disabled) | **High if enabled** | Uses `fast-flights`, a third-party reverse-engineered protobuf client. Documented as unverified, with confirmed missing results and implausible prices in testing. Do not enable for decision-grade use without independent verification. |
| **n8n** | **Low** | Workflow maintenance only (§5). No credentials to rotate. |
| **Chromium / Playwright** | **Medium** | Browser binaries must be reinstalled after a `playwright` upgrade (§3.3). Browser updates can also change page rendering and therefore scraping behaviour. |
| **None other** | — | No LLM/AI service, no payment provider, no email, no cloud storage is integrated. |

---

## 14. Maintenance log

Keep a record of every change. The delivered system has no change-management
process, so start one:

| Date | Change | Reason | Verified by | Result |
| ---- | ------ | ------ | ----------- | ------ |
| 2026-09-01 | Initial delivery | — | 17/17 unit tests; live search CMN→CDG (51 raw → 28 competitors, 20 RAM); batch run (49 detail rows); n8n HTTP path (5 polls, 8,393-byte xlsx) | Passed |
| | | | | |

---

## 15. Known gaps in maintenance readiness

Honest accounting of what is **not** in place:

| Gap | Impact |
| --- | ------ |
| No monitoring or alerting of any kind | Failures are invisible until someone looks. |
| No alert on zero-result runs | The most likely failure mode is silent. |
| No retention/cleanup job | Disk and data-exposure grow without limit. |
| No backup job | Backups must be taken manually. |
| Restore never rehearsed | Unknown whether a restore works. |
| No CI | Nothing runs the tests automatically. |
| No dependency vulnerability scanning | Known-vulnerable packages would go unnoticed. |
| No pinned dependency versions | An unattended reinstall can pull breaking majors. |
| No parser regression fixtures | A layout change is only caught by manual cross-check. |
| No Alembic migration baseline | Schema changes have no managed path. |
| Job state lost on restart | In-flight runs and completed results disappear. |
| Single-process only | Cannot scale horizontally without code changes. |
