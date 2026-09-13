"""
Airline name <-> IATA code mapping.

Search sites render airline *names* inconsistently ("Air France",
"AIR FRANCE", "Air France KLM", "Air France (operated by ...)").
This module centralizes the messy string-to-code mapping so normalizers
across every source share one source of truth.

For a real deployment, replace/extend this with the full IATA airline
code list (e.g. via the OpenFlights airlines.dat dataset) — this is a
deliberately small PoC-scoped table covering RAM's main route competitors.
"""
from __future__ import annotations

import re

_AIRLINE_TABLE: dict[str, str] = {
    "ROYAL AIR MAROC": "AT",
    "AIR FRANCE": "AF",
    "AIR FRANCE KLM": "AF",
    "IBERIA": "IB",
    "AIR ARABIA MAROC": "3O",
    "AIR ARABIA": "G9",
    "RYANAIR": "FR",
    "VUELING": "VY",
    "TAP AIR PORTUGAL": "TP",
    "TAP PORTUGAL": "TP",
    "LUFTHANSA": "LH",
    "TURKISH AIRLINES": "TK",
    "EGYPTAIR": "MS",
    "TUNISAIR": "TU",
    "EMIRATES": "EK",
    "QATAR AIRWAYS": "QR",
    "BRITISH AIRWAYS": "BA",
    "EASYJET": "U2",
    "TRANSAVIA": "HV",
    "ROYAL JORDANIAN": "RJ",
    "KLM": "KL",
    "KLM ROYAL DUTCH AIRLINES": "KL",
}

_NOISE_PATTERN = re.compile(r"\s*\(operated by.*?\)\s*", flags=re.IGNORECASE)


def normalize_airline_name(raw_name: str) -> str:
    """Strips noise like '(operated by X)' and standardizes whitespace/case."""
    cleaned = _NOISE_PATTERN.sub("", raw_name or "").strip()
    return " ".join(cleaned.split())


def lookup_iata(raw_name: str) -> str | None:
    """Best-effort airline name -> IATA code lookup."""
    key = normalize_airline_name(raw_name).upper()
    if key in _AIRLINE_TABLE:
        return _AIRLINE_TABLE[key]
    # loose partial match as a fallback (e.g. "Air France 1234" style noise)
    for name, code in _AIRLINE_TABLE.items():
        if name in key or key in name:
            return code
    return None


RAM_IATA_CODE = "AT"
