"""
CLI entrypoint for the RAM Competitor Flight Intelligence PoC.

This module exposes exactly the two operations described in the
blueprint's n8n-integration section (Section 14):

    run_search_session(input_file_path) -> session_id
    generate_report(session_id, output_format) -> output_file_path

Both are plain functions with typed input/output — wrapping them in a
FastAPI service later (for n8n to call over HTTP) means adding a thin
`api.py`, not touching anything below.

Usage:
    python main.py run --input input/ram_flights_sample.csv
    python main.py report --session-id <id>
    python main.py run-and-report --input input/ram_flights_sample.csv
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config.settings import settings
from parsers.mock import MockParser
from scrapers.mock import MockScraper
from services.input_service import InputValidationError, load_ram_flights
from services.reporting_service import generate_report as _generate_report
from services.search_orchestrator import SearchOrchestrator, SourceAdapter
from services.storage_service import StorageService
from utils.logger import get_logger

logger = get_logger("ram_intel", settings.logs_dir, settings.log_level)


def build_adapters(source_names: list[str], cabin: str | None = None) -> list[SourceAdapter]:
    """Maps configured source names to their (scraper, parser) pair.

    Real sources (kayak, google_flights, ...) are imported lazily so
    environments without Playwright installed can still run with "mock".

    `cabin` is passed to BOTH halves of the pair on purpose: the scraper
    needs it to request that cabin, and the parser needs the same value to
    report it back. Sending it to only one would let the scraped prices
    and the stated cabin disagree.
    """
    adapters: list[SourceAdapter] = []
    for name in source_names:
        if name == "mock":
            adapters.append(SourceAdapter("mock", MockScraper(), MockParser()))
        elif name == "kayak":
            from parsers.kayak import KayakParser
            from scrapers.kayak import KayakScraper

            adapters.append(
                SourceAdapter(
                    "kayak",
                    KayakScraper(headless=settings.playwright_headless, cabin=cabin),
                    KayakParser(cabin=cabin),
                )
            )
        elif name == "google_flights":
            from parsers.google_flights import GoogleFlightsParser
            from scrapers.google_flights import GoogleFlightsScraper

            print(
                "\n"
                "!" * 70 + "\n"
                "WARNING: google_flights is UNVERIFIED.\n"
                "Confirmed in real testing: it misses results the real site shows,\n"
                "and returned at least one implausible price. Do not trust its\n"
                "output for decisions without manually cross-checking against\n"
                "google.com/travel/flights first. See config/settings.py for detail.\n"
                + "!" * 70 + "\n"
            )
            adapters.append(
                SourceAdapter("google_flights", GoogleFlightsScraper(currency="MAD"), GoogleFlightsParser())
            )
        else:
            raise ValueError(f"Unknown source: {name!r}")
    return adapters


def run_search_session(input_file_path: str) -> str:
    """Runs the full pipeline for a RAM flight file. Returns session_id."""
    ram_flights = load_ram_flights(input_file_path)
    storage = StorageService(settings.database_url)
    adapters = build_adapters(settings.active_sources)
    orchestrator = SearchOrchestrator(storage, adapters, max_retries=settings.max_retries_per_job)

    session = orchestrator.run_session(ram_flights)
    return session.session_id


def generate_report(session_id: str, output_format: str = "xlsx") -> str:
    """Generates a report for a completed session. Returns the output file path."""
    storage = StorageService(settings.database_url)
    output_path = _generate_report(storage, session_id, settings.reports_dir)
    return str(output_path)


def debug_scrape(input_file_path: str, source: str = "kayak", limit: int = 1) -> None:
    """Runs scrape+parse ONLY (no normalization/matching/storage/reporting)
    for the first `limit` RAM flight(s), prints the raw parsed rows, and
    saves the full raw page HTML to output/raw_captures/ so it can be
    opened and searched in a text editor — the easiest way to find why a
    field (e.g. price) isn't being extracted, without needing to navigate
    live DevTools."""
    import json as _json

    ram_flights = load_ram_flights(input_file_path)[:limit]
    adapters = {a.name: a for a in build_adapters([source])}
    adapter = adapters[source]

    for ram_flight in ram_flights:
        from models.flight import ScrapingJob

        job = ScrapingJob(session_id="debug", ram_flight=ram_flight, source=source)
        print(f"\n=== Scraping {ram_flight.flight_number} ({ram_flight.origin}->{ram_flight.destination}) via {source} ===")
        raw = adapter.scraper.execute(job)
        print(f"Raw response: {len(raw.content)} chars, content_type={raw.content_type}")

        if raw.content_type == "html":
            settings.raw_captures_dir.mkdir(parents=True, exist_ok=True)
            html_path = settings.raw_captures_dir / f"debug_{source}_{ram_flight.flight_number}.html"
            html_path.write_text(raw.content, encoding="utf-8")
            print(f"Full page HTML saved to: {html_path}")

            _print_structure_diagnostics(raw.content, source, ram_flight.flight_number)

        rows = adapter.parser.parse(raw)
        print(f"\nParsed {len(rows)} row(s):\n")
        for i, row in enumerate(rows):
            print(f"--- Row {i} ---")
            print(_json.dumps(row, indent=2, default=str))


def _print_structure_diagnostics(html: str, source: str, flight_number: str) -> None:
    """Answers 'does selector X actually live inside selector Y' with code
    instead of manual text search in a giant single-line HTML file — and
    saves a pretty-printed single result item so it's readable in an editor."""
    if source != "kayak":
        return

    import yaml
    from bs4 import BeautifulSoup

    from config.settings import PROJECT_ROOT

    selectors = yaml.safe_load((PROJECT_ROOT / "config" / "sources.yaml").read_text())["kayak"]["selectors"]
    soup = BeautifulSoup(html, "lxml")

    items = soup.select(selectors["results_container"])
    all_prices = soup.select(selectors["price"]) if selectors.get("price") else []

    print(f"\n--- Structure check ---")
    print(f"'{selectors['results_container']}' matches: {len(items)} (flight result items)")
    print(f"'{selectors.get('price')}' matches: {len(all_prices)} (price elements anywhere on page)")

    if items:
        nested_counts = [len(item.select(selectors["price"])) for item in items[:5]] if selectors.get("price") else []
        print(f"Price elements found NESTED INSIDE each of the first {len(nested_counts)} items: {nested_counts}")

        if nested_counts and all(c == 0 for c in nested_counts):
            print(">>> Price is NOT inside the item container — it lives elsewhere on the page.")
            if len(items) == len(all_prices):
                print(">>> Item count matches price count exactly (1:1) — likely two PARALLEL")
                print("    lists (e.g. flight details column + price column) meant to line up by")
                print("    position, not nesting. Searching for their common ancestor...")
                _find_and_report_common_ancestor(items, all_prices, source, flight_number)
            else:
                print(f">>> Item count ({len(items)}) != price count ({len(all_prices)}) — not a simple")
                print("    1:1 parallel-list relationship. Needs manual inspection.")
        elif nested_counts and any(c > 1 for c in nested_counts):
            print(">>> Multiple prices per item (likely multiple fare tiers, e.g. Basic vs Standard).")

        # Save a pretty-printed single item for easy manual reading
        settings.raw_captures_dir.mkdir(parents=True, exist_ok=True)
        snippet_path = settings.raw_captures_dir / f"debug_{source}_{flight_number}_single_item.html"
        snippet_path.write_text(items[0].prettify(), encoding="utf-8")
        print(f"First item, pretty-printed and readable, saved to: {snippet_path}")


