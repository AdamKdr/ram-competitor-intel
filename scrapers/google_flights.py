"""
Real Google Flights adapter, built on the third-party `fast-flights`
library (https://github.com/AWeirdDev/flights), which reverse-engineers
Google Flights' internal Base64-encoded Protobuf search endpoint rather
than scraping rendered HTML with CSS selectors. Unlike scrapers/kayak.py,
this doesn't depend on guessable class names, and returns properly typed
numeric fields (price as int, duration as int minutes, structured
date/time) instead of strings that need regex parsing.

IMPORTANT — verify before trusting this blindly:
  - Built and verified 2026-07 against fast-flights v3.0.2 by inspecting
    the INSTALLED package directly (`python -c "import fast_flights;
    help(fast_flights)"` and dataclasses.fields() on its models) — the
    project's own README/PyPI page describe an OLDER API
    (`FlightData`/`Result`/`get_flights(flight_data=...)`) that no longer
    matches what's actually shipped in 3.0.2. If this breaks after a
    library upgrade, re-verify the real API the same way rather than
    trusting cached documentation, including the usage example below.
  - Depends on an unofficial, community reverse-engineering of a private
    Google endpoint. Google can change the underlying protobuf schema at
    any time without notice, breaking this until the library (or we)
    catch up — same class of risk as Kayak's selectors breaking, just a
    binary schema instead of CSS classes.
  - Same ToS gray area as any other unofficial scraper.
  - Returns itinerary GROUPS (Google's own "best"/"other" groupings), not
    individual flight numbers. A group with multiple `airlines` is a
    codeshare/connection — there's no single marketing flight number
    exposed, same limitation as the Kayak adapter.
"""
from __future__ import annotations

import json
import time as _time
from datetime import datetime

from models.flight import RawResponse, ScrapingJob
from scrapers.base import BaseScraper
from utils.errors import FatalError, RetryableError

DEFAULT_CURRENCY = "MAD"


class GoogleFlightsScraper(BaseScraper):
    source_name = "google_flights"

    def __init__(self, currency: str = DEFAULT_CURRENCY, seat: str = "economy"):
        self.currency = currency
        self.seat = seat

    def execute(self, job: ScrapingJob) -> RawResponse:
        try:
            from fast_flights import create_query, get_flights
            from fast_flights.querying import FlightQuery, Passengers
        except ImportError as exc:
            raise FatalError(
                "fast-flights is not installed. Run `pip install fast-flights` "
                "to use the Google Flights adapter.",
                source=self.source_name,
                job_id=job.job_id,
            ) from exc

        flight = job.ram_flight
        start = _time.monotonic()

        try:
            query = create_query(
                flights=[
                    FlightQuery(
                        date=flight.flight_date.isoformat(),
                        from_airport=flight.origin,
                        to_airport=flight.destination,
                    )
                ],
                seat=self.seat,
                trip="one-way",
                passengers=Passengers(adults=1),
                currency=self.currency,
            )
            result = get_flights(query)
        except Exception as exc:  # noqa: BLE001 — library raises plain exceptions on no-results/blocked/schema-drift
            raise RetryableError(
                f"fast-flights request failed: {exc}", source=self.source_name, job_id=job.job_id
            ) from exc

        duration_ms = int((_time.monotonic() - start) * 1000)
        rows = [self._itinerary_to_row(itinerary) for itinerary in result]

        return RawResponse(
            source=self.source_name,
            content=json.dumps(rows, default=str),
            content_type="json",
            url=f"fast-flights://{flight.origin}-{flight.destination}/{flight.flight_date}",
            duration_ms=duration_ms,
        )

    def _itinerary_to_row(self, itinerary) -> dict:
        """Maps one `Flights` grouping (itinerary) to our common raw-row
        shape. Uses the *_datetime / *_minutes / stop_count keys that
        services/normalization_service.py consumes directly, since this
        data is already structured — no string parsing needed."""
        legs = itinerary.flights
        first_leg = legs[0]
        last_leg = legs[-1]

        departure_dt = self._to_datetime(first_leg.departure)
        arrival_dt = self._to_datetime(last_leg.arrival)
        total_duration_minutes = int((arrival_dt - departure_dt).total_seconds() // 60)

        return {
            "airline_name": itinerary.airlines[0] if itinerary.airlines else "Unknown",
            "flight_number": None,  # not exposed by this endpoint for collapsed itineraries
            "departure_datetime": departure_dt.isoformat(),
            "arrival_datetime": arrival_dt.isoformat(),
            "duration_minutes": total_duration_minutes,
            "stop_count": len(legs) - 1,
            "aircraft": first_leg.plane_type,
            "cabin": self.seat.replace("-", "_"),  # "premium-economy" -> "premium_economy" to match CabinClass
            "price": itinerary.price,
            "currency": self.currency,
            "booking_url": None,
        }

    @staticmethod
    def _to_datetime(simple_datetime) -> datetime:
        year, month, day = simple_datetime.date
        hour, minute = simple_datetime.time
        return datetime(year, month, day, hour, minute)
