from datetime import date

from services import normalization_service
from utils.time_utils import combine_date_and_clock_time, parse_duration_to_minutes, parse_stop_count


def test_parse_duration_to_minutes():
    assert parse_duration_to_minutes("2h 35m") == 155
    assert parse_duration_to_minutes("45m") == 45
    assert parse_duration_to_minutes("3h") == 180
    assert parse_duration_to_minutes(None) is None
    assert parse_duration_to_minutes("") is None


def test_parse_stop_count():
    assert parse_stop_count("Direct") == 0
    assert parse_stop_count("Nonstop") == 0
    assert parse_stop_count("1 stop") == 1
    assert parse_stop_count("2 stops") == 2
    assert parse_stop_count(None) == 0


def test_combine_date_and_clock_time():
    d = date(2026, 7, 15)
    result = combine_date_and_clock_time(d, "14:30")
    assert result.hour == 14 and result.minute == 30 and result.date() == d
    assert combine_date_and_clock_time(d, None) is None


def test_normalize_produces_expected_confidence_and_codeshare_flag():
    raw_row = {
        "airline_name": "Air France (operated by KLM)",
        "flight_number": "AF9988",
        "departure_time": "18:20",
        "arrival_time": "22:05",
        "duration": "3h 45m",
        "stops": "Direct",
        "aircraft": "A319",
        "cabin": "economy",
        "price": 298.0,
        "currency": "EUR",
    }
    flight = normalization_service.normalize(
        raw_row, source="mock", flight_date=date(2026, 7, 15), origin="CMN", destination="CDG"
    )
    assert flight.airline_name == "Air France"
    assert flight.is_codeshare is True
    assert flight.operating_airline == "klm"
    assert flight.confidence_score == 1.0
    assert flight.stop_count == 0


def test_normalize_lowers_confidence_for_missing_fields():
    raw_row = {"airline_name": "Vueling", "duration": "1h 50m", "stops": "Direct"}
    flight = normalization_service.normalize(
        raw_row, source="mock", flight_date=date(2026, 7, 15), origin="CMN", destination="MAD"
    )
    # missing flight_number, departure_time, price -> -0.2 each
    assert flight.confidence_score == 0.4