def _find_and_report_common_ancestor(items, prices, source: str, flight_number: str) -> None:
    """For the first few (item, price) index pairs, walks up the DOM from
    the item until it finds an ancestor that also contains the
    correspondingly-indexed price element. If this pattern holds
    consistently across multiple indices, it strongly confirms the two
    lists are meant to be read as parallel/aligned by position — telling
    us exactly what container to update the parser to read from, without
    needing to manually click through DevTools."""
    findings = []
    for i in range(min(3, len(items), len(prices))):
        item, price = items[i], prices[i]
        ancestor = None
        depth = 0
        for parent in item.parents:
            depth += 1
            if price in parent.descendants:
                ancestor = parent
                break
        if ancestor is not None:
            tag_desc = f"<{ancestor.name} class={ancestor.get('class')}>"
            findings.append((i, depth, tag_desc))
            print(f"  Index {i}: item and price share a common ancestor {depth} level(s) up: {tag_desc}")
        else:
            findings.append((i, None, None))
            print(f"  Index {i}: NO common ancestor found within the parsed tree (unexpected)")

    depths = [d for _, d, _ in findings if d is not None]
    if len(depths) >= 2 and len(set(depths)) == 1:
        print(f"\n>>> CONSISTENT: every checked pair shares an ancestor at the same depth ({depths[0]}).")
        print("    This confirms items and prices are two parallel, position-aligned lists.")
        print("    Fix: update the parser to zip(items, prices) by index instead of searching")
        print("    for price INSIDE each item.")

        settings.raw_captures_dir.mkdir(parents=True, exist_ok=True)
        ancestor0 = None
        depth = 0
        for parent in items[0].parents:
            depth += 1
            if prices[0] in parent.descendants:
                ancestor0 = parent
                break
        if ancestor0 is not None:
            wrapper_path = settings.raw_captures_dir / f"debug_{source}_{flight_number}_shared_ancestor.html"
            wrapper_path.write_text(ancestor0.prettify()[:20000], encoding="utf-8")
            print(f"    Shared ancestor structure (truncated), pretty-printed, saved to: {wrapper_path}")
    else:
        print("\n>>> INCONSISTENT depths across indices — position-based zip() is NOT safe here.")
        print("    Needs manual inspection of the saved single-item file and the full page HTML.")


def _cli() -> None:
    parser = argparse.ArgumentParser(description="RAM Competitor Flight Intelligence PoC")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a search session from an input file")
    run_parser.add_argument("--input", required=True, help="Path to RAM flights Excel/CSV file")

    report_parser = subparsers.add_parser("report", help="Generate a report for an existing session")
    report_parser.add_argument("--session-id", required=True)

    combined_parser = subparsers.add_parser("run-and-report", help="Run a session and immediately report on it")
    combined_parser.add_argument("--input", required=True)

    debug_parser = subparsers.add_parser(
        "debug-scrape", help="Scrape+parse only (no storage/report) and print raw rows — for diagnosing parser issues"
    )
    debug_parser.add_argument("--input", required=True)
    debug_parser.add_argument("--source", default="kayak")
    debug_parser.add_argument("--limit", type=int, default=1, help="Number of RAM flights to test (default: 1)")

    args = parser.parse_args()

    try:
        if args.command == "run":
            session_id = run_search_session(args.input)
            print(f"Session completed: {session_id}")

        elif args.command == "report":
            path = generate_report(args.session_id)
            print(f"Report written to: {path}")

        elif args.command == "run-and-report":
            session_id = run_search_session(args.input)
            path = generate_report(session_id)
            print(f"Session completed: {session_id}")
            print(f"Report written to: {path}")

        elif args.command == "debug-scrape":
            debug_scrape(args.input, source=args.source, limit=args.limit)

    except InputValidationError as exc:
        print(f"Input error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    _cli()
