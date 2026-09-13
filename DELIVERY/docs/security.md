# Security

This document records the security posture of the system **as delivered**,
the audit that was performed, and the work required before it is exposed to
anything wider than a trusted internal network.

---

## 1. Summary of the audit

| Check | Result |
| ----- | ------ |
| Hard-coded secrets in source code | **None found.** Scan described in §2. |
| Secrets in `config/`, `n8n_workflow.json`, `web/` | **None found.** |
| Credentials required by the application | **None.** No API keys, tokens, or logins are needed to run it. |
| Credential blocks in the n8n workflow | **Zero.** Verified programmatically. |
| `.env` file present in the delivered tree | **No.** Only `.env.example`, which contains placeholders only. |
| Authentication on the HTTP API | **None.** Every endpoint is unauthenticated. See §7. |
| Version control in use | **None.** The project is not a git repository. A `.gitignore` has now been created (§5.4) but has not been exercised. See §5.2. |
| Sensitive data at rest | **Yes — third-party session tokens in `output/raw_captures/`.** See §5. |

The system's security posture is currently "trusts its network completely".
That is acceptable for a single-user tool on a workstation; it is not
acceptable for a shared or internet-exposed deployment.

---

## 2. Secret scan — method and result

A pattern scan was run across all first-party code and configuration:

```
grep -rInE "(api[_-]?key|secret|password|passwd|bearer |aws_|AKIA|
            sk-[A-Za-z0-9]{20}|ghp_|xox[baprs]-|BEGIN [A-Z ]*PRIVATE KEY)"
     --include="*.py" --include="*.yaml" --include="*.yml" --include="*.json"
     --include="*.js" --include="*.css" --include="*.md" --include="*.txt"
     --include="*.example"
     api.py main.py models parsers scrapers services utils config web tests
```

Result: **no matches** (exit code 1).

Scope note: `.venv/`, `output/`, `input/`, `logs/`, `database/`, and the
root-level scratch files were excluded — see §5 for why `output/` matters
and was scanned separately.

---

## 3. How secrets are managed

**There are none to manage.** This is a deliberate property of the design,
not an oversight:

- Kayak is scraped through a normal Chromium session. It requires no
  account, no API key, and no login.
- Google Flights (present but **disabled** in the delivered configuration)
  uses the `fast-flights` library's reverse-engineered protobuf protocol.
  It likewise requires no account.
- The database is a local SQLite file with no credentials.
- The n8n workflow uses plain HTTP Request nodes with **no credential
  blocks** — verified: `any node with credentials: []`, and the workflow
  JSON has no top-level `credentials` key.

### 3.1 If credentials are ever added

No mechanism exists today. If a future change introduces one (an
authenticated data source, an S3 upload destination, an SMTP notification),
the correct place is:

1. Add the variable to `config/settings.py` as an **optional** field with
   no default, so a missing value fails loudly at startup rather than
   silently doing nothing.
2. Add it to `.env.example` with a placeholder, never a real value.
3. Read it from the environment. `settings.py` uses `pydantic-settings`
   with `extra="ignore"`, so unknown environment variables are ignored
   rather than raising — which also means a **typo in a secret's name will
   not be caught**. Verify new secrets are actually read.
4. Add it to the rotation schedule in §9.

Do **not** add credentials to `config/sources.yaml`. That file is
configuration, committed to version control, and has no secret-handling
concept.

---

## 4. Environment variables

Every environment variable the application reads is listed here. **None of
them is a secret.**

| Variable | Default | Sensitive? | Notes |
| -------- | ------- | ---------- | ----- |
| `DATABASE_URL` | `sqlite:///database/ram_intel.db` | No | Would become sensitive if changed to PostgreSQL — the URL would then contain a password. |
| `MAX_CONCURRENT_JOBS` | `3` | No | Concurrency cap for batch runs. |
| `MAX_RETRIES_PER_JOB` | `3` | No | Retry count per flight. |
| `JOB_TIMEOUT_SECONDS` | `45` | No | Per-flight timeout. |
| `PLAYWRIGHT_HEADLESS` | `true` | No | Set `false` to watch the browser (debugging only). |
| `REQUEST_MIN_DELAY_SECONDS` | `1.5` | No | Lower bound of the polite-delay window. |
| `REQUEST_MAX_DELAY_SECONDS` | `4.0` | No | Upper bound of the polite-delay window. |
| `LOG_LEVEL` | `INFO` | No | `DEBUG` writes considerably more, including scraped values. |

