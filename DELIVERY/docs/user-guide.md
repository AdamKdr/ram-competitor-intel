# User Guide

For end users of the system. **No technical setup required** — this assumes
the system is already installed and running.

If you need to install it, see [`setup.md`](setup.md) instead.

---

## 1. What this system does

You give it a route and a date. It searches Kayak for **every** airline flying
that route on that date, removes Royal Air Maroc's own flights, and shows you
what the competition is charging.

Two ways to use it:

| | **Dashboard** | **Batch report** |
| --- | --- | --- |
| **Best for** | Ad-hoc "what's happening on CMN–CDG next month?" | The daily route list, as a spreadsheet |
| **You provide** | Origin, destination, date, cabin | A list of RAM flights |
| **You get** | An on-screen table | An Excel file |
| **How to run** | Type in your browser and press Search | Someone (or n8n) triggers it |

---

## 2. Accessing the system

Open in your browser:

```
http://<server-address>:8000/
```

Ask your administrator for `<server-address>`. If the system runs on your own
machine, it is `http://127.0.0.1:8000/`.

**The address must be on your internal network** — the system has no login, so
it is not exposed to the internet.

---

## 3. Running a search (dashboard)

### What you need to provide

| Field | What it means | Example |
| ----- | ------------- | ------- |
| **Origin** | 3-letter airport code you're flying from | `CMN` |
| **Destination** | 3-letter airport code you're flying to | `CDG` |
| **Date** | The travel date | `2026-10-15` |
| **Cabin** | Which cabin to price | Economy / Premium economy / Business / First |

Airport codes are the standard IATA three-letter codes — `CMN` Casablanca,
`CDG` Paris Charles de Gaulle, `MAD` Madrid, `LHR` London Heathrow, and so on.

**You do not need a RAM flight number.** The system finds RAM's own flights on
that route automatically and shows them separately as your baseline.

### Steps

1. Enter origin, destination, date, and pick a cabin.
2. Press **Search**.
3. Wait. **This takes 20–60 seconds** — the system is driving a real browser
   against the live Kayak site. The button shows progress ("Searching…", then
   "Scraping Kayak…").
4. Results appear when the scrape finishes.

### Why it takes so long

The system is not querying a database — it opens the real Kayak search page in
a browser, scrolls to load all results, and reads the prices off the screen.
That is inherently slow, and it is why the numbers are real.

---

## 4. Understanding the results

### The three summary cards (top)

| Card | What it tells you |
| ---- | ----------------- |
| **Route** | What you searched, the date, and the cabin |
| **Cheapest Competitor** | The lowest competitor fare found, and which airline |
| **Delta vs You** | How the cheapest competitor compares to RAM's cheapest fare on the same route |

The Delta card's sub-line shows the actual gap, e.g.
`−76.00 USD vs your 203.00 USD` — the competitor is **76.00 USD cheaper** than
RAM's cheapest fare.

- **A negative number means the competitor is cheaper than RAM.**
- A positive number means RAM is cheaper.

### The results table

Nine columns:

| Column | Meaning |
| ------ | ------- |
| **Company** | The competing airline |
| **Cabin** | The cabin you searched (e.g. `Economy Cabin`). It is the same on every row — one search returns one cabin. |
| **Departure** | Departure time |
| **Arrival** | Arrival time. A `+1` marker means it lands the next day. |
| **Stops** | `Direct`, `1 stop`, `2 stops` |
| **Duration** | Total travel time |
| **Cabin bag** | Carry-on allowance |
| **Checked bag** | Checked baggage allowance |
| **Price** | The fare, in its own currency |

Rows are sorted **cheapest first**. Click any column header to re-sort.

### Reading the baggage columns

Baggage is shown as a number plus a state, because the two are separate facts:

| Shows | Means |
| ----- | ----- |
| `1 incl.` | 1 bag is included in the quoted fare |
| `0 extra` | No bag included, but you can pay to add one — **so the real cost is higher than the shown price** |
| `not allowed` | Baggage is not permitted on this fare at any price |
| `unknown` | The source does not publish the allowance for this fare |

**`0 extra` is the one to watch.** A $60 fare with no bag is not cheaper than a
$90 fare with a bag included if you need to check one. The system deliberately
shows this rather than hiding it.

`unknown` is common — Kayak publishes "fee unknown" for many fares. The system
reports that honestly instead of guessing.

### Currency

Prices are shown in **whatever currency Kayak returned** (usually USD). The
system **never converts currencies**.

If a single search returns a mix of currencies, the results are flagged and no
single "cheapest" is claimed — comparing across currencies without conversion
would be misleading.

### At the bottom of the table

