from datetime import date, datetime

import pytest

from models.flight import CompetitorFlight, RAMFlight
from services import matching_service


def _ram_flight() -> RAMFlight:
    return RAMFlight(flight_number="AT200", origin="CMN", destination="CDG", flight_date=date(2026, 7, 15))


def _competitor(**overrides) -> CompetitorFlight:
    defaults = dict(
        airline_name="Air France",
        airline_iata="AF",
        flight_number="AF1234",
        origin="CMN",
        destination="CDG",
        flight_date=date(2026, 7, 15),
        source_website="mock",
        search_timestamp=datetime.utcnow(),
    )
    defaults.update(overrides)
    return CompetitorFlight(**defaults)


def test_excludes_rams_own_flight():
    ram = _ram_flight()
    candidates = [_competitor(airline_name="Royal Air Maroc", airline_iata="AT", flight_number="AT200")]
    assert matching_service.find_competitors(ram, candidates) == []


def test_excludes_ram_operated_codeshare():
    ram = _ram_flight()
    candidates = [
        _competitor(
            airline_name="Air France (operated by Royal Air Maroc)",
            is_codeshare=True,
            operating_airline="royal air maroc",
        )
    ]
    assert matching_service.find_competitors(ram, candidates) == []


def test_keeps_third_party_codeshare():
    ram = _ram_flight()
    candidates = [
        _competitor(
            airline_name="Air France (operated by KLM)",
            is_codeshare=True,
            operating_airline="klm",
        )
    ]
    result = matching_service.find_competitors(ram, candidates)
    assert len(result) == 1
    assert result[0].is_codeshare is True


def test_excludes_wrong_route_and_date():
    ram = _ram_flight()
    wrong_route = _competitor(destination="MAD")
    wrong_date = _competitor(flight_date=date(2026, 7, 16))
    assert matching_service.find_competitors(ram, [wrong_route, wrong_date]) == []


def test_deduplicate_keeps_highest_confidence():
    low = _competitor(confidence_score=0.6, source_website="kayak")
    high = _competitor(confidence_score=1.0, source_website="google_flights")
    result = matching_service.deduplicate_across_sources([low, high])
    assert len(result) == 1
    assert result[0].confidence_score == 1.0