`active_sources` is **not** settable via environment variable. It is a
`list[str]` field in `config/settings.py`, and `pydantic-settings` does not
parse a comma-separated string into a list field without a custom parser.
Edit `config/settings.py` directly. This is documented in `.env.example`.

---

## 5. Sensitive data in the repository

### 5.1 Finding (Medium): third-party session tokens in raw captures

`output/raw_captures/` contains **229 files** as delivered. A targeted
scan found **106 of them** embed Kayak's own analytics payload, which
includes:

```json
{"vertical":"flight","pageId":"results","loginState":"notloggedin",
 "utoken":"<redacted — a real Kayak session token was here>",
 "sessionId":"<redacted — a real Kayak session id was here>", ...}
```

*(The values are redacted here. The point of the example is the field
names, not the values — and reproducing real third-party session material
in a document that is about not leaking it would defeat the purpose.)*

`utoken`, `sessionId`, and `formToken` are **Kayak's session identifiers
for the automated browser session**. They are not company secrets, but
they are third-party session material that:

- could be replayed against Kayak, and
- would allow an unauthorised party to act within that browsing session.

They are written because the scraper saves the full page HTML on failure
(and, in debug mode, on success) so that a broken selector can be
diagnosed after the fact. That diagnostic value is real — the selectors in
`config/sources.yaml` were derived from these files — but the retention is
currently unbounded.

**Recommended remediation:**

1. Add `output/` to `.gitignore` (see §5.4).
2. Add a retention job that deletes raw captures older than 7 days, or
   disables capture entirely once selectors are stable.
3. If a capture must be shared (for example, attached to a bug report),
   strip the `<script id="jsonData_*">` blocks first.
4. Never commit these files to a shared repository.

### 5.2 Finding (High): the project is not under version control

The delivered project is **not a git repository**. As originally assessed
it also had **no `.gitignore`**; that half has since been remediated
(§5.4 — the file now exists at the project root, but has not been
exercised). If the project were placed under version control **without**
the `.gitignore`, the following would be committed:

| Path | Contents | Should be committed? |
| ---- | -------- | -------------------- |
| `database/ram_intel.db` | 126,976 bytes. All scraped competitor prices and run history. | **No** |
| `input/upload_*.csv` | 29 uploaded flight lists. Business route/date planning data. | **No** |
| `output/reports/` | 66 generated `.xlsx`/`.csv` reports. | **No** |
| `output/raw_captures/` | 229 HTML/PNG captures, 106 containing third-party tokens (§5.1). | **No** |
| `logs/` | 8 log files including `app.log` and dated rotations. | **No** |
| `.venv/` | The entire virtual environment. | **No** |
| `__pycache__/`, `.pytest_cache/` | Build artifacts. | **No** |
| Root scratch files (`.example_search.json`, `.last_search.json`, `.smoke_ui.py`, `.verify_baggage.py`, `.last_n8n_report.xlsx`, …) | Working files from development sessions. | **No** |

**This must be resolved before the project is pushed anywhere.** Create the
`.gitignore` in §5.4 and verify with `git status --ignored` before the
first commit.

### 5.3 Finding (Low): unbounded artifact retention

Nothing deletes old uploads, reports, or captures. Disk use grows without
limit and the sensitive-data exposure in §5.1 grows with it.

**Logs are the exception — they are already rotated.** `utils/logger.py`
uses a `TimedRotatingFileHandler` with `when="midnight"` and
`backupCount=14`, so at most 14 daily files are retained. As delivered
there were 8. No action needed for logs.

For the rest, see [`maintenance.md`](maintenance.md) §10 for a retention
schedule. No retention job exists today — it must be created.

### 5.4 The `.gitignore`

Create this file at the project root **before** running `git init`:

> **Status: done — but not exercised.** The `.gitignore` below is already in
> place: at the project root, in `source/` inside this delivery package
> (that folder *is* the project root once handed over), and again at the
> top level of this package. The project is still not a git repository, so
> `git status --ignored` has never been run against it. **Verify before the
> first commit.**

