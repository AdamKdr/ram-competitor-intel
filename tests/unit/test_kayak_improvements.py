from parsers.kayak import KayakParser
from scrapers.kayak import KayakScraper
from models.flight import RawResponse


class _FakeLocator:
    def __init__(self, count_sequence):
        self._seq = count_sequence
        self._i = 0

    def count(self):
        val = self._seq[min(self._i, len(self._seq) - 1)]
        self._i += 1
        return val


class _FakeMouse:
    def wheel(self, x, y):
        pass


class _FakePage:
    def __init__(self, count_sequence):
        self._locator = _FakeLocator(count_sequence)
        self.mouse = _FakeMouse()

    def locator(self, selector):
        return self._locator


def test_scroll_stops_early_once_results_plateau(monkeypatch):
    monkeypatch.setattr("scrapers.kayak._time.sleep", lambda s: None)
    scraper = KayakScraper(max_scroll_attempts=15, max_results=60)
    page = _FakePage([5, 10, 15, 20, 25, 25, 25])
    final_count = scraper._scroll_to_load_more(page, "li.hJSA-item")
    assert final_count == 25


def test_scroll_respects_max_results_cap_on_unbounded_growth(monkeypatch):
    monkeypatch.setattr("scrapers.kayak._time.sleep", lambda s: None)
    scraper = KayakScraper(max_scroll_attempts=15, max_results=30)
    page = _FakePage(list(range(5, 500, 5)))  # never plateaus
    final_count = scraper._scroll_to_load_more(page, "li.hJSA-item")
    assert final_count >= 30
    assert final_count < 500  # actually stopped, didn't run away


def test_kayak_parser_picks_cheapest_of_multiple_fare_tiers():
    # Reproduces the confirmed real structure: 2 price elements per row
    html = '''
    <li class="hJSA-item">
      <div class="c5iUd-leg-carrier"><img src="x" alt="KLM"></div>
      <div class="vmXl-mod-variant-large"><span>10:25</span><span> - </span><span>14:30</span></div>
      <div class="JWEO"><div class="vmXl-mod-variant-default"><span>direct</span></div></div>
      <div class="xdW8"><div class="vmXl-mod-variant-default">3h 05m</div></div>
      <div class="e2GB-price-text">6,200&nbsp;MAD</div>
      <div class="e2GB-price-text">5,800&nbsp;MAD</div>
    </li>
    '''
    raw = RawResponse(source="kayak", content=html, content_type="html", url="test://")
    rows = KayakParser().parse(raw)
    assert rows[0]["price"] == 5800.0
    assert rows[0]["currency"] == "MAD"


def test_kayak_parser_single_price_still_works():
    # Backward compatibility: a row with only one price element (not the
    # multi-tier case) should still parse correctly.
    html = '''
    <li class="hJSA-item">
      <div class="c5iUd-leg-carrier"><img src="x" alt="Air France"></div>
      <div class="vmXl-mod-variant-large"><span>09:15</span><span> - </span><span>13:05</span></div>
      <div class="JWEO"><div class="vmXl-mod-variant-default"><span>direct</span></div></div>
      <div class="xdW8"><div class="vmXl-mod-variant-default">3h 50m</div></div>
      <div class="e2GB-price-text">312&nbsp;EUR</div>
    </li>
    '''
    raw = RawResponse(source="kayak", content=html, content_type="html", url="test://")
    rows = KayakParser().parse(raw)
    assert rows[0]["price"] == 312.0
    assert rows[0]["currency"] == "EUR"
