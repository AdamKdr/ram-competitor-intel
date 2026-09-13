"""
Deterministic mock scraper.

Returns realistic, hand-crafted "search results" as JSON, keyed by route,
without any network access. This exists so the full pipeline (search ->
scrape -> parse -> normalize -> match -> store -> report) can be proven
end-to-end in any environment — including ones like a locked-down sandbox
or CI — before ever pointing a real Playwright adapter at a live site.

Swap `active_sources: ["mock"]` for `["kayak"]` (or add both) in
config/settings.py once you're running somewhere with real network/browser
access, without changing anything else in the pipeline.
"""
from __future__ import annotations

import json
import random
import time as _time

from models.flight import RawResponse, ScrapingJob
from scrapers.base import BaseScraper

# Fixture "search index": route -> list of competitor result rows.
# In a real adapter this data would come from the live site; here it's
# static so the demo is reproducible.
_FIXTURE_INDEX: dict[tuple[str, str], list[dict]] = {
    ("CMN", "CDG"): [
        {
            "airline_name": "Air France",
            "flight_number": "AF1234",
            "departure_time": "09:15",
            "arrival_time": "13:05",
            "duration": "3h 50m",
            "stops": "Direct",
            "aircraft": "A320",
            "cabin": "economy",
            "price": 312.50,
            "currency": "EUR",
            "booking_url": "https://example.com/af1234",
        },
        {
            "airline_name": "Air Arabia Maroc",
            "flight_number": "3O123",
            "departure_time": "07:40",
            "arrival_time": "12:10",
            "duration": "4h 30m",
            "stops": "1 stop",
            "aircraft": "A321",
            "cabin": "economy",
            "price": 189.00,
            "currency": "EUR",
            "booking_url": "https://example.com/3o123",
        },
        {
            "airline_name": "Royal Air Maroc",  # should be excluded by matcher (it's RAM itself)
            "flight_number": "AT200",
            "departure_time": "08:30",
            "arrival_time": "12:15",
            "duration": "3h 45m",
            "stops": "Direct",
            "aircraft": "B737-800",
            "cabin": "economy",
            "price": 275.00,
            "currency": "EUR",
            "booking_url": "https://example.com/at200",
        },
        {
            "airline_name": "Air France (operated by KLM)",  # codeshare case
            "flight_number": "AF9988",
            "departure_time": "18:20",
            "arrival_time": "22:05",
            "duration": "3h 45m",
            "stops": "Direct",
            "aircraft": "A319",
            "cabin": "economy",
            "price": 298.00,
            "currency": "EUR",
            "booking_url": "https://example.com/af9988",
        },
    ],
    ("CMN", "MAD"): [
        {
            "airline_name": "Iberia",
            "flight_number": "IB3456",
            "departure_time": "10:05",
            "arrival_time": "12:00",
            "duration": "1h 55m",
            "stops": "Direct",
            "aircraft": "A320",
            "cabin": "economy",
            "price": 145.00,
            "currency": "EUR",
            "booking_url": "https://example.com/ib3456",
        },
        {
            "airline_name": "Vueling",
            "flight_number": "VY8821",
            "departure_time": "15:30",
            # no arrival_time -> tests missing-field / confidence scoring
            "duration": "1h 50m",
            "stops": "Direct",
            "aircraft": None,
            "cabin": "economy",
            "price": None,  # missing price -> tests confidence scoring
            "currency": None,
            "booking_url": "https://example.com/vy8821",
        },
    ],
}


class MockScraper(BaseScraper):
    source_name = "mock"

    def execute(self, job: ScrapingJob) -> RawResponse:
        start = _time.monotonic()
        key = (job.ram_flight.origin, job.ram_flight.destination)
        rows = _FIXTURE_INDEX.get(key, [])

        # Small artificial jitter so scraping_duration_ms isn't always 0 —
        # keeps the reporting output realistic.
        _time.sleep(random.uniform(0.02, 0.08))
        duration_ms = int((_time.monotonic() - start) * 1000)

        return RawResponse(
            source=self.source_name,
            content=json.dumps(rows),
            content_type="json",
            url=f"mock://search/{key[0]}-{key[1]}/{job.ram_flight.flight_date}",
            duration_ms=duration_ms,
        )