```gitignore
# --- Python ---
__pycache__/
*.py[cod]
*.egg-info/
.venv/
venv/
.pytest_cache/
.mypy_cache/
.ruff_cache/

# --- Application data (contains real business data — never commit) ---
database/*.db
database/*.sqlite
database/*.sqlite3

# --- Runtime artifacts ---
input/upload_*.csv
input/upload_*.xlsx
input/upload_*.xls
output/reports/
output/raw_captures/
logs/

# --- Local configuration ---
.env
.env.local
.env.*.local

# --- Editor / OS ---
.vscode/
.idea/
*.swp
.DS_Store
Thumbs.db

# --- Development scratch files ---
.example_search.json
.last_search.json
.last_n8n_report.xlsx
.example_report.xlsx
.smoke_ui.py
.verify_baggage.py
.kayak_verify.py
.build_desktop_delivery.py
```

*(The list above reproduces the `.gitignore` shipped at the root of this
package. The first seven were checked against the files actually present at
the project root on 2026-09-01: `.example_report.xlsx`,
`.example_search.json`, `.kayak_verify.py`, `.last_n8n_report.xlsx`,
`.last_search.json`, `.smoke_ui.py`, `.verify_baggage.py`. The last,
`.build_desktop_delivery.py`, is the script that assembled this package —
a development tool, not application code.)*

Note that `input/ram_flights_sample.csv` is deliberately **not** ignored —
it is a checked-in sample with no real business data. A copy is provided in
`examples/input/`.

---

## 6. Data sent to external services

### 6.1 Outbound

Only two external services are contacted, and only one is enabled by
default.

**Kayak** (enabled — `active_sources = ["kayak"]`)

A headless Chromium instance loads a URL of the form:

```
https://www.kayak.com/flights/{ORIGIN}-{DESTINATION}/{YYYY-MM-DD}?fs=cabin%3D{cabin_code}
```

The outbound data is therefore: an origin IATA code, a destination IATA
code, a date, and a cabin code. **No company identifier, user identity, or
credential is included in the request itself.**

Kayak also receives whatever an ordinary browser sends — the machine's IP
address, the Chromium user-agent string, and any cookies Chromium holds for
that domain. The scraper runs a persistent browser context, so **cookies
persist between runs**; if anyone has ever logged into Kayak from the same
user-data directory, that session data would be in scope. Nothing in the
code logs in, and the captures above show `"loginState":"notloggedin"`.

**Google Flights** (disabled in the delivered configuration)

Used only if `active_sources` is changed to include `"google_flights"`.
This path is documented as **unverified** — see
[`configuration.md`](configuration.md). It sends the same class of data
(route, date, cabin) to Google via the `fast-flights` library.

### 6.2 Inbound and at rest

Data stored locally:

| Data | Storage | Sensitivity |
| ---- | ------- | ----------- |
| Competitor flight prices, airlines, times | `database/ram_intel.db` (SQLite) | Commercially sensitive — this is the company's competitive intelligence output. |
| RAM flight lists (routes, dates, flight numbers) | `input/upload_*.csv` | Commercially sensitive — reveals route planning. |
| Generated reports | `output/reports/` | Same as the database. |
| Raw HTML captures | `output/raw_captures/` | Contains third-party tokens (§5.1). |
| Application logs | `logs/` | Low. Route/date/debug information. |

No personal data about individuals is collected, processed, or stored by
this system. It scrapes published flight schedules and fares only.

---

## 7. Access control

**There is none.** Every endpoint in `api.py` is unauthenticated:

| Endpoint | Exposed operation |
| -------- | ----------------- |
| `GET /health` | Reveals which sources are active. Low risk. |
| `POST /sessions/from-text` | **Starts a batch scraping run** on the host. |
| `POST /sessions` | Same, via file upload. |
| `GET /sessions/{job_id}` | Reads job status. |
| `GET /sessions/{job_id}/report` | **Downloads a report containing competitor pricing.** |
| `GET /api/config` | Configuration disclosure. Low risk. |
| `POST /api/search` | **Starts a live scraping run** on the host. |
| `GET /api/search/{job_id}` | Reads live search results. |
| `/` (static mount) | Serves the dashboard. |

Anyone who can reach the port can:
- read the company's competitor intelligence, and
- cause the host to launch Chromium instances against Kayak on demand.

