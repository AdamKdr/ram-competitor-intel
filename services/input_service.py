"""Loads and validates the daily RAM flight list from Excel or CSV."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from models.flight import RAMFlight

REQUIRED_COLUMNS = {"flight", "origin", "destination", "date"}


class InputValidationError(Exception):
    pass


def load_ram_flights(file_path: str | Path) -> list[RAMFlight]:
    """Reads a .xlsx or .csv file with columns:
    Flight, Origin, Destination, Date [, Scheduled Departure, Scheduled Arrival]
    (case-insensitive), validates them, and returns typed RAMFlight objects,
    deduplicated by (flight_number, flight_date).
    """
    path = Path(file_path)
    if not path.exists():
        raise InputValidationError(f"Input file not found: {path}")

    if path.suffix.lower() in (".xlsx", ".xls"):
        df = pd.read_excel(path)
    elif path.suffix.lower() == ".csv":
        df = pd.read_csv(path)
    else:
        raise InputValidationError(f"Unsupported input file type: {path.suffix}")

    df.columns = [str(c).strip().lower() for c in df.columns]
    missing = REQUIRED_COLUMNS - set(df.columns)
    if missing:
        raise InputValidationError(f"Input file is missing required columns: {sorted(missing)}")

    flights: list[RAMFlight] = []
    seen: set[tuple[str, str]] = set()
    errors: list[str] = []

    for idx, row in df.iterrows():
        try:
            flight_date = pd.to_datetime(row["date"]).date()
            flight = RAMFlight(
                flight_number=str(row["flight"]),
                origin=str(row["origin"]),
                destination=str(row["destination"]),
                flight_date=flight_date,
                scheduled_departure=_parse_optional_time(row.get("scheduled departure")),
                scheduled_arrival=_parse_optional_time(row.get("scheduled arrival")),
            )
        except Exception as exc:  # noqa: BLE001
            errors.append(f"Row {idx + 2}: {exc}")
            continue

        key = (flight.flight_number, flight.flight_date.isoformat())
        if key in seen:
            continue  # silent dedup — duplicate rows in the source file are expected/benign
        seen.add(key)
        flights.append(flight)

    if errors:
        raise InputValidationError(
            f"{len(errors)} row(s) failed validation in {path.name}:\n" + "\n".join(errors)
        )

    if not flights:
        raise InputValidationError(f"No valid flight rows found in {path.name}")

    return flights


def _parse_optional_time(value) -> None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if hasattr(value, "time"):
        return value.time()
    return None