- A line stating RAM's cheapest fare on the route (your baseline).
- A note if baggage was not published for some fares.

---

## 5. Exporting to PDF

Press your browser's **Print** (`Ctrl+P`) and choose **Save as PDF**.

The page has a print stylesheet that:

- Hides the search form and buttons
- Switches to **A4 landscape**
- Repeats the table header on every page
- Adds a footer with route, date, cabin, sources, and generation timestamp

All rows fit on one page for typical result sizes (tested up to ~31 rows).

---

## 6. The batch report (Excel)

If someone runs the daily batch — directly or through n8n — you get an Excel
file named `competitor_report_<id>.xlsx` in the reports folder (or wherever
the n8n **Save Report To Disk** node is configured to write).

### Three sheets

**Competitor Overview** — one row per RAM flight:

| Column | Meaning |
| ------ | ------- |
| RAM Flight | Your flight number |
| Route | e.g. `CMN-CDG` |
| Date | Travel date |
| # Competitors Found | How many competing flights were found |
| Cheapest Competitor | Airline with the lowest fare |
| Cheapest Price | That fare |
| Nearest Departure Competitor | Competitor departing closest to your scheduled time |

**Competitor Detail** — one row per competing flight, 13 columns including
times, duration, stops, cabin, price, and confidence.

**Run Summary** — how the run went: flights processed, jobs succeeded/failed/
retried, sources used, total competitors found, duration.

A flat **CSV** of the detail sheet is written alongside the Excel file, for
loading into other tools.

### Confidence and the amber highlight

Every row carries a **confidence** score. In Excel, cells below **0.5** are
highlighted amber.

> **0.8 is normal, not a warning.** The score starts at 1.0 and loses 0.2 when
> a flight number is missing — and Kayak never publishes flight numbers on its
> result rows. So 0.8 is the practical maximum for Kayak data. Amber (< 0.5)
> means a row is also missing a time or a price, and should be treated with
> more caution.

---

## 7. If something goes wrong

### "No competitor fares were returned for this route and date."

This means the search completed but found nothing. Likely causes:

- **No competitors actually fly that route that day.** Genuine result.
- **The date is too far out** for airlines to have published fares.
- **Kayak's layout changed**, so the parser could not read the page.

Check by searching the same route/date directly on kayak.com. If the site shows
plenty of flights but our tool shows none, it is a parsing problem — tell your
administrator (see `troubleshooting.md`).

### The search stays on "Scraping Kayak…" for a long time

A run is normally 20–60 s. Beyond ~2 minutes, something is stuck:

- Kayak may be slow or rate-limiting.
- The page may have hit a bot challenge.

Wait it out once. If it repeats, tell your administrator.

### A price looks wrong

Compare it to the live site before escalating:

1. Open `https://www.kayak.com/flights/<ORIGIN>-<DESTINATION>/<DATE>`
2. Find the same airline and departure time.
3. Compare.

**Small differences are normal — airfares move constantly, sometimes within
minutes.** A price that moved a few percent is not an error. A price that is
wrong by an order of magnitude, or an airline/time that does not appear on the
page at all, is worth reporting.

### Some rows have no price

Rows with no price show `no price` and sort to the **bottom** — deliberately,
so they are not mistaken for free flights.

### The page will not load at all

The service is probably not running. Contact your administrator — this is not
something you can fix from the browser.

---

## 8. Important things to know before you rely on this

1. **Prices are point-in-time snapshots.** They were true when the search ran.
   Fares move constantly.

2. **Currency is not converted.** If a report mixes currencies, compare within
   a currency only.

3. **Flight numbers are not available.** Kayak's result rows do not expose
   them. This is a data-source limitation, not a bug.

4. **One search = one cabin.** To compare cabins, run separate searches.

5. **Baggage is often "unknown."** The source does not publish it for many
   fares. The system will not guess.

6. **It reads a public website.** If Kayak changes its layout, results can
   break until someone updates the configuration. If numbers suddenly look
   implausible across the board, that is the likely cause — report it.

7. **RAM's own flights are excluded from competitor counts** by design. They
   appear separately as your baseline.

---

## 9. Getting help

| Problem | Who to contact |
| ------- | -------------- |
| Page won't load, service appears down | System administrator |
| A specific price or airline looks wrong | Administrator, with the route/date and a screenshot of kayak.com for comparison |
| You need a new route added to the daily batch | Whoever maintains the RAM flight list feeding the n8n workflow |
| You want a feature changed | Project owner |

When reporting a data problem, always include:

- Route (origin–destination)
- Date
- Cabin
- What you saw vs. what you expected
- A screenshot of the same search on kayak.com, if you can

That is enough to diagnose almost everything.
