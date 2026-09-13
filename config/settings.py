"""
Environment-driven configuration. Everything that differs between a dev
laptop, CI, and an eventual n8n-triggered deployment lives here, not
scattered through the codebase.
"""
from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Storage
    database_url: str = f"sqlite:///{PROJECT_ROOT / 'database' / 'ram_intel.db'}"

    # Execution
    max_concurrent_jobs: int = 3
    max_retries_per_job: int = 3
    job_timeout_seconds: int = 45

    # Scraping
    playwright_headless: bool = True
    request_min_delay_seconds: float = 1.5
    request_max_delay_seconds: float = 4.0

    # Paths
    input_dir: Path = PROJECT_ROOT / "input"
    output_dir: Path = PROJECT_ROOT / "output"
    reports_dir: Path = PROJECT_ROOT / "output" / "reports"
    raw_captures_dir: Path = PROJECT_ROOT / "output" / "raw_captures"
    logs_dir: Path = PROJECT_ROOT / "logs"

    # Logging
    log_level: str = "INFO"

    # Which sources to run, in order. "mock" is included so the pipeline
    # is runnable end-to-end without live network/browser access.
    #
    # Trust levels, based on actual verification done so far:
    #   "mock"            - fixture data, not real, for pipeline testing only
    #   "kayak"            - VERIFIED against real captured HTML; prices/times/
    #                        stops confirmed correct against a real page.
    #                        Known gap: no flight numbers (row expansion needed).
    #   "google_flights"   - UNVERIFIED. Built on a third-party reverse-engineered
    #                        library whose own parser pulls fields by raw array
    #                        position with no currency/completeness validation.
    #                        Confirmed missing results vs the real site and
    #                        confirmed-implausible prices in real testing.
    #                        Do not enable this for anything decision-grade
    #                        without independently re-verifying prices against
    #                        a manual google.com/travel/flights search first.
    active_sources: list[str] = ["kayak"]


settings = Settings()

for _dir in (
    settings.input_dir,
    settings.reports_dir,
    settings.raw_captures_dir,
    settings.logs_dir,
    PROJECT_ROOT / "database",
):
    _dir.mkdir(parents=True, exist_ok=True)
