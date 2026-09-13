# Testing

This document states what automated tests exist, what they cover, what they
do **not** cover, and what should be added before this system is relied on
for business decisions.

## 1. Honesty policy for this document

> **Never claim that a test passed unless there is evidence that it was
> actually executed successfully.**

Every claim below is labelled with one of three statuses:

| Status | Meaning |
| ------ | ------- |
| **Executed — passing** | The command was actually run in the delivered project, and the output is quoted in this document. |
| **Recommended — not implemented** | No such test exists in the codebase. The row describes work that should be done, not work that was done. |
| **Manual — executed** | Not an automated test. A person (or a script driving a browser) ran it once, and the observed outcome is recorded here. |

There are exactly **17 automated tests** in this project. There is **no**
test for the API layer, the scrapers' network paths, the reporting layer,
the database layer, or the front end. Those gaps are enumerated in §6.

---

## 2. How to run the tests

From the project root, with the virtual environment activated:

```bash
# Windows
.venv\Scripts\python.exe -m pytest tests/ -v

# Linux / macOS
python -m pytest tests/ -v
```

Or simply `pytest tests/ -v` if `pytest` is on your `PATH`.

There is **no** `pytest.ini`, `pyproject.toml`, `setup.cfg`, `tox.ini`, or
`conftest.py` in the project. `pytest` resolves its rootdir by discovery,
so it must be invoked from the project root or imports will fail. Test
discovery also relies on the project root being on `sys.path` (there are no
`__init__.py`-based package installs), so running `pytest` from inside
`tests/` will not work.

`pytest` is listed in `requirements.txt` (`pytest>=8.2`) and is therefore
installed by the standard dependency install documented in
[`setup.md`](setup.md).

---

## 3. Verified test run — executed, passing

Executed on **2026-09-01** in the delivered project:

```
platform win32 -- Python 3.11.9, pytest-9.1.1, pluggy-1.6.0
rootdir: D:\ram-competitor-intel
plugins: anyio-4.14.1
collected 17 items

tests/unit/test_google_flights_scraper.py::test_direct_flight_maps_correctly PASSED       [  5%]
tests/unit/test_google_flights_scraper.py::test_connecting_flight_counts_stops_and_full_duration PASSED [ 11%]
tests/unit/test_google_flights_scraper.py::test_missing_airlines_list_falls_back_to_unknown PASSED [ 17%]
tests/unit/test_kayak_improvements.py::test_scroll_stops_early_once_results_plateau PASSED [ 23%]
tests/unit/test_kayak_improvements.py::test_scroll_respects_max_results_cap_on_unbounded_growth PASSED [ 29%]
tests/unit/test_kayak_improvements.py::test_kayak_parser_picks_cheapest_of_multiple_fare_tiers PASSED [ 35%]
tests/unit/test_kayak_improvements.py::test_kayak_parser_single_price_still_works PASSED [ 41%]
tests/unit/test_matching_service.py::test_excludes_rams_own_flight PASSED                [ 47%]
tests/unit/test_matching_service.py::test_excludes_ram_operated_codeshare PASSED           [ 52%]
tests/unit/test_matching_service.py::test_keeps_third_party_codeshare PASSED              [ 58%]
tests/unit/test_matching_service.py::test_excludes_wrong_route_and_date PASSED             [ 64%]
tests/unit/test_matching_service.py::test_deduplicate_keeps_highest_confidence PASSED      [ 70%]
tests/unit/test_normalization_service.py::test_parse_duration_to_minutes PASSED           [ 76%]
tests/unit/test_normalization_service.py::test_parse_stop_count PASSED                    [ 82%]
tests/unit/test_normalization_service.py::test_combine_date_and_clock_time PASSED          [ 88%]
tests/unit/test_normalization_service.py::test_normalize_produces_expected_confidence_and_codeshare_flag PASSED [ 94%]
tests/unit/test_normalization_service.py::test_normalize_lowers_confidence_for_missing_fields PASSED [100%]

============================= 17 passed in 0.60s ==============================
```

Runtime is 0.60 s because every test is a pure unit test with no I/O, no
database, and no network. **A green test run here says nothing about
whether the scrapers still work** — see §6.

---

## 4. What the existing tests cover

### 4.1 `tests/unit/test_normalization_service.py` (5 tests)

Pure-function coverage of `utils/time_utils.py` and
`services/normalization_service.py`.

