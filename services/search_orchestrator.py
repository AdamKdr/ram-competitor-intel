"""
Coordinates the whole pipeline for a batch of RAM flights across all
configured sources: builds jobs, runs each through
scrape -> parse -> normalize -> match -> store, and applies retry /
circuit-breaker / dead-letter handling around each job.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime

from models.flight import JobStatus, RAMFlight, ScrapingJob, SearchSession, SessionStatus
from parsers.base import BaseParser
from scrapers.base import BaseScraper
from services import matching_service, normalization_service
from services.storage_service import StorageService
from utils.errors import FatalError, RetryableError

logger = logging.getLogger("ram_intel.orchestrator")

# After this many consecutive fatal/exhausted-retry failures on one source
# within a session, stop sending it new jobs for the rest of the run.
CIRCUIT_BREAKER_THRESHOLD = 5


class SourceAdapter:
    def __init__(self, name: str, scraper: BaseScraper, parser: BaseParser):
        self.name = name
        self.scraper = scraper
        self.parser = parser


class SearchOrchestrator:
    def __init__(
        self,
        storage: StorageService,
        adapters: list[SourceAdapter],
        max_retries: int = 3,
    ):
        self.storage = storage
        self.adapters = adapters
        self.max_retries = max_retries
        self._circuit_broken_sources: set[str] = set()
        self._consecutive_failures: dict[str, int] = {a.name: 0 for a in adapters}

    def run_session(self, ram_flights: list[RAMFlight]) -> SearchSession:
        session = SearchSession(ram_flights_count=len(ram_flights))
        self.storage.create_session(session)
        logger.info(
            "search_started",
            extra={"event": "search_started", "session_id": session.session_id,
                   "ram_flight_count": len(ram_flights),
                   "sources": [a.name for a in self.adapters]},
        )

        total_competitors = 0
        any_job_failed = False

        for ram_flight in ram_flights:
            ram_flight_id = self.storage.save_ram_flight(ram_flight, session.session_id)

            for adapter in self.adapters:
                if adapter.name in self._circuit_broken_sources:
                    continue

                job = ScrapingJob(session_id=session.session_id, ram_flight=ram_flight, source=adapter.name)
                result_flights, succeeded = self._run_job(job, adapter, ram_flight_id)
                total_competitors += len(result_flights)
                if not succeeded:
                    any_job_failed = True

        status = SessionStatus.PARTIAL if any_job_failed else SessionStatus.COMPLETED
        self.storage.complete_session(session.session_id, status.value, total_competitors)
        session.completed_at = datetime.utcnow()
        session.status = status
        session.total_competitor_flights_found = total_competitors

        logger.info(
            "search_completed",
            extra={"event": "search_completed", "session_id": session.session_id,
                   "status": status.value, "total_competitor_flights_found": total_competitors},
        )
        return session

    def _run_job(self, job: ScrapingJob, adapter: SourceAdapter, ram_flight_id: int):
        job.status = JobStatus.RUNNING
        job.started_at = datetime.utcnow()
        logger.info("job_started", extra={"event": "job_started", "job_id": job.job_id,
                                           "source": adapter.name, "ram_flight": job.ram_flight.flight_number})

        while True:
            job.attempts += 1
            try:
                raw = adapter.scraper.execute(job)
                raw_rows = adapter.parser.parse(raw)

                candidates = [
                    normalization_service.normalize(
                        row, adapter.name, job.ram_flight.flight_date,
                        origin=job.ram_flight.origin, destination=job.ram_flight.destination,
                    )
                    for row in raw_rows
                ]
                competitors = matching_service.find_competitors(job.ram_flight, candidates)
                competitors = matching_service.deduplicate_across_sources(competitors)

                job.status = JobStatus.SUCCESS
                job.finished_at = datetime.utcnow()
                self.storage.save_job(job, ram_flight_id)
                self.storage.save_results(job, ram_flight_id, competitors)

                self._consecutive_failures[adapter.name] = 0
                logger.info(
                    "job_completed",
                    extra={"event": "job_completed", "job_id": job.job_id, "source": adapter.name,
                           "duration_ms": raw.duration_ms, "raw_row_count": len(raw_rows),
                           "matched_count": len(competitors)},
                )
                return competitors, True

            except RetryableError as exc:
                job.last_error = str(exc)
                if job.attempts < self.max_retries:
                    wait_seconds = min(2 ** job.attempts, 20)
                    job.status = JobStatus.RETRYING
                    logger.warning(
                        "job_retrying",
                        extra={"event": "job_retrying", "job_id": job.job_id, "attempt": job.attempts,
                               "error_type": type(exc).__name__, "wait_seconds": wait_seconds},
                    )
                    time.sleep(wait_seconds)
                    continue
                return self._finalize_failed_job(job, adapter, ram_flight_id, exc)

            except FatalError as exc:
                return self._finalize_failed_job(job, adapter, ram_flight_id, exc)

    def _finalize_failed_job(self, job: ScrapingJob, adapter: SourceAdapter, ram_flight_id: int, exc: Exception):
        job.status = JobStatus.FAILED
        job.last_error = str(exc)
        job.finished_at = datetime.utcnow()
        self.storage.save_job(job, ram_flight_id)

        logger.error(
            "job_failed",
            extra={"event": "job_failed", "job_id": job.job_id, "source": adapter.name,
                   "attempts": job.attempts, "final_error": str(exc)},
        )

        self._consecutive_failures[adapter.name] += 1
        if self._consecutive_failures[adapter.name] >= CIRCUIT_BREAKER_THRESHOLD:
            self._circuit_broken_sources.add(adapter.name)
            logger.critical(
                "circuit_breaker_tripped",
                extra={"event": "circuit_breaker_tripped", "source": adapter.name,
                       "consecutive_failures": self._consecutive_failures[adapter.name]},
            )
        return [], False
