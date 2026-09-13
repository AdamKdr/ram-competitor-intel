"""
Abstract scraper interface. Every source adapter (Kayak, Google Flights,
Skyscanner, Expedia, mock) implements this and nothing else — the
orchestrator never knows which concrete scraper it's talking to.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from models.flight import RawResponse, ScrapingJob


class BaseScraper(ABC):
    """Fetches raw content for a job. Does not parse or interpret it."""

    source_name: str

    @abstractmethod
    def execute(self, job: ScrapingJob) -> RawResponse:
        """Runs the search for `job.ram_flight` against this source and
        returns the raw HTML/JSON response.

        Must raise:
          - utils.errors.RetryableError for timeouts/5xx/rate-limits
          - utils.errors.CaptchaDetectedError if a bot-challenge is hit
          - utils.errors.FatalError for any other unrecoverable failure
        """
        raise NotImplementedError