- `parse_duration_to_minutes` — `"2h 35m"`, `"45m"`, `"3h"`, `""`, `None`.
- `parse_stop_count` — `"Direct"`, `"Nonstop"`, `"1 stop"`, `"2 stops"`,
  `None` (defaults to 0).
- `combine_date_and_clock_time` — joins a `date` with a `"HH:MM"` string.
- Codeshare detection — `"Air France (operated by KLM)"` is split into
  `airline_name="Air France"`, `is_codeshare=True`,
  `operating_airline="klm"`.
- Confidence scoring — asserts `1.0` for a complete row and `0.4` for a row
  missing flight number, departure time, and price (`1.0 − 0.2 × 3`).

### 4.2 `tests/unit/test_matching_service.py` (5 tests)

Coverage of `services/matching_service.py`, the rules that decide which
scraped flights count as *competitors*.

- RAM's own flights are excluded (`AT`, `Royal Air Maroc`).
- RAM-operated codeshares are excluded even when marketed by another
  airline.
- Third-party codeshares are **kept**.
- Wrong-route and wrong-date candidates are excluded.
- `deduplicate_across_sources` keeps the highest-confidence duplicate.

### 4.3 `tests/unit/test_kayak_improvements.py` (4 tests)

- Scroll loop stops early once the result count plateaus (fake page whose
  `count()` returns `[5, 10, 15, 20, 25, 25, 25]`).
- Scroll loop respects `max_results` even when the count never plateaus
  (fake page counting to 500 in steps of 5).
- `KayakParser` picks the **cheapest** of multiple price elements in one
  row — the real Kayak DOM emits one price element per fare tier, and this
  asserts `5800 MAD` wins over `6200 MAD`.
- Single-price rows still parse (backward compatibility), asserted in EUR
  to confirm currency is read from the text, not assumed.

These two parser tests are the only tests that touch real HTML parsing, and
they use small inline HTML fixtures, not saved Kayak pages.

### 4.4 `tests/unit/test_google_flights_scraper.py` (3 tests)

Coverage of `GoogleFlightsScraper._itinerary_to_row`, using hand-built
`fast_flights` model objects.

- Direct flight maps correctly; duration is computed from wall-clock
  departure/arrival (245 min for 10:25 → 14:30), not by summing leg
  durations.
- Connecting flight reports `stop_count == 1` and the **full door-to-door**
  duration (440 min for 06:00 → 13:20, which correctly includes the
  layover rather than summing 210 + 80).
- Empty `airlines` list falls back to `"Unknown"`.

> **Note:** these tests cover the Google Flights adapter, which is **not
> enabled** in the delivered configuration (`active_sources = ["kayak"]`)
> and is documented as unverified. See
> [`configuration.md`](configuration.md). The tests are still valid — they
> pin the row-mapping logic — but passing them does not mean live Google
> Flights scraping works.

---

## 5. Test coverage matrix

Legend: **E** = Existing automated test · **R** = Recommended, not
implemented · **M** = Manual verification only, executed once.

