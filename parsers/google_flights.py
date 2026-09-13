"""
Parser for the fast-flights-based Google Flights scraper.

Unlike parsers/kayak.py, there's no HTML to interpret here — the scraper
already returns pre-parsed structured data (numeric price/duration, real
datetimes). This parser's only job is deserializing the JSON the scraper
wrote and validating its shape, matching the same
RawResponse -> list[dict] contract every other parser follows so the rest
of the pipeline (normalization/matching/storage) doesn't need to know
this source is different.
"""
from __future__ import annotations

import json

from models.flight import RawResponse
from parsers.base import BaseParser
from utils.errors import ParserStructureError


class GoogleFlightsParser(BaseParser):
    source_name = "google_flights"

    def parse(self, raw: RawResponse) -> list[dict]:
        try:
            rows = json.loads(raw.content)
        except json.JSONDecodeError as exc:
            raise ParserStructureError(
                f"Google Flights source returned unparsable JSON: {exc}",
                source=self.source_name,
            ) from exc

        if not isinstance(rows, list):
            raise ParserStructureError(
                "Expected a JSON list of itinerary rows from Google Flights source",
                source=self.source_name,
            )
        return rows
