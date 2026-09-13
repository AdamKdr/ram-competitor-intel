"""
Real Kayak HTML parser.

Selectors updated 2026-07-09 against real captured Kayak HTML (CMN-CDG
search) — the original selectors were educated guesses at build time and
didn't match the live page. Kayak's markup uses short, non-semantic,
likely auto-generated class names (e.g. "vmXl", "c_cgF", "hJSA") that are
very likely to change again without notice — if this parser starts
raising ParserStructureError, that's the expected failure mode, not a bug;
recapture fresh HTML (output/raw_captures/) and update the selectors below
and in config/sources.yaml together.

Known structure as of 2026-07-09:
  - Each result row: <li class="hJSA-item">
  - Airline name: NOT text — it's the `alt` attribute of the carrier <img>
  - Departure & arrival time: both inside ONE element
    (".vmXl-mod-variant-large"), as "10:25 – 14:30" — split, not two selectors
  - Stops: ".JWEO .vmXl-mod-variant-default" -> e.g. "direct", "1 stop"
  - Duration: ".xdW8 .vmXl-mod-variant-default" -> e.g. "3h 05m"
  - Price: ".e2GB-price-text" -> e.g. "5,800 MAD" (amount + currency code
    together in one string, non-breaking space between them — split, not
    a plain float cast)

IMPORTANT — updated 2026-07-11 after Kayak restructured the page again:
  Price is NO LONGER nested inside the result item at all (previous note
  above about 2-per-row fare tiers no longer applies to this structure).
  It now lives in a parallel/sibling column. Confirmed via an automated
  DOM ancestor-walk that each item and its price consistently share a
  common ancestor with class "nrc6-inner", 5 levels up from the item.
  This parser now looks up each item's OWN wrapper via that ancestor and
  searches for price WITHIN it — not a blind index-based pairing of
  "item N goes with price N", which would silently misalign every row
  after the first one that happens to be missing a price. Searching per-
  item via the real shared container is slower but safe regardless of
  whether every row has a price.

BAGGAGE — added 2026-09-01:
  Allowances are not in the result row either. They sit in a "Price
  breakdown" tooltip that shares the same "nrc6-inner" wrapper as the row
  (verified 51/51 rows paired correctly). Each allowance is a fee box
  whose aria-label carries the full wording; its visible text is only the
  bare digit, which is ambiguous ("0" covers both "not included" and
  "unknown"), so the aria-label is the only reliable source.
  Wording varies, so each label is classified by KEYWORD rather than
  matched against a fixed list of strings or by fee-box position — a
  layout reorder or a new phrasing then degrades to "unknown" instead of
  silently swapping carry-on and checked baggage.

CABIN — see config/sources.yaml. Cabin is NOT per-row on Kayak; it is the
  cabin the search was run in, requested via the URL. This parser reports
  that value for every row rather than inventing a per-row distinction.
"""
from __future__ import annotations

import re

import yaml
from bs4 import BeautifulSoup

from config.settings import PROJECT_ROOT
from models.flight import RawResponse
from parsers.base import BaseParser
from utils.errors import ParserStructureError

_SOURCES_CONFIG = yaml.safe_load((PROJECT_ROOT / "config" / "sources.yaml").read_text())
_KAYAK_CONFIG = _SOURCES_CONFIG["kayak"]
_SELECTORS = _KAYAK_CONFIG["selectors"]

# Matches a numeric amount (with optional thousands separators/decimals)
# followed by an alphabetic currency code or a known symbol, in either order,
# e.g. "5,800 MAD", "5800MAD", "€312", "$312.50", "312 EUR".
_PRICE_PATTERN = re.compile(
    r"(?P<symbol_pre>[€$£])?\s*"
    r"(?P<amount>[\d][\d,.\s]*\d|\d)"
    r"\s*(?P<code_post>[A-Za-z]{2,3})?"
)
_SYMBOL_TO_CODE = {"€": "EUR", "$": "USD", "£": "GBP"}

# Kayak spells small counts out in some phrasings ("two checked bags
# included in price"), so the count can arrive as a word rather than a
# digit. Only values actually observed are listed; anything else leaves
# the count unknown rather than guessing.
_BAG_COUNT_WORDS = {
    "no": 0,
    "zero": 0,
    "one": 1,
    "single": 1,
    "two": 2,
    "three": 3,
    "four": 4,
}


