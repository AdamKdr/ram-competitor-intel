# Examples

Safe, shareable sample inputs and outputs. Everything here is real output
produced by the delivered system — nothing is hand-written — but the
larger payloads have been trimmed for readability.

---

## Directory

```
examples/
├── README.md                              (this file)
├── input/
│   └── ram_flights_sample.csv             Sample batch input file
└── output/
    ├── search_response.example.json       Dashboard search result (trimmed)
    ├── competitor_report.example.xlsx     Batch report (Excel, 3 sheets)
    └── competitor_report.example.csv      Batch report (flat CSV)
```

---

## Input

### `input/ram_flights_sample.csv`

The sample batch input, identical to `input/ram_flights_sample.csv` in the
project root.

```csv
Flight,Origin,Destination,Date
AT200,CMN,CDG,2026-09-15
AT250,CMN,MAD,2026-10-15
```

Four columns, header row required, column names case-insensitive
(`Flight`, `Origin`, `Destination`, `Date`). `.xlsx` and `.xls` are also
accepted by the loader; CSV is shown here because it is diff-friendly.

Two rows is the minimum useful batch: `AT200` on a route with many
competitors (Casablanca → Paris CDG) and `AT250` on a shorter one
(Casablanca → Madrid).

**Note:** the dates in this file are fixed. They were in the future when
this package was produced (2026-09-01). The API rejects past dates with
`date must not be in the past: <date>`, so substitute current future dates
before using this file.

---

## Output

### `output/search_response.example.json`

A real response from `GET /api/search/{job_id}` after a live Kayak search
completed.

**Query:** CMN → CDG, 2026-10-15, economy.
**Captured:** 2026-09-01. **Duration:** 18.1 s.

**Trimmed.** `competitors` is truncated to 6 of 28 entries and
`ram_offers` to 4 of 20. `result.stats` is left at the real values from the
full run, so the counts do not add up to the arrays in front of you — that
is expected:

```json
"stats": { "raw_rows_scraped": 51, "competitors_found": 28, "ram_offers_found": 20 }
```

Shape of the response:

| Path | Meaning |
| ---- | ------- |
| `status` | `"completed"`, `"running"`, or `"failed"` |
| `query` | What was requested. Note `flight_date` here — the **request** field is `date`, the stored record uses `flight_date`. See [`docs/setup.md`](../docs/setup.md) §9. |
| `result.sources` | Which scrapers ran |
| `result.competitors[]` | Non-RAM flights, cheapest first |
| `result.ram_offers[]` | Royal Air Maroc flights on the same route/date |
| `result.stats` | Row counts |
| `result.currencies` | Distinct currencies present |
| `result.mixed_currency` | `true` if more than one currency — **prices are never converted** |
| `result.failures` | Per-source failures; empty is good |
| `error` | Populated only when `status` is `"failed"` |

Each competitor/offer entry:

```json
{
  "airline": "Air France",
  "airline_iata": "AF",
  "departure": "2026-10-15T14:55",
  "arrival": "2026-10-15T19:55",
  "arrival_next_day": false,
  "duration_minutes": 240,
  "stop_count": 0,
  "stop_label": "Direct",
  "cabin": "economy",
  "cabin_label": "Economy Cabin",
  "cabin_bag_count": null,
  "cabin_bag_state": "unknown",
  "checked_bag_count": null,
  "checked_bag_state": "unknown",
  "price": 127.0,
  "currency": "USD",
  "source": "kayak",
  "confidence": 0.8,
  "operating_airline": null
}
```

Three fields repay explanation, because they are commonly misread:

- **`confidence: 0.8` is the practical maximum for Kayak, not a sign of a
  problem.** The score starts at 1.0 and loses 0.2 for each of: missing
  flight number, missing departure time, missing price. Kayak rows never
  carry flight numbers, so 0.8 is a normal, fully-populated row.
- **`cabin_bag_state` / `checked_bag_state` may be `"unknown"`.** Baggage
  comes from a tooltip Kayak renders per row; when it is absent the system
  reports `unknown` rather than guessing. Never read `unknown` as "no
  baggage".
