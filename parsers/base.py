"""
Abstract parser interface. Turns a RawResponse into loosely-typed dicts —
one per candidate flight row. Normalization into CompetitorFlight happens
one layer up (services/normalization_service.py), so a parser never needs
to know about IATA codes, timezones, or the RAMFlight it's ultimately
being compared against.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from models.flight import RawResponse


class BaseParser(ABC):
    source_name: str

    @abstractmethod
    def parse(self, raw: RawResponse) -> list[dict]:
        """Returns a list of raw flight-row dicts. Expected (source-specific)
        keys typically include: airline_name, flight_number, departure_time,
        arrival_time, duration, stops, price, currency, cabin.

        Must raise utils.errors.ParserStructureError if the page loaded
        successfully but an expected structural element is missing —
        that's a signal the site layout changed, not a data-quality issue.
        """
        raise NotImplementedError
