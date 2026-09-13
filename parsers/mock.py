"""Parser for the MockScraper's JSON fixture output."""
from __future__ import annotations

import json

from models.flight import RawResponse
from parsers.base import BaseParser
from utils.errors import ParserStructureError


class MockParser(BaseParser):
    source_name = "mock"

    def parse(self, raw: RawResponse) -> list[dict]:
        try:
            rows = json.loads(raw.content)
        except json.JSONDecodeError as exc:
            raise ParserStructureError(
                f"Mock source returned unparsable JSON: {exc}", source=self.source_name
            ) from exc

        if not isinstance(rows, list):
            raise ParserStructureError(
                "Expected a JSON list of flight rows from mock source", source=self.source_name
            )
        return rows