- **`cabin` is the requested cabin, not a per-row observation.** Kayak rows
  carry no cabin data. Cabin is passed once as a URL parameter
  (`?fs=cabin=<code>`) and applies to every row. See
  [`docs/architecture.md`](../docs/architecture.md).

### `output/competitor_report.example.xlsx`

A real batch report, downloaded through `GET /sessions/{job_id}/report`.
Three sheets:

| Sheet | Purpose |
| ----- | ------- |
| **Competitor Overview** | One row per RAM flight: route, date, competitor count, cheapest competitor, cheapest price, nearest-departure competitor. |
| **Competitor Detail** | One row per competitor flight found. 13 columns. |
| **Run Summary** | Session id, status, counts, timings. |

Header row of **Competitor Detail**:

```
RAM Flight | Airline | Flight # | Dep Time | Arr Time | Duration (min) |
Stops | Cabin | Price | Currency | Source | Confidence | Codeshare?
```

`Flight #` is empty in this example. That is the Kayak limitation
described above, not missing data — Kayak's result rows do not expose
flight numbers.

### `output/competitor_report.example.csv`

The same report in flat CSV form, obtained with
`GET /sessions/{job_id}/report?format=csv`. First data rows:

```csv
RAM Flight,Airline,Flight #,Dep Time,Arr Time,Duration (min),Stops,Cabin,Price,Currency,Source,Confidence,Codeshare?
AT200,Air France,,2026-09-15 07:35:00,2026-09-15 11:45:00,190,0,economy,129.0,USD,kayak,0.8,False
AT200,Nouvelair,,2026-09-15 09:20:00,2026-09-15 17:35:00,435,1,economy,283.0,USD,kayak,0.8,False
AT200,Lufthansa,,2026-09-15 01:25:00,2026-09-15 09:40:00,435,1,economy,295.0,USD,kayak,0.8,False
```

**This file is from a different run than the JSON example.** The CSV and
XLSX come from a batch run dated 2026-09-15; the JSON comes from a
dashboard search dated 2026-10-15. They are not two views of the same
result — they are two separate samples included because each shows a
different output path.

---

## Provenance and safety

| File | Origin | Real or synthetic? |
| ---- | ------ | ------------------ |
| `input/ram_flights_sample.csv` | Checked-in project sample | Sample data, committed with the project |
| `output/search_response.example.json` | Live Kayak run, 2026-09-01, trimmed | **Real** |
| `output/competitor_report.example.xlsx` | Live Kayak batch run, 2026-09-01 | **Real** |
| `output/competitor_report.example.csv` | Live Kayak batch run, 2026-09-01 | **Real** |

**These files are safe to share.** They contain public flight schedule and
fare information only:

- No credentials, tokens, or API keys.
- No session identifiers. This matters — the raw HTML captures in
  `output/raw_captures/` *do* contain Kayak session tokens and were
  deliberately **not** included here. See
  [`docs/security.md`](../docs/security.md) §5.1.
- No personal data of any kind.
- No internal system paths, hostnames, or user names — with one caveat:
  the **Run Summary** sheet of the `.xlsx` contains a session UUID. That is
  a random identifier, not sensitive, but it is instance-specific.

The airline names, prices, and times are real data captured from a public
website on 2026-09-01 and are already stale. Do not use them as a
reference for current fares.

---

## Reproducing these examples

Start the service, then:

```bash
# 1. Live dashboard search → produces a response like search_response.example.json
curl -X POST http://127.0.0.1:8000/api/search \
  -H "Content-Type: application/json" \
  -d '{"origin":"CMN","destination":"CDG","date":"<future date>","cabin":"economy"}'
# Poll GET /api/search/{job_id} until status is "completed"

# 2. Batch run → produces a report like competitor_report.example.xlsx
curl -X POST http://127.0.0.1:8000/sessions/from-text \
  -H "Content-Type: application/json" \
  -d "{\"csv_content\":\"Flight,Origin,Destination,Date\nAT200,CMN,CDG,<future date>\n\"}"
# Poll GET /sessions/{id}, then download GET /sessions/{id}/report
```

Use a future date — past dates are rejected (see above).

Prices and availability will differ from the captured examples. That is
expected: these are live scrapes of a live site.
