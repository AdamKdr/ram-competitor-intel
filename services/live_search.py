"""
Single-route live search used by the web dashboard.

The batch pipeline (services/search_orchestrator.py) is built around an input
file of known RAM flights: it scrapes once per flight, persists everything,
and only produces a report at the end. The dashboard works the other way
round — a user types an origin, a destination and a date and wants to see
competitors now. There is no input file and no stored session to report on.

So this module runs the same scrape -> parse -> normalize -> match -> dedup
chain as the batch pipeline, but returns plain dicts for the API layer to
render and persists nothing. The dashboard is a live view, not a record of
runs — historical tracking is the batch pipeline's job.

WHAT "YOUR FLIGHT" MEANS HERE:
The dashboard deliberately does not ask the user for a RAM flight number.
A Kayak route search returns every airline on that route including RAM, so
RAM's own fares are taken from the same result set and reported separately
as the baseline. That removes an input field and guarantees the baseline is
from the same page, at the same moment, in the same currency as the
competitors it is being compared against.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from main import build_adapters
from models.flight import CompetitorFlight, RAMFlight, ScrapingJob
from services import matching_service, normalization_service
from utils.errors import FatalError

logger = logging.getLogger("ram_intel.live_search")

# RAMFlight.flight_number is required, but a dashboard search is by route,
# not by a specific service — the concrete RAM flights are discovered from
# the results (see `_split_offers`). This label exists only so the domain
# model validates; it never reaches the search URL.
_ROUTE_QUERY_LABEL = "ROUTE-QUERY"


class LiveSearchError(Exception):
    """Raised when the live search cannot produce any results at all."""


def run_live_search(origin: str, destination: str, flight_date: date, cabin: str = "economy") -> dict:
    """Searches every configured source for one route/date and returns
    competitors plus RAM's own fares on the same route, as plain dicts.

    `cabin` is the cabin to search. It is a property of the search rather
    than of any individual fare — Kayak returns one cabin at a time — so
    it is requested once here and reported identically on every row.
    """
    query_flight = RAMFlight(
        flight_number=_ROUTE_QUERY_LABEL,
        origin=origin,
        destination=destination,
        flight_date=flight_date,
    )

    competitors: list[CompetitorFlight] = []
    ram_offers: list[CompetitorFlight] = []
    sources_run: list[str] = []
    raw_row_count = 0
    failures: list[str] = []

    for adapter in build_adapters(_active_sources(), cabin=cabin):
        sources_run.append(adapter.name)
        job = ScrapingJob(session_id="live", ram_flight=query_flight, source=adapter.name)

        try:
            raw = adapter.scraper.execute(job)
            raw_rows = adapter.parser.parse(raw)
        except FatalError as exc:
            # A hard block (no browser, captcha, site layout changed) is
            # worth surfacing to the user rather than silently returning an
            # empty table for one source while others may still succeed.
            logger.error("live_search_source_failed", extra={"source": adapter.name, "error": str(exc)})
            failures.append(f"{adapter.name}: {exc}")
            continue

        raw_row_count += len(raw_rows)
        candidates = [
            normalization_service.normalize(
                row, adapter.name, flight_date, origin=origin, destination=destination
            )
            for row in raw_rows
        ]

        source_ram, source_competitors = _split_offers(candidates)
        ram_offers.extend(matching_service.deduplicate_across_sources(source_ram))
        competitors.extend(
            matching_service.deduplicate_across_sources(
                matching_service.find_competitors(query_flight, source_competitors)
            )
        )

    if not competitors and not ram_offers and failures:
        raise LiveSearchError("; ".join(failures))

    competitors.sort(key=_price_sort_key)
    ram_offers.sort(key=_price_sort_key)

    currencies = sorted({c.price_currency for c in competitors + ram_offers if c.price_currency})

    return {
        "query": {
            "origin": origin,
            "destination": destination,
            "flight_date": flight_date.isoformat(),
            "cabin": cabin,
            "cabin_label": _cabin_label(cabin),
        },
        "sources": sources_run,
        "competitors": [_to_row(c, flight_date) for c in competitors],
        "ram_offers": [_to_row(c, flight_date) for c in ram_offers],
        "stats": {
            "raw_rows_scraped": raw_row_count,
            "competitors_found": len(competitors),
            "ram_offers_found": len(ram_offers),
        },
        "currencies": currencies,
        # Prices are only ever compared within one currency. Flagging a mix
        # stops the UI from presenting an apples-to-oranges "cheapest".
        "mixed_currency": len(currencies) > 1,
        "failures": failures,
    }


def _active_sources() -> list[str]:
    from config.settings import settings

    return settings.active_sources


def _split_offers(
    candidates: list[CompetitorFlight],
) -> tuple[list[CompetitorFlight], list[CompetitorFlight]]:
    """Separates RAM's own fares from genuine competitors.

    The batch pipeline throws RAM rows away as soon as matching is done —
    correct for a competitor report, but it also discards the only baseline
    the dashboard can show. Nothing is lost here: both sides come from the
    same scrape, so the comparison is same-page and same-moment.
    """
    ram_offers = [c for c in candidates if matching_service.is_ram_offer(c)]
    competitors = [c for c in candidates if not matching_service.is_ram_offer(c)]
    return ram_offers, competitors


def _price_sort_key(flight: CompetitorFlight) -> tuple[int, float]:
    """Cheapest first; rows with no price sink to the bottom rather than
    being treated as free."""
    if flight.price_amount is None:
        return (1, 0.0)
    return (0, flight.price_amount)


def _to_row(flight: CompetitorFlight, flight_date: date) -> dict:
    """Flattens a CompetitorFlight into the shape the dashboard renders.

    Note there is deliberately no flight number here: Kayak's collapsed
    result rows never expose one, and the earlier "not shown" placeholder
    column was just noise.
    """
    return {
        "airline": flight.airline_name,
        "airline_iata": flight.airline_iata,
        "departure": _iso(flight.departure_time),
        "arrival": _iso(flight.arrival_time),
        # Kayak collapses overnight arrivals onto a "+1" marker; the
        # normalizer rolls the date forward, so anything past the search
        # date genuinely lands the next day.
        "arrival_next_day": bool(
            flight.arrival_time and flight.arrival_time.date() > flight_date
        ),
        "duration_minutes": flight.duration_minutes,
        "stop_count": flight.stop_count,
        "stop_label": _stop_label(flight.stop_count),
        "cabin": flight.cabin.value if flight.cabin else None,
        "cabin_label": _cabin_label(flight.cabin.value if flight.cabin else None),
        "cabin_bag_count": flight.cabin_bag_count,
        "cabin_bag_state": flight.cabin_bag_state.value if flight.cabin_bag_state else None,
        "checked_bag_count": flight.checked_bag_count,
        "checked_bag_state": flight.checked_bag_state.value if flight.checked_bag_state else None,
        "price": flight.price_amount,
        "currency": flight.price_currency,
        "source": flight.source_website,
        "confidence": flight.confidence_score,
        "operating_airline": flight.operating_airline,
    }


def _iso(value) -> str | None:
    return value.isoformat(timespec="minutes") if value else None


def _stop_label(stop_count: int) -> str:
    if stop_count == 0:
        return "Direct"
    return "1 stop" if stop_count == 1 else f"{stop_count} stops"


def _cabin_label(cabin: str | None) -> str | None:
    """Display wording for a cabin value. Kept here so the API and the
    render layer can never drift apart on how a cabin is named.

    Wording matches Kayak ("Economy Cabin", "Business Cabin", ...), which
    is the source of truth for our results and the comparison the
    dashboard is judged against.
    """
    if not cabin:
        return None
    return {
        "economy": "Economy Cabin",
        "premium_economy": "Premium economy Cabin",
        "business": "Business Cabin",
        "first": "First Cabin",
    }.get(cabin, f"{cabin.replace('_', ' ').title()} Cabin")