The second point is a resource-exhaustion and reputational risk (scraping
traffic attributable to the company's IP), independent of the first.

### 7.1 Current exposure

As delivered, the service is started with:

```bash
uvicorn api:app --reload --port 8000
```

which binds to `127.0.0.1` — **loopback only, not reachable from the
network**. That is the only thing currently protecting it.

Note that `api.py`'s own docstring suggests
`uvicorn api:app --host 0.0.0.0 --port 8000`. **Do not use `--host 0.0.0.0`
without first implementing the controls in §7.2.** That flag binds to all
interfaces and would expose every endpoint above to the local network.

### 7.2 Required before any shared or exposed deployment

Listed roughly in order of value:

1. **Bind to loopback and put a reverse proxy in front.** nginx or Caddy
   terminating TLS, forwarding only to `127.0.0.1:8000`.
2. **Add authentication.** At minimum an API key checked by a FastAPI
   dependency on every route; properly, SSO/OIDC integrated with the
   company identity provider. There is no auth scaffolding in the codebase
   today — this is net-new work.
3. **Firewall the port.** Even with a proxy, the application port should
   not be reachable from outside the host.
4. **Rate-limit `POST /api/search` and `POST /sessions/*`.** Each call
   launches a browser and a background thread. There is no cap on
   concurrent searches (§8).
5. **Remove `--reload`.** The auto-reloader is a development feature and
   should never run in production.
6. **Set a request size limit** on `POST /sessions` (file upload) at the
   proxy.
7. **Restrict who can trigger scraping**, separately from who can read
   reports, if the two audiences differ.

---

## 8. Production security considerations

Beyond access control, these properties of the current implementation need
attention before production use.

| Issue | Detail |
| ----- | ------ |
| **No authentication or authorisation** | See §7. Net-new work. |
| **In-memory job registries** | `_jobs` and `_searches` in `api.py` are plain dicts. Any restart loses all job state, and the design is **single-process only** — running `--workers N` would give each worker its own registry, so polls would hit a worker that has never heard of the job and return 404. |
| **Unbounded concurrency** | Each `POST /api/search` spawns a `threading.Thread`. There is no limit on how many can run at once. `MAX_CONCURRENT_JOBS` applies to the batch pipeline, not to dashboard searches. |
| **No rate limiting** | Nothing throttles requests. |
| **Debug endpoints / verbose errors** | Exception messages are surfaced to the poller verbatim (`f"{type(exc).__name__}: {exc}"`). Helpful internally; a source of information disclosure if exposed. |
| **HTML injection surface** | Airline names come from scraped pages and are rendered in the dashboard. They must be escaped. This is handled in the current front end, but any new rendering path must preserve it. |
| **SQLite concurrency** | Fine for one process. Not suitable for multiple workers or multiple hosts. Migrating to PostgreSQL is the documented path (see [`configuration.md`](configuration.md)), and would make `DATABASE_URL` a secret-bearing value. |
| **`--reload` in production** | Disabled by following §7.2 item 5. |
| **Dependency vulnerabilities** | No scanning is in place. `pip-audit` or an equivalent should be added to CI. See [`maintenance.md`](maintenance.md). |

---

## 9. Credential rotation

There is nothing to rotate today. This section defines the procedure for
when that changes.

| Credential type | Rotation trigger | Procedure |
| --------------- | ---------------- | --------- |
| Application/database password (if PostgreSQL is adopted) | Every 90 days, and immediately on suspected compromise or staff departure | Rotate in the database, update the environment variable, restart the service. Update the secret store, not `.env`. |
| Third-party API keys (if a licensed data source replaces scraping) | Per the provider's policy, and every 90 days minimum | Generate new key, deploy, then revoke the old one — revoke only after confirming the new key works. |
| TLS certificates | Per provider expiry (typically 90 days for Let's Encrypt) | Automated renewal at the reverse proxy; monitor expiry. |
| n8n instance credentials | Company policy | Rotate in n8n's credential store. The delivered workflow holds no credentials, so nothing to rotate there. |

### 9.1 Immediate action if a secret is exposed

1. Revoke the credential at the provider — do this first, before
   investigating.
2. Determine the exposure window from logs.
3. Rotate and redeploy.
4. Check for unauthorised use during the window.
5. If the exposed material was committed to version control, note that
   **removing the commit is not sufficient** — the history still contains
   it. Rotate, always.

---

## 10. Backup procedures

### 10.1 What to back up

| Path | Why | Frequency |
| ---- | --- | --------- |
| `config/settings.py`, `config/sources.yaml` | Configuration. Irreplaceable if hand-tuned selectors are lost. | On change; keep in version control. |
| `database/ram_intel.db` | All historical competitor pricing. | Daily while in active use. |
| `.env` (if one exists) | Local configuration overrides. | On change. |
| `n8n_workflow.json` | The workflow definition. | On change; keep in version control. |

### 10.2 What not to back up

| Path | Why not |
| ---- | ------- |
| `output/raw_captures/` | Large, regenerable, and contains third-party tokens (§5.1). |
| `output/reports/` | Regenerable from the database. |
| `input/upload_*.csv` | Transient inputs; the underlying data lives in whatever system generated them. |
| `logs/` | Regenerable. |
| `.venv/` | Rebuild from `requirements.txt`. |

### 10.3 Backing up SQLite safely

Do **not** `cp` a live SQLite file — a copy taken mid-write can be
corrupt. Use SQLite's online backup API instead.

**On this machine the `sqlite3` command-line shell is NOT on `PATH`**
(verified), so use the Python form, which uses the same API:

```python
import sqlite3
src = sqlite3.connect("database/ram_intel.db")
dst = sqlite3.connect("database/ram_intel.db.bak")
src.backup(dst)
dst.close()
```

**This was executed** against the delivered database on 2026-09-01. The
backup was 126,976 bytes, byte-identical in size to the source, and
reopening it confirmed all five tables were readable:

| Table | Rows |
| ----- | ---- |
| `competitor_flights` | 173 |
| `historical_prices` | 172 |
| `ram_flights` | 5 |
| `search_jobs` | 9 |
| `search_sessions` | 5 |

If `sqlite3` **is** available on the target machine, the equivalent shell
command is:

```bash
sqlite3 database/ram_intel.db ".backup database/ram_intel.db.bak"
```

At 126,976 bytes, backups are trivial in cost. Note that `sqlite3` here is
a shell utility — do not invoke it from application code. The Python
`sqlite3` module must be used through `StorageService`, which is the only
SQLAlchemy caller in the codebase.

### 10.4 Restore

1. Stop the service.
2. Replace `database/ram_intel.db` with the backup.
3. Start the service.
4. Run a search (see [`testing.md`](testing.md) §7) and confirm results.

**What was verified:** the *backup* half — a backup was taken, reopened,
and confirmed readable with the row counts in §10.3.

**What was NOT verified:** the *restore* half. No backup has been copied
back over a live database and used to serve a request. Rehearse this
before relying on it: stop the service, restore the file, start the
service, run one search, confirm results.

### 10.5 Retention

| Data | Recommended retention |
| ---- | --------------------- |
| Raw captures (`output/raw_captures/`) | 7 days |
| Reports (`output/reports/`) | 90 days |
| Uploaded inputs (`input/upload_*`) | 30 days |
| Logs | Already handled — 14 days, enforced by the application (§5.3). No job needed. |
| Database | Determined by business need — it is the historical record |

No automated retention job exists. See [`maintenance.md`](maintenance.md).

---

## 11. Legal and compliance

- **TODO — Requires confirmation.** This system automates access to
  Kayak's website. Whether that is permissible under Kayak's terms of
  service, and under applicable law in the operating jurisdiction, is a
  **legal question that has not been assessed** and is outside the scope of
  this technical delivery. Obtain sign-off from the company's legal
  function before any production use.
- **TODO — Requires confirmation.** No personal data is collected, so GDPR
  obligations are unlikely to apply — but that determination belongs to the
  company's data protection function, not to this document.
- **TODO — Requires confirmation.** Whether the company has an existing
  commercial data-licensing relationship with a flight-data provider that
  this system duplicates or conflicts with.

The `REQUEST_MIN_DELAY_SECONDS` / `REQUEST_MAX_DELAY_SECONDS` settings
(default 1.5–4.0 s) exist to keep request volume low. Do not reduce them
without legal and operational sign-off.

---

## 12. Security checklist before deployment

- [ ] `.gitignore` from §5.4 created and verified with `git status --ignored`
- [ ] `output/raw_captures/` cleared before the first commit
- [ ] `database/ram_intel.db`, `input/upload_*`, `logs/` excluded from version control
- [ ] Service bound to `127.0.0.1`, **not** `0.0.0.0`
- [ ] Reverse proxy with TLS in front of the application
- [ ] Authentication enforced on every endpoint
- [ ] `--reload` removed from the startup command
- [ ] Rate limiting applied to `POST /api/search` and `POST /sessions/*`
- [ ] Single worker only (multiple workers break job polling — §8)
- [ ] Retention job scheduled for captures, reports, uploads, and logs
- [ ] Backup job scheduled (§10.3), and a restore rehearsed
- [ ] Legal sign-off on automated access to Kayak (§11)
- [ ] Dependency scanning added to CI
- [ ] `DEBUG` log level disabled in production (it logs scraped values)
