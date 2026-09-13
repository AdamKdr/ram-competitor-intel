# How to run this project

Quick reference. Every command below was executed successfully on
2026-09-02 against the live Kayak source.

> Paths below are written as `D:\ram-competitor-intel` — where the project
> lived on the development machine. **Substitute the folder you extracted
> the project into**; nothing else changes.

There are **three ways to run it**. Pick one:

| You want to… | Use | Section |
| ------------ | --- | ------- |
| Click through results in a browser | Dashboard | [2](#2-dashboard-the-usual-way) |
| Produce an Excel/CSV report | CLI batch | [4](#4-cli-batch-no-server) |
| Have n8n drive it on a schedule | n8n workflow | [5](#5-n8n-scheduled) |

All three run the same scraping pipeline. They differ only in how you start
it and how you get the results out.

---

## 1. One-time setup

Skip this if `.venv` already exists (it does on this machine).

```bash
cd D:\ram-competitor-intel

python -m venv .venv
.venv\Scripts\activate                       # Windows
pip install -r requirements.txt
playwright install chromium                 # ~120 MB, downloads the browser
```

**`playwright install chromium` is mandatory and easy to forget.** `pip`
installs the Python package; this installs the actual browser binary.
Without it you get "Executable doesn't exist" on the first scrape.

Verify the browser resolves before you trust anything else:

```bash
.venv\Scripts\python.exe -c "from playwright.sync_api import sync_playwright; \
from pathlib import Path; \
p=sync_playwright().start(); \
print(p.chromium.executable_path, Path(p.chromium.executable_path).exists()); \
p.stop()"
```

Expected: a path ending `chrome.exe` followed by `True`.

---

## 2. Dashboard (the usual way)

### Start the server

```bash
cd D:\ram-competitor-intel
.venv\Scripts\activate
python -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Leave this terminal open. You should see:

```
INFO:     Uvicorn running on http://127.0.0.1:8000
INFO:     Application startup complete.
```

> **Use `127.0.0.1`, not `0.0.0.0`.** Every endpoint is unauthenticated —
> anyone who can reach the port can read competitor pricing and make your
> machine launch Chromium against Kayak. `127.0.0.1` is the only thing
> currently protecting it. See `DELIVERY/docs/security.md` §7.

### Open it

Go to **<http://127.0.0.1:8000/>**.

Enter three things: origin (`CMN`), destination (`CDG`), and a **future**
date. Press Search. A live scrape takes **15–20 seconds** — the spinner is
not stuck.

### Check it's healthy

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok","active_sources":["kayak"]}
```

### Stop it

`Ctrl+C` in the server terminal.

---

## 3. Driving the API directly

Same server as above. Useful for testing and for wiring other tools.

```bash
# Start a search — returns immediately with a job_id
curl -X POST http://127.0.0.1:8000/api/search ^
  -H "Content-Type: application/json" ^
  -d "{\"origin\":\"CMN\",\"destination\":\"CDG\",\"date\":\"2026-10-15\",\"cabin\":\"economy\"}"

# Poll until status is "completed" or "failed"  (~15-20 s)
curl http://127.0.0.1:8000/api/search/<job_id>
```

Results live under `result` in the response — `result.competitors`,
`result.ram_offers`, `result.stats`. Not at the top level.

Cabin values: `economy`, `premium_economy`, `business`, `first`.
The request field is **`date`**, not `flight_date`.

---

## 4. CLI batch (no server)

Produces the Excel + CSV report directly. No server needed.

```bash
cd D:\ram-competitor-intel
.venv\Scripts\activate
python main.py run-and-report --input input/ram_flights_sample.csv
```

Verified output:

```
Session completed: 9948bdb7-4f50-4bd1-892c-8eb634565755
Report written to: D:\ram-competitor-intel\output\reports\competitor_report_9948bdb7.xlsx
```

Took **21 s for two flights**. The report has three sheets:
`Competitor Overview`, `Competitor Detail`, `Run Summary`.

### Input file format

Header is required, and the columns are case-insensitive:

```csv
Flight,Origin,Destination,Date
AT200,CMN,CDG,2026-10-15
AT250,CMN,MAD,2026-10-15
```

### Other subcommands

```bash
python main.py run          --input <file>            # scrape + store, no report
python main.py report       --input <file>            # report on an existing session
python main.py debug-scrape --input <file> --limit 1  # raw rows only; use when the parser breaks
```

`debug-scrape` is the one to reach for when results look wrong — it prints
raw scraped rows without any filtering or storage.

---

## 5. n8n (scheduled)

The server must be running (section 2) — n8n calls it over HTTP.

1. Import `n8n_workflow.json` into n8n.
2. Set the variable `API_BASE_URL` to `http://127.0.0.1:8000`
   (n8n → Settings → Variables). It defaults to `localhost:8000` if unset.
3. Replace the **Build RAM Flight List** node with your real source.
4. Set the output path in **Save Report To Disk**.
5. Swap **Manual Trigger** for a **Schedule Trigger** to automate it.

> ⚠️ **The shipped sample dates are `2026-07-15` — already in the past.**
> The batch endpoint does *not* reject past dates, so running it unchanged
> gives you a green execution and an **empty report**. Change the dates
> first. (The dashboard endpoint *does* reject them; the batch one doesn't.)

---

## 6. Tests

```bash
cd D:\ram-competitor-intel
.venv\Scripts\activate
python -m pytest tests/ -q
# 17 passed in 1.23s
```

Fast and offline — no network, no browser. Run this after any change to
parsers or the matching logic.

Note there is **no** `pytest.ini`, `conftest.py`, or `pyproject.toml`, so
pytest must be invoked **from the project root** or imports will fail.

---

## 7. When it breaks

**Zero results but no error** — check the date first, then:

```bash
python main.py debug-scrape --input input/ram_flights_sample.csv --limit 1
```

If that returns rows but the full run doesn't, it's matching logic. If it
returns nothing, Kayak's layout changed and the selectors in
`config/sources.yaml` need updating — this is the most common long-term
failure and it happens without warning.

**"Executable doesn't exist"** — you skipped `playwright install chromium`.

**Port 8000 already in use** — another server is running, or:

```bash
python -m uvicorn api:app --host 127.0.0.1 --port 8001
```

Full diagnostics: `DELIVERY/docs/troubleshooting.md`.

---

## 8. What a good run looks like

CMN → CDG, 2026-10-15, economy (live, 2026-09-02):

```
raw rows scraped   51
competitors found  28
RAM offers found   18
currency           USD   (Kayak always returns USD)
mixed_currency     false
failures           0
elapsed            16 s
confidence          0.8 for every row
```

`confidence` is 0.8, not 1.0, and that is expected: Kayak's result rows
don't expose flight numbers, so the scorer always deducts for that. 0.8 is
the practical maximum for this source.

Baggage fields are populated where Kayak exposes them. In the run above,
cabin bag was resolved for 24 of 28 competitors; checked bag for 14 of 28.
`unknown` means "Kayak didn't say" — **not** "no bag included".
