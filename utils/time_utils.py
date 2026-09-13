"""
Time/duration parsing helpers shared by all normalizers.

Search sites express duration and times in wildly inconsistent formats
("2h 35m", "2 hr 35 min", ISO datetimes, bare "14:30" strings). Centralizing
this parsing means a new source adapter reuses it instead of reinventing
regexes.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta

_DURATION_PATTERN = re.compile(
    r"(?:(?P<hours>\d+)\s*h)?\s*(?:(?P<minutes>\d+)\s*m)?", flags=re.IGNORECASE
)

# Search sites flag an arrival that lands on a different day with a
# trailing day offset — Kayak renders it as "8:30 am+1". Left in place it
# matches none of the clock formats below, so every overnight itinerary
# silently lost its arrival time.
_DAY_OFFSET_PATTERN = re.compile(r"(?P<sign>[+-])\s*(?P<days>\d+)\s*$")


def parse_duration_to_minutes(raw: str | None) -> int | None:
    """Parses '2h 35m', '2hr35min', '2 h', '35m' etc. into total minutes."""
    if not raw:
        return None
    match = _DURATION_PATTERN.search(raw)
    if not match:
        return None
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    if hours == 0 and minutes == 0:
        return None
    return hours * 60 + minutes


def combine_date_and_clock_time(flight_date: date, clock_str: str | None) -> datetime | None:
    """Combines a known flight_date with a bare 'HH:MM' string into a naive
    datetime. Real adapters should attach the source site's stated timezone
    once available — kept naive here to keep the PoC parsing dependency-free."""
    if not clock_str:
        return None
    clock_str = clock_str.strip().upper().replace(".", "")

    day_offset = 0
    offset_match = _DAY_OFFSET_PATTERN.search(clock_str)
    if offset_match:
        day_offset = int(offset_match.group("days"))
        if offset_match.group("sign") == "-":
            day_offset = -day_offset
        clock_str = clock_str[: offset_match.start()].strip()

    for fmt in ("%H:%M", "%I:%M%p", "%I:%M %p"):
        try:
            parsed_time = datetime.strptime(clock_str, fmt).time()
            return datetime.combine(flight_date, parsed_time) + timedelta(days=day_offset)
        except ValueError:
            continue
    return None


def parse_stop_count(raw: str | None) -> int:
    """Parses 'Direct', 'Nonstop', '1 stop', '2 stops' into an integer count."""
    if not raw:
        return 0
    raw_lower = raw.lower()
    if "direct" in raw_lower or "nonstop" in raw_lower or "non-stop" in raw_lower:
        return 0
    match = re.search(r"(\d+)\s*stop", raw_lower)
    return int(match.group(1)) if match else 0
