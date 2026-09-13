from fast_flights.model import Airport, CarbonEmission, Flights, SimpleDatetime, SingleFlight

from scrapers.google_flights import GoogleFlightsScraper


def _leg(from_code, to_code, dep_time, arr_time, duration, plane="A320"):
    return SingleFlight(
        from_airport=Airport(name=from_code, code=from_code),
        to_airport=Airport(name=to_code, code=to_code),
        departure=SimpleDatetime(date=(2026, 7, 15), time=dep_time),
        arrival=SimpleDatetime(date=(2026, 7, 15), time=arr_time),
        duration=duration,
        plane_type=plane,
    )


def test_direct_flight_maps_correctly():
    itinerary = Flights(
        type="best",
        price=5800,
        airlines=["KLM"],
        flights=[_leg("CMN", "CDG", (10, 25), (14, 30), 185)],
        carbon=CarbonEmission(typical_on_route=200, emission=210),
    )
    row = GoogleFlightsScraper(currency="MAD")._itinerary_to_row(itinerary)

    assert row["airline_name"] == "KLM"
    assert row["stop_count"] == 0
    assert row["price"] == 5800
    assert row["currency"] == "MAD"
    assert row["departure_datetime"] == "2026-07-15T10:25:00"
    assert row["arrival_datetime"] == "2026-07-15T14:30:00"
    # 10:25 -> 14:30 = 4h05m = 245 minutes (computed from wall-clock times,
    # not summed leg durations, so it reflects the real door-to-door time)
    assert row["duration_minutes"] == 245


def test_connecting_flight_counts_stops_and_full_duration():
    itinerary = Flights(
        type="other",
        price=4200,
        airlines=["Air France", "KLM"],
        flights=[
            _leg("CMN", "AMS", (6, 0), (10, 30), 210),
            _leg("AMS", "CDG", (12, 0), (13, 20), 80),
        ],
        carbon=CarbonEmission(typical_on_route=200, emission=250),
    )
    row = GoogleFlightsScraper()._itinerary_to_row(itinerary)

    assert row["stop_count"] == 1
    # Primary/marketing airline is the first in the list
    assert row["airline_name"] == "Air France"
    # Full door-to-door duration (06:00 -> 13:20 = 440 min), which is MORE
    # than the sum of leg durations (210+80=290) because it correctly
    # includes the layover at AMS rather than silently dropping it.
    assert row["duration_minutes"] == 440


def test_missing_airlines_list_falls_back_to_unknown():
    itinerary = Flights(
        type="best",
        price=1000,
        airlines=[],
        flights=[_leg("CMN", "MAD", (9, 0), (11, 0), 120)],
        carbon=CarbonEmission(typical_on_route=100, emission=100),
    )
    row = GoogleFlightsScraper()._itinerary_to_row(itinerary)
    assert row["airline_name"] == "Unknown"
