# RAM Competitor Flight Intelligence — PoC

> **Note on this document.** This is the original developer README. It is
> superseded by the delivery package README for anything about deployment,
> operations, or the n8n integration. Two statements below are out of date:
> n8n integration **now exists** (`api.py` + `n8n_workflow.json`), and
> `RAM_Competitor_Intel_PoC_Blueprint.md` is **not included** in this
> package.

A modular Python pipeline that takes RAM's daily flight schedule and finds
competing airline flights on the same routes/dates, normalizes the data,
matches genuine competitors, and produces an Excel/CSV report.

This is a **Proof of Concept**: no orchestration engine (n8n) yet, one
source adapter built out, designed so every seam is ready for both without
rework. See `RAM_Competitor_Intel_PoC_Blueprint.md` (shared alongside this
code) for the full architecture rationale.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Run end-to-end with the built-in mock source (no network/browser needed —
# proves the whole pipeline works before you touch a live site):
python main.py run-and-report --input input/ram_flights_sample.csv
```

This produces `output/reports/competitor_report_<session>.xlsx` (3 sheets:
Competitor Overview, Competitor Detail, Run Summary) plus a flat CSV.

## Switching to a real, live source (Kayak)

The mock source (`scrapers/mock.py` + `parsers/mock.py`) exists so the
pipeline is provably correct without needing network/browser access. To
scrape Kayak for real:

```bash
pip install playwright
playwright install chromium
```

Then edit `config/settings.py`:

```python
active_sources: list[str] = ["kayak"]          # or ["mock", "kayak"] while developing
```

The real adapter is already implemented in `scrapers/kayak.py` +
`parsers/kayak.py`, using selectors defined in `config/sources.yaml` — if
Kayak changes its page layout, update the YAML selectors first; only fall
back to editing the parser code if the structural change is deep enough
that selectors alone can't express it.

**Expect to need to babysit this.** Kayak (and every other OTA/metasearch
site) actively detects and blocks automated browsers. Rate limits,
occasional captchas, and selector drift are normal — that's exactly why
the orchestrator has retry/backoff and a per-source circuit breaker
(Section 9 of the blueprint), and why raw HTML captures can be saved to
`output/raw_captures/` for debugging when a parser starts failing.

## Project layout

See `RAM_Competitor_Intel_PoC_Blueprint.md` Section 2 for the full
folder-by-folder rationale. Short version:

- `models/` — typed domain objects (Pydantic) + persistence objects (SQLAlchemy ORM)
- `scrapers/` — one module per source; fetches raw HTML/JSON only
- `parsers/` — one module per source; turns raw content into loose dicts
- `services/` — the actual business logic (input loading, normalization,
  matching, storage, orchestration, reporting)
- `config/` — env-driven settings + per-source YAML (selectors, rate limits)
- `tests/unit/` — fast, no-network tests against the matching/normalization logic
- `tests/fixtures/` — (empty in the PoC) where saved real HTML pages go
  once you're developing against live Kayak/Google Flights output

## Running tests

```bash
pytest tests/unit -v
```

## Adding a second source (Google Flights, Skyscanner, Expedia)

1. Add a `scrapers/<source>.py` implementing `BaseScraper.execute()`
2. Add a `parsers/<source>.py` implementing `BaseParser.parse()`
3. Add its config block to `config/sources.yaml`
4. Register it in `main.py`'s `_build_adapters()`
5. Add it to `active_sources` in `config/settings.py`

No other file should need to change — that's the point of the adapter
pattern (blueprint Section 15).

## Path to n8n

`main.py` exposes exactly two operations n8n will eventually call:

```python
run_search_session(input_file_path: str) -> str        # returns session_id
generate_report(session_id: str, output_format: str) -> str  # returns file path
```

These are wrapped in `api.py` for n8n to call over HTTP:

```
POST /sessions/from-text       start a batch run with the flight list as JSON
GET  /sessions/{id}            poll until status is "completed" / "failed"
GET  /sessions/{id}/report     download the generated .xlsx (or .csv)
GET  /health                   reachability check
```

Start the service with `uvicorn api:app --host 0.0.0.0 --port 8000` and
point the n8n HTTP Request node at `http://<host>:8000`. The included
`n8n_workflow.json` already wires this exact sequence. No scraping /
parsing / matching logic changes.

## Web dashboard (live, single-route view)

`api.py` also serves a small browser dashboard at `http://<host>:8000/`:

```
GET  /              the dashboard (static files served from ./web)
GET  /api/config    tells the UI which sources are live
POST /api/search    start a live competitor search for one route + date
GET  /api/search/{id}  poll until the search completes
```

Type an origin, a destination and a date and the dashboard runs the same
Kayak scraper as the batch pipeline, captures RAM's own fares on that route
as your baseline automatically (no flight number needed), and renders
competitor fares with company name, flight details and price. Print the page
to export a PDF (A4 landscape).

The dashboard shares the scrape / parse / normalize /
match / dedup chain with the batch pipeline via `services/live_search.py`,
so the two never drift on what counts as a "competitor".

## Known PoC limitations (by design, not oversight)

- Only one live scraping adapter is fully implemented (Kayak); Google
  Flights/Skyscanner/Expedia are stubbed in `config/sources.yaml` with
  notes on the recommended approach for each.
- SQLite, not PostgreSQL — swap via `DATABASE_URL` when concurrency needs grow.
- No proxy/session rotation yet — add if/when IP-based rate limiting becomes
  a bottleneck.
- Nearby-airport matching (e.g. treating ORY as a CDG-area competitor) is
  out of scope; matching is exact IATA-code only.
