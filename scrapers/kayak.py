"""
Real Kayak scraper (Playwright-based).

NOTE: This adapter requires `playwright install chromium` to have been run,
and outbound network access to kayak.com. It will NOT run in network-locked
sandboxes — use scrapers/mock.py there. Enable it by setting
`active_sources: ["kayak"]` in config/settings.py once you're running
somewhere with real network access.

Kayak lazy-loads additional results as you SCROLL, not just on initial
page load — confirmed as the cause of undercounting results in earlier
testing (an early version of this scraper only waited for the initial
result count to stop growing, without ever triggering a scroll, which
silently capped results at whatever loaded without any scroll at all).
This version actively scrolls the results list and re-checks the count
after each scroll, up to a configurable cap, so it captures what a human
scrolling the page would actually see.
"""
from __future__ import annotations

import time as _time
from datetime import datetime

import yaml

from config.settings import PROJECT_ROOT, settings
from models.flight import RawResponse, ScrapingJob
from scrapers.base import BaseScraper
from utils.errors import CaptchaDetectedError, FatalError, RetryableError

_SOURCES_CONFIG = yaml.safe_load((PROJECT_ROOT / "config" / "sources.yaml").read_text())
_KAYAK_CONFIG = _SOURCES_CONFIG["kayak"]


class KayakScraper(BaseScraper):
    source_name = "kayak"

    def __init__(self, headless: bool = True, max_scroll_attempts: int = 15, max_results: int = 60, cabin: str = None):
        self.headless = headless
        self.max_scroll_attempts = max_scroll_attempts
        self.max_results = max_results
        self.cabin = cabin or _KAYAK_CONFIG.get("cabin", "economy")

    def execute(self, job: ScrapingJob) -> RawResponse:
        # Imported lazily so environments without Playwright installed can
        # still import the rest of the package (e.g. to run the mock demo).
        try:
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise FatalError(
                "Playwright is not installed. Run `pip install playwright` "
                "and `playwright install chromium` to use the live Kayak scraper.",
                source=self.source_name,
                job_id=job.job_id,
            ) from exc

        flight = job.ram_flight
        search_url = (
            f"{_KAYAK_CONFIG['base_url']}/{flight.origin}-{flight.destination}/"
            f"{flight.flight_date.isoformat()}?fs=cabin%3D{self._cabin_code()}"
        )
        start = _time.monotonic()
        result_count_seen = 0

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=self.headless)
                context = browser.new_context(
                    user_agent=(
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
                    )
                )
                page = context.new_page()
                try:
                    page.goto(search_url, timeout=_KAYAK_CONFIG["timeout_seconds"] * 1000)

                    if self._looks_like_captcha(page):
                        raise CaptchaDetectedError(
                            "Captcha/bot-challenge page detected on Kayak",
                            source=self.source_name,
                            job_id=job.job_id,
                        )

                    results_selector = _KAYAK_CONFIG["selectors"]["results_container"]
                    page.wait_for_selector(
                        results_selector, timeout=_KAYAK_CONFIG["timeout_seconds"] * 1000
                    )
                    result_count_seen = self._scroll_to_load_more(page, results_selector)

                    html = page.content()
                except Exception:
                    self._save_failure_capture(page, job)
                    raise
                finally:
                    browser.close()

        except CaptchaDetectedError:
            raise
        except PlaywrightTimeoutError as exc:
            raise RetryableError(
                f"Timed out waiting for Kayak results: {exc}. "
                f"Diagnostic screenshot/HTML saved to output/raw_captures/ — "
                f"open the .png to see what the page actually showed.",
                source=self.source_name, job_id=job.job_id,
            ) from exc
        except Exception as exc:  # noqa: BLE001 — deliberately broad at the adapter boundary
            raise RetryableError(
                f"Unexpected error scraping Kayak: {exc}", source=self.source_name, job_id=job.job_id
            ) from exc

        duration_ms = int((_time.monotonic() - start) * 1000)
        return RawResponse(
            source=self.source_name,
            content=html,
            content_type="html",
            url=search_url,
            duration_ms=duration_ms,
        )

    def _cabin_code(self) -> str:
        """Maps a cabin name to the code Kayak expects in `fs=cabin=<code>`.

        An unrecognised cabin falls back to economy rather than raising:
        a wrong-but-valid cabin URL still returns real fares, whereas an
        invalid code returns an empty page and looks like a site outage.
        """
        codes = _KAYAK_CONFIG.get("cabin_codes") or {}
        return codes.get(self.cabin, codes.get("economy", "e"))

    def _scroll_to_load_more(self, page, results_selector: str, stable_checks_needed: int = 2, interval_s: float = 1.2) -> int:
        """Actively scrolls the results list and tracks the result count
        after each scroll, continuing until either:
          - the count stops growing for `stable_checks_needed` consecutive
            scrolls (genuinely reached the end), or
          - `self.max_scroll_attempts` scrolls have happened, or
          - `self.max_results` results have been seen (safety cap so a
            single search can't run indefinitely on a huge result set)
        Returns the final result count seen, for logging/diagnostics.
        """
        previous_count = page.locator(results_selector).count()
        stable_checks = 0

        for _ in range(self.max_scroll_attempts):
            if previous_count >= self.max_results:
                break

            page.mouse.wheel(0, 2000)
            _time.sleep(interval_s)

            current_count = page.locator(results_selector).count()
            if current_count == previous_count:
                stable_checks += 1
                if stable_checks >= stable_checks_needed:
                    break
            else:
                stable_checks = 0
            previous_count = current_count

        return previous_count

    @staticmethod
    def _looks_like_captcha(page) -> bool:
        title = (page.title() or "").lower()
        return any(marker in title for marker in ("captcha", "are you a robot", "access denied"))

    @staticmethod
    def _save_failure_capture(page, job: ScrapingJob) -> None:
        """Saves a screenshot + full HTML on any failure, so a stalled/blocked/
        unexpected page can be diagnosed after the fact without re-running
        with a visible browser. This is the audit trail described in the
        blueprint's error-handling section (parsing_error / structure-change
        diagnosis)."""
        try:
            settings.raw_captures_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
            base_name = f"kayak_{job.ram_flight.flight_number}_{stamp}_{job.job_id[:8]}"

            screenshot_path = settings.raw_captures_dir / f"{base_name}.png"
            html_path = settings.raw_captures_dir / f"{base_name}.html"

            page.screenshot(path=str(screenshot_path), full_page=True)
            html_path.write_text(page.content(), encoding="utf-8")
        except Exception:
            # Never let a diagnostic-capture failure mask the original error.
            pass