| # | Area | What should be verified | Status | Executed? | Evidence |
| - | ---- | ----------------------- | ------ | --------- | -------- |
| 1 | Duration parsing (`"2h 35m"`, `"45m"`, empty, `None`) | Pure function | **E** | Yes | `test_parse_duration_to_minutes` — passed |
| 2 | Stop-count parsing (`Direct`/`Nonstop`/`1 stop`) | Pure function | **E** | Yes | `test_parse_stop_count` — passed |
| 3 | Date + clock-time composition | Pure function | **E** | Yes | `test_combine_date_and_clock_time` — passed |
| 4 | Codeshare splitting and flagging | Pure function | **E** | Yes | `test_normalize_produces_expected_confidence_and_codeshare_flag` — passed |
| 5 | Confidence scoring decays by 0.2 per missing field | Pure function | **E** | Yes | `test_normalize_lowers_confidence_for_missing_fields` — passed |
| 6 | RAM's own flights excluded from competitors | Business rule | **E** | Yes | `test_excludes_rams_own_flight` — passed |
| 7 | RAM-operated codeshares excluded | Business rule | **E** | Yes | `test_excludes_ram_operated_codeshare` — passed |
| 8 | Third-party codeshares retained | Business rule | **E** | Yes | `test_keeps_third_party_codeshare` — passed |
| 9 | Wrong route / wrong date excluded | Business rule | **E** | Yes | `test_excludes_wrong_route_and_date` — passed |
| 10 | Cross-source dedup keeps highest confidence | Business rule | **E** | Yes | `test_deduplicate_keeps_highest_confidence` — passed |
| 11 | Kayak scroll loop stops on plateau | Scraper control flow | **E** | Yes | `test_scroll_stops_early_once_results_plateau` — passed |
| 12 | Kayak scroll loop honours `max_results` | Scraper control flow | **E** | Yes | `test_scroll_respects_max_results_cap_on_unbounded_growth` — passed |
| 13 | Kayak parser picks cheapest fare tier | Parser | **E** | Yes (HTML fixture) | `test_kayak_parser_picks_cheapest_of_multiple_fare_tiers` — passed |
| 14 | Kayak parser handles single-price rows | Parser | **E** | Yes (HTML fixture) | `test_kayak_parser_single_price_still_works` — passed |
| 15 | Google Flights row mapping (direct / connecting / unknown) | Adapter | **E** | Yes (model fixtures) | 3 tests — passed |
| 16 | Input CSV/Excel validation and error messages | Input layer | **R** | No | — |
| 17 | `StorageService` round-trip (write → read back) | Persistence | **R** | No | — |
| 18 | Report generation produces 3 sheets with correct headers | Reporting | **R** | No | — |
| 19 | `/health` returns 200 | API | **R** | No (verified manually) | See §7 |
| 20 | `/api/search` rejects bad IATA / date / cabin | API | **R** | No (verified manually) | See §7 |
| 21 | `/api/search` → poll → completed result | API | **R** | No (verified manually) | See §7 |
| 22 | `/sessions/from-text` → poll → report download | API | **R** | No (verified manually) | See §7 |
| 23 | Unknown job id → 404 | API | **R** | No (verified manually) | See §7 |
| 24 | Retry / backoff behaviour on `RetryableError` | Resilience | **R** | No | — |
| 25 | Circuit breaker opens after 5 consecutive failures | Resilience | **R** | No | — |
| 26 | Captcha detection raises `CaptchaDetectedError` | Resilience | **R** | No | — |
| 27 | Mixed-currency results are flagged, never converted | Correctness | **R** | No | — |
| 28 | Kayak parser against a **saved real** results page | Scraper regression | **R** | No | — |
| 29 | End-to-end live Kayak search | Integration | **R** | No (verified manually) | See §7 |
| 30 | Dashboard renders results in a real browser | Front end | **R** | No (verified manually) | See §7 |
| 31 | PDF export via print stylesheet | Front end | **R** | No (verified manually) | See §7 |
| 32 | Concurrency: two simultaneous searches | Runtime | **R** | No | — |

Rows 1–15 are the 17 existing tests (three files contribute multiple rows).
Rows 16–32 are **recommendations only** and have not been written.

---

## 6. Gap analysis — what a green test run does not tell you

This is the most important section for anyone signing off on the system.

The 17 passing tests exercise **pure functions and small HTML fixtures**.
They do **not** touch:

1. **The network.** No test opens a browser, loads Kayak, or calls
   `fast-flights`. If Kayak changes its DOM tomorrow, all 17 tests still
   pass and the system returns zero results.
2. **The database.** `StorageService` has zero automated coverage.
3. **The API.** None of the eight endpoints in `api.py` are tested.
4. **The reporting layer.** No test asserts the Excel workbook's sheet
   names, headers, or row counts.
5. **The input layer.** `load_ram_flights` — the entry point for every
   batch run — has no automated coverage.
6. **The front end.** `web/` has no test of any kind.
7. **Concurrency and resilience.** Retry, backoff, and the circuit breaker
   are untested.

The practical consequence: **the test suite is a regression net for
business logic, not a health check for the system.** A live smoke test
(§7) is required to know the scraper still works, and should be run after
every deployment and on a schedule.

---

## 7. Manual verification performed — executed

These are not automated tests. They were run once, on 2026-09-01, against
the delivered project. They are recorded here because they are the only
evidence that the system works end to end. **They must be re-run after any
change to the scrapers or Kayak's markup.**