class KayakParser(BaseParser):
    source_name = "kayak"

    def __init__(self, cabin: str | None = None) -> None:
        # Cabin is a property of the search, not of any row — see the
        # module docstring. Defaults to whatever config/sources.yaml says,
        # which must stay the same value the scraper puts in the URL,
        # otherwise the reported cabin would describe a different search
        # than the one that produced the prices.
        self.cabin = cabin or _KAYAK_CONFIG.get("cabin", "economy")

    def parse(self, raw: RawResponse) -> list[dict]:
        soup = BeautifulSoup(raw.content, "lxml")
        result_nodes = soup.select(_SELECTORS["results_container"])

        if not result_nodes:
            raise ParserStructureError(
                "No result rows matched the configured Kayak selector — "
                "likely a site layout change; update config/sources.yaml",
                source=self.source_name,
            )

        rows: list[dict] = []
        for node in result_nodes:
            departure_time, arrival_time = self._split_times(node)
            price_amount, price_currency = self._cheapest_price_and_currency(node)
            cabin_bag, checked_bag = self._bag_allowances(node)
            rows.append(
                {
                    "airline_name": self._airline_name(node),
                    "flight_number": None,  # not shown in the collapsed row; would need row expansion
                    "departure_time": departure_time,
                    "arrival_time": arrival_time,
                    "duration": self._text(node, _SELECTORS["duration"]),
                    "stops": self._text(node, _SELECTORS["stops"]),
                    "aircraft": None,
                    "cabin": self.cabin,
                    "cabin_bag_count": cabin_bag["count"],
                    "cabin_bag_state": cabin_bag["state"],
                    "checked_bag_count": checked_bag["count"],
                    "checked_bag_state": checked_bag["state"],
                    "price": price_amount,
                    "currency": price_currency,
                    "booking_url": None,
                }
            )
        return rows

    @staticmethod
    def _airline_name(node) -> str | None:
        """Airline name lives in the carrier logo's alt attribute, not as text."""
        img = node.select_one(_SELECTORS["airline_logo_img"])
        return img.get("alt") if img else None

    @staticmethod
    def _split_times(node) -> tuple[str | None, str | None]:
        """The times container holds both times as sibling <span> elements
        around a dash, e.g. <span>10:25</span><span> – </span><span>14:30</span>.
        Take the first and last span rather than assuming exactly 3 children."""
        container = node.select_one(_SELECTORS["times_container"])
        if not container:
            return None, None
        spans = container.find_all("span")
        texts = [s.get_text(strip=True) for s in spans if s.get_text(strip=True)]
        if len(texts) < 2:
            return None, None
        return texts[0], texts[-1]

    @staticmethod
    def _text(node, selector: str | None) -> str | None:
        if not selector:
            return None
        found = node.select_one(selector)
        return found.get_text(strip=True) if found else None

    @classmethod
    def _cheapest_price_and_currency(cls, node) -> tuple[float | None, str | None]:
        """Finds THIS item's own row_wrapper ancestor (the shared container
        confirmed to link an item to its price, since price is no longer
        nested inside the item itself), then selects all price elements
        within that specific wrapper and returns the cheapest.

        Falls back to searching within the item itself if row_wrapper isn't
        configured or isn't found — keeps this working even if Kayak's
        structure reverts to the older nested-price layout.
        """
        price_selector = _SELECTORS.get("price")
        if not price_selector:
            return None, None

        search_root = cls._row_wrapper(node)

        candidates: list[tuple[float, str | None]] = []
        for el in search_root.select(price_selector):
            text = el.get_text(strip=True)
            amount, currency = cls._parse_price_and_currency(text)
            if amount is not None:
                candidates.append((amount, currency))

        if not candidates:
            return None, None
        return min(candidates, key=lambda pair: pair[0])

    @staticmethod
    def _row_wrapper(node):
        """The container that holds BOTH the result row and the data Kayak
        moved out of it (price column, baggage tooltip). Shared by every
        extraction that needs those siblings."""
        wrapper_class = _SELECTORS.get("row_wrapper", "").lstrip(".")
        if not wrapper_class:
            return node
        wrapper = node.find_parent(class_=wrapper_class)
        return wrapper if wrapper is not None else node

    @classmethod
    def _bag_allowances(cls, node) -> tuple[dict, dict]:
        """Reads carry-on and checked-bag allowance for one result row.

        Returns two dicts of {"count": int|None, "state": str|None}. Both
        come back empty-ish (None/None) when Kayak shows no tooltip, which
        is the honest answer — no allowance was published for that fare.
        """
        empty = {"count": None, "state": None}
        cabin_bag, checked_bag = dict(empty), dict(empty)

        tooltip_selector = _SELECTORS.get("price_breakdown")
        fee_box_selector = _SELECTORS.get("fee_box")
        if not tooltip_selector or not fee_box_selector:
            return cabin_bag, checked_bag

        tooltip = cls._row_wrapper(node).select_one(tooltip_selector)
        if tooltip is None:
            return cabin_bag, checked_bag

        for box in tooltip.select(fee_box_selector):
            label = (box.get("aria-label") or "").strip().lower()
            if not label:
                continue
            count, state = cls._parse_bag_label(label)
            if "carry-on" in label or "carryon" in label:
                cabin_bag = {"count": count, "state": state}
            elif "checked" in label or "check-in" in label or "hold" in label:
                checked_bag = {"count": count, "state": state}

        return cabin_bag, checked_bag

    @staticmethod
    def _parse_bag_label(label: str) -> tuple[int | None, str | None]:
        """Interprets one fee-box aria-label, e.g.
        'two checked bags included in price' -> (2, 'included').

        Classified by keyword so that new wording or a reordered tooltip
        degrades to unknown instead of mislabelling a fare.
        """
        if "prohibited" in label or "not allowed" in label:
            return 0, "prohibited"
        if "unknown" in label:
            return None, "unknown"

        count = None
        digit = re.search(r"\d+", label)
        if digit:
            count = int(digit.group(0))
        else:
            for word, value in _BAG_COUNT_WORDS.items():
                if re.search(rf"\b{word}\b", label):
                    count = value
                    break

        # Checked before the bare "included" so that the phrase
        # "not included in price" is not read as a positive.
        if "not included" in label:
            return count, "not_included"
        if "included" in label or "in price" in label:
            return count, "included"
        return count, None

    @staticmethod
    def _parse_price_and_currency(raw_price: str | None) -> tuple[float | None, str | None]:
        """Splits '5,800 MAD', '€312', '$312.50' etc. into (amount, currency_code)."""
        if not raw_price:
            return None, None
        cleaned = raw_price.replace("\xa0", " ").strip()
        match = _PRICE_PATTERN.search(cleaned)
        if not match:
            return None, None

        amount_str = match.group("amount")
        try:
            amount = float(amount_str.replace(",", "").replace(" ", ""))
        except ValueError:
            return None, None

        symbol = match.group("symbol_pre")
        code = match.group("code_post")
        currency = _SYMBOL_TO_CODE.get(symbol) if symbol else (code.upper() if code else None)
        return amount, currency
