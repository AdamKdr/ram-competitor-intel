"""
Domain models for the RAM Competitor Intelligence pipeline.

These are pure data objects (Pydantic v2) with no knowledge of scraping,
storage, or reporting. Every layer of the pipeline passes these types
between each other, which is what keeps the layers independently testable.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, time
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class CabinClass(str, Enum):
    ECONOMY = "economy"
    PREMIUM_ECONOMY = "premium_economy"
    BUSINESS = "business"
    FIRST = "first"


class BagAllowance(str, Enum):
    """How a bag allowance relates to the fare being shown.

    Kept separate from the bag *count* because the two vary independently
    and both matter: "0 bags, not included" means you can still pay to
    check one, whereas "prohibited" means you cannot. Collapsing them into
    a single number would tell a pricing analyst that a $60 no-bag fare
    and a $90 bag-included fare are equivalent, which is exactly the
    comparison this tool exists to make.
    """

    INCLUDED = "included"  # N bags covered by the quoted fare
    NOT_INCLUDED = "not_included"  # 0 bags covered, but available for a fee
    PROHIBITED = "prohibited"  # not permitted at any price
    UNKNOWN = "unknown"  # the source does not say


class StopType(str, Enum):
    DIRECT = "direct"
    ONE_STOP = "one_stop"
    MULTI_STOP = "multi_stop"


class JobStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    RETRYING = "retrying"


class SessionStatus(str, Enum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class RAMFlight(BaseModel):
    """A single flight from RAM's daily schedule input file."""

    flight_number: str
    origin: str
    destination: str
    flight_date: date
    scheduled_departure: Optional[time] = None
    scheduled_arrival: Optional[time] = None

    @field_validator("origin", "destination")
    @classmethod
    def _upper_iata(cls, v: str) -> str:
        v = v.strip().upper()
        if len(v) != 3:
            raise ValueError(f"Expected a 3-letter IATA code, got {v!r}")
        return v

    @field_validator("flight_number")
    @classmethod
    def _upper_flight_number(cls, v: str) -> str:
        return v.strip().upper()


class CompetitorFlight(BaseModel):
    """A normalized flight offered by a competing airline, from any source."""

    airline_name: str
    airline_iata: Optional[str] = None
    flight_number: Optional[str] = None
    origin: str
    destination: str
    flight_date: date
    departure_time: Optional[datetime] = None
    arrival_time: Optional[datetime] = None
    duration_minutes: Optional[int] = None
    stop_type: Optional[StopType] = None
    stop_count: int = 0
    aircraft_type: Optional[str] = None
    cabin: Optional[CabinClass] = None
    fare_class: Optional[str] = None
    # Baggage, as (how many, how they relate to the fare). Both halves are
    # optional independently — Kayak states a count for some fares and
    # only "fee unknown" for others.
    cabin_bag_count: Optional[int] = None
    cabin_bag_state: Optional[BagAllowance] = None
    checked_bag_count: Optional[int] = None
    checked_bag_state: Optional[BagAllowance] = None
    price_amount: Optional[float] = None
    price_currency: Optional[str] = None
    booking_url: Optional[str] = None
    is_codeshare: bool = False
    operating_airline: Optional[str] = None

    # metadata
    source_website: str
    search_timestamp: datetime
    scraping_duration_ms: Optional[int] = None
    confidence_score: float = 1.0
    raw_payload_ref: Optional[str] = None

    def signature(self) -> str:
        """Stable identity for dedup / historical price tracking.

        NOTE: flight number is NOT always available. Kayak's collapsed
        result rows never expose one, so falling back to a literal
        "UNKNOWN" made every itinerary from one airline on one route/date
        collide onto a single signature — dedup then kept one arbitrary
        row per airline and silently discarded everything else (measured:
        33 competitors down to 10 on a CMN-CDG search). When there is no
        flight number we fall back to the itinerary itself, which is the
        closest available proxy for "the same physical flight".
        """
        identity = self.flight_number or self._itinerary_key()
        return "|".join(
            [
                self.airline_iata or self.airline_name,
                identity,
                self.origin,
                self.destination,
                self.flight_date.isoformat(),
            ]
        )

    def _itinerary_key(self) -> str:
        """Times + stops, used as identity only when no flight number exists."""
        departure = self.departure_time.strftime("%H%M") if self.departure_time else "NA"
        arrival = self.arrival_time.strftime("%H%M") if self.arrival_time else "NA"
        return f"{departure}-{arrival}-s{self.stop_count}"


class SearchSession(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    started_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    ram_flights_count: int = 0
    total_competitor_flights_found: int = 0
    status: SessionStatus = SessionStatus.RUNNING


class ScrapingJob(BaseModel):
    job_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    ram_flight: RAMFlight
    source: str
    status: JobStatus = JobStatus.PENDING
    attempts: int = 0
    last_error: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None


class SearchResult(BaseModel):
    job_id: str
    competitor_flights: list[CompetitorFlight] = Field(default_factory=list)
    raw_row_count: int = 0
    matched_count: int = 0


class RawResponse(BaseModel):
    """What a scraper hands to a parser: source + raw content + metadata."""

    source: str
    content: str  # HTML or JSON text
    content_type: str = "html"  # "html" | "json"
    url: Optional[str] = None
    fetched_at: datetime = Field(default_factory=datetime.utcnow)
    duration_ms: Optional[int] = None