| # | What was run | Observed result |
| - | ------------ | --------------- |
| 1 | `pytest tests/ -v` | 17 passed in 0.60 s |
| 2 | Live dashboard search: CMN → CDG, 2026-10-15, economy | Completed in **18.1 s**. 51 raw rows scraped → **28 competitors** and **20 RAM offers**. Currency: USD. Mixed-currency flag: false. No failures. |
| 3 | Batch CLI run (`run-and-report`) over the sample CSV | Completed in **~28 s**. **49 detail rows**. 3-sheet Excel report written. |
| 4 | n8n HTTP path: `POST /sessions/from-text` → poll → `GET /sessions/{id}/report` | **5 polls over ~20 s** to completion. `.xlsx` download **8,393 bytes**; `.csv` download **2,427 bytes**. |
| 5 | Offline mock-source run (`active_sources = ["mock"]`) | 3-sheet report produced from fixture data in EUR, with no network access. |
| 6 | Input validation of all five `InputValidationError` paths | Exact messages recorded in [`troubleshooting.md`](troubleshooting.md#10-invalid-input) §10. |
| 7 | API validation of all seven rejection paths on `POST /api/search` | Exact messages recorded in [`setup.md`](setup.md) §9. |
| 8 | 404 handling for unknown job id and unknown session id | `No search found with id <id>` / `No session found with id <id>` |
| 9 | Dashboard smoke test in headless Chromium | Page loads, search form submits, results table populates, column order and labels match the documented schema. |
| 10 | Favicon and static assets | `/favicon.ico`, `/favicon-32.png`, `/ram-logo.png`, `/apple-touch-icon.png` all return HTTP 200 with correct `Content-Type`. |

Row 2 is the only evidence that live Kayak scraping currently works, and it
is a point-in-time observation.

---

## 8. Recommended additions, in priority order

These do not exist yet. They are listed with enough specificity to be
implemented directly.

### P1 — Kayak parser regression fixtures (highest value)

Save 2–3 **real** Kayak results pages to `tests/fixtures/` (the directory
currently contains only `.gitkeep`) and assert the parser extracts the
expected rows, prices, currencies, and baggage states from them.

This is the single change that would convert "we hope Kayak hasn't
changed" into "we'll know within seconds". It also removes the dependency
on live scraping for the most brittle part of the system.

Sanitise the saved HTML first — see
[`security.md`](security.md#5-sensitive-data-in-the-repository) for why raw
captures contain session tokens.

### P2 — API tests

Requires `httpx` (not currently in `requirements.txt`; `fastapi.testclient`
depends on it). Add `httpx` as a dev dependency, then cover rows 19–23 of
§5 with `TestClient`. Stub `run_live_search` and `run_search_session` so the
tests never touch the network.

### P3 — Input and storage round-trip tests

Cover rows 16–17 of §5. Both are cheap: write a temp CSV, load it, assert
the rows; write a flight record through `StorageService`, read it back.

### P4 — Report structure test

Cover row 18 of §5. Assert the three sheet names
(`Competitor Overview`, `Competitor Detail`, `Run Summary`) and the header
row of each. This catches silent breakage when columns are added.

### P5 — CI

There is **no** CI configuration in this project — no `.github/`, no
`Jenkinsfile`, no pipeline of any kind. Adding a job that runs
`pip install -r requirements.txt` followed by `pytest tests/` on every push
is worthwhile, but note from §6 that it would only catch business-logic
regressions unless P1 is done first.

---

## 9. Test fixtures

| Path | Contents |
| ---- | -------- |
| `tests/fixtures/` | Contains only `.gitkeep`. **Empty.** |
| `tests/integration/` | Contains only `__init__.py`. **No integration tests exist.** |

All fixtures are currently inline: HTML strings live in
`test_kayak_improvements.py`, and Google Flights fixtures are hand-built
`fast_flights` model objects. There are no saved HTML pages, no golden
files, and no database fixtures.

`tests/integration/` being an empty package is a signal — the directory was
scaffolded for integration tests that were never written. Use it for P1–P4
above rather than adding more files under `tests/unit/`.

---

## 10. Summary for sign-off

| Question | Answer |
| -------- | ------ |
| Do the existing tests pass? | **Yes — 17/17, executed 2026-09-01, 0.60 s.** |
| Are there integration tests? | **No.** `tests/integration/` is empty. |
| Is there CI? | **No.** |
| Is there coverage measurement? | **No.** No coverage plugin is installed or configured. |
| Does a green test run prove the scrapers work? | **No.** See §6. |
| Has the system been verified end to end? | **Yes, manually, on 2026-09-01.** See §7. Re-run before relying on it. |
| What is the single highest-value test to add? | A Kayak parser test against a saved real results page (§8, P1). |
