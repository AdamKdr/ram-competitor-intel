"""
Turns a source-specific raw dict (from any parser) into a typed
CompetitorFlight — the one schema every downstream layer works with,
regardless of which site the row came from.

Two input shapes are supported per field, since sources vary in how
"raw" their data really is:
  - String-based (HTML-scraped sources like Kayak): "departure_time" as
    a clock string ("14:30"), "duration" as "2h 35m", "stops" as "1 stop".
    Parsed here using utils/time_utils.py.
  - Pre-parsed (structured sources like the Google Flights adapter,
    which returns real datetimes/ints from a typed API): "departure_datetime"
    as an ISO string, "duration_minutes" as an int, "stop_count" as an int.
    Used as-is, no regex parsing needed.
If both are present, the pre-parsed value wins.
"""
from __future__ import annotations

from datetime import date, datetime

from models.flight import BagAllowance, CabinClass, CompetitorFlight, StopType
from utils.airline_codes import lookup_iata, normalize_airline_name
from utils.time_utils import combine_date_and_clock_time, parse_duration_to_minutes, parse_stop_count


def normalize(raw_row: dict, source: str, flight_date: date, origin: str, destination: str) -> CompetitorFlight:
    airline_name = normalize_airline_name(raw_row.get("airline_name") or "Unknown")
    airline_iata = lookup_iata(airline_name)

    if raw_row.get("stop_count") is not None:
        stop_count = int(raw_row["stop_count"])
    else:
        stop_count = parse_stop_count(raw_row.get("stops"))
    stop_type = (
        StopType.DIRECT
        if stop_count == 0
        else StopType.ONE_STOP
        if stop_count == 1
        else StopType.MULTI_STOP
    )

    is_codeshare = "operated by" in (raw_row.get("airline_name") or "").lower()
    operating_airline = None
    if is_codeshare:
        raw_name = raw_row.get("airline_name") or ""
        if "operated by" in raw_name.lower():
            operating_airline = raw_name.lower().split("operated by", 1)[1].strip(" )")

    cabin_raw = (raw_row.get("cabin") or "").lower()
    cabin = CabinClass(cabin_raw) if cabin_raw in {c.value for c in CabinClass} else None

    cabin_bag_state = _bag_state(raw_row.get("cabin_bag_state"))
    checked_bag_state = _bag_state(raw_row.get("checked_bag_state"))

    if raw_row.get("departure_datetime"):
        departure_time = datetime.fromisoformat(raw_row["departure_datetime"])
    else:
        departure_time = combine_date_and_clock_time(flight_date, raw_row.get("departure_time"))

    if raw_row.get("arrival_datetime"):
        arrival_time = datetime.fromisoformat(raw_row["arrival_datetime"])
    else:
        arrival_time = combine_date_and_clock_time(flight_date, raw_row.get("arrival_time"))

    if raw_row.get("duration_minutes") is not None:
        duration_minutes = int(raw_row["duration_minutes"])
    else:
        duration_minutes = parse_duration_to_minutes(raw_row.get("duration"))

    return CompetitorFlight(
        airline_name=airline_name,
        airline_iata=airline_iata,
        flight_number=raw_row.get("flight_number"),
        origin=origin,
        destination=destination,
        flight_date=flight_date,
        departure_time=departure_time,
        arrival_time=arrival_time,
        duration_minutes=duration_minutes,
        stop_type=stop_type,
        stop_count=stop_count,
        aircraft_type=raw_row.get("aircraft"),
        cabin=cabin,
        fare_class=raw_row.get("fare_class"),
        cabin_bag_count=raw_row.get("cabin_bag_count"),
        cabin_bag_state=cabin_bag_state,
        checked_bag_count=raw_row.get("checked_bag_count"),
        checked_bag_state=checked_bag_state,
        price_amount=raw_row.get("price"),
        price_currency=raw_row.get("currency"),
        booking_url=raw_row.get("booking_url"),
        is_codeshare=is_codeshare,
        operating_airline=operating_airline,
        source_website=source,
        search_timestamp=datetime.utcnow(),
        confidence_score=_confidence_score(raw_row),
    )


def _bag_state(value) -> BagAllowance | None:
    """Baggage state arrives as a plain string from the parsers; only the
    four known states are meaningful, anything else is treated as absent
    rather than coerced into a guess."""
    if not value:
        return None
    try:
        return BagAllowance(value)
    except ValueError:
        return None


def _confidence_score(raw_row: dict) -> float:
    score = 1.0
    has_departure = raw_row.get("departure_time") or raw_row.get("departure_datetime")
    for present in (raw_row.get("flight_number"), has_departure, raw_row.get("price")):
        if not present:
            score -= 0.2
    return max(round(score, 2), 0.0)
