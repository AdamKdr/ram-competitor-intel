"""
Decides whether a normalized CompetitorFlight candidate is actually a
competitor to a given RAMFlight, and deduplicates candidates that the
same physical flight produced across multiple sources.

Matching rules (see blueprint Section 10):
  1. Same origin + destination (exact IATA match)
  2. Same travel date
  3. Marketing airline != Royal Air Maroc (AT), and not a codeshare of AT
  4. Cross-source duplicates are merged, keeping the highest-confidence row
"""
from __future__ import annotations

from models.flight import CompetitorFlight, RAMFlight
from utils.airline_codes import RAM_IATA_CODE

_RAM_NAME_MARKERS = ("ROYAL AIR MAROC", "ROYAL-AIR-MAROC", "RAM EXPRESS")


def is_ram_offer(flight: CompetitorFlight) -> bool:
    """True when a scraped row is RAM capacity rather than a competitor.

    Covers both the direct case (RAM is the marketing airline) and
    codeshares operated by RAM — those are still RAM metal, so they are not
    competitors either.
    """
    if flight.airline_iata == RAM_IATA_CODE:
        return True
    name = (flight.airline_name or "").upper()
    if any(marker in name for marker in _RAM_NAME_MARKERS):
        return True
    return (flight.operating_airline or "").upper().find("ROYAL AIR MAROC") != -1


def find_competitors(
    ram_flight: RAMFlight, candidates: list[CompetitorFlight]
) -> list[CompetitorFlight]:
    matched = []
    for candidate in candidates:
        if candidate.origin != ram_flight.origin:
            continue
        if candidate.destination != ram_flight.destination:
            continue
        if candidate.flight_date != ram_flight.flight_date:
            continue
        if is_ram_offer(candidate):
            continue  # RAM's own flight, or a codeshare on RAM metal — not a competitor
        matched.append(candidate)
    return matched


def deduplicate_across_sources(flights: list[CompetitorFlight]) -> list[CompetitorFlight]:
    """Keeps the best record per (airline, identity, route, date) signature."""
    best_by_signature: dict[str, CompetitorFlight] = {}
    for flight in flights:
        sig = flight.signature()
        existing = best_by_signature.get(sig)
        if existing is None or _is_better(flight, existing):
            best_by_signature[sig] = flight
    return list(best_by_signature.values())


def _is_better(candidate: CompetitorFlight, incumbent: CompetitorFlight) -> bool:
    """Highest confidence wins. On a tie we prefer the cheaper fare, so the
    surviving row is the most decision-useful one instead of whichever the
    source happened to list first (which made output order-dependent)."""
    if candidate.confidence_score != incumbent.confidence_score:
        return candidate.confidence_score > incumbent.confidence_score

    if candidate.price_amount is None:
        return False
    if incumbent.price_amount is None:
        return True
    return candidate.price_amount < incumbent.price_amount
