"""
Persistence facade. Every other service talks to this module, never
directly to SQLAlchemy — this is what lets the DB move from SQLite to
PostgreSQL (Section 7 of the blueprint) by changing `database_url` alone.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from models.flight import CompetitorFlight, RAMFlight, ScrapingJob, SearchSession
from models.orm import (
    Base,
    CompetitorFlightORM,
    HistoricalPriceORM,
    RAMFlightORM,
    SearchJobORM,
    SearchSessionORM,
)


class StorageService:
    def __init__(self, database_url: str):
        self.engine = create_engine(database_url, future=True)
        Base.metadata.create_all(self.engine)
        self._SessionLocal = sessionmaker(bind=self.engine, future=True)

    # -- sessions ---------------------------------------------------------

    def create_session(self, session: SearchSession) -> None:
        with self._SessionLocal() as db:
            db.add(
                SearchSessionORM(
                    session_id=session.session_id,
                    started_at=session.started_at,
                    status=session.status.value,
                    ram_flights_count=session.ram_flights_count,
                )
            )
            db.commit()

    def complete_session(self, session_id: str, status: str, total_competitors_found: int) -> None:
        with self._SessionLocal() as db:
            row = db.get(SearchSessionORM, session_id)
            if row is None:
                return
            row.completed_at = datetime.utcnow()
            row.status = status
            row.total_competitors_found = total_competitors_found
            db.commit()

    # -- ram flights --------------------------------------------------------

    def save_ram_flight(self, flight: RAMFlight, session_id: str) -> int:
        with self._SessionLocal() as db:
            existing = (
                db.query(RAMFlightORM)
                .filter_by(flight_number=flight.flight_number, flight_date=flight.flight_date)
                .one_or_none()
            )
            if existing:
                return existing.id

            row = RAMFlightORM(
                flight_number=flight.flight_number,
                origin=flight.origin,
                destination=flight.destination,
                flight_date=flight.flight_date,
                scheduled_departure=flight.scheduled_departure,
                scheduled_arrival=flight.scheduled_arrival,
                session_id=session_id,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return row.id

    # -- jobs ---------------------------------------------------------------

    def save_job(self, job: ScrapingJob, ram_flight_id: int) -> None:
        with self._SessionLocal() as db:
            row = db.get(SearchJobORM, job.job_id)
            if row is None:
                row = SearchJobORM(job_id=job.job_id, ram_flight_id=ram_flight_id)
                db.add(row)
            row.session_id = job.session_id
            row.source = job.source
            row.status = job.status.value
            row.attempts = job.attempts
            row.last_error = job.last_error
            row.started_at = job.started_at
            row.finished_at = job.finished_at
            db.commit()

    # -- competitor flights ---------------------------------------------------

    def save_results(self, job: ScrapingJob, ram_flight_id: int, flights: list[CompetitorFlight]) -> None:
        with self._SessionLocal() as db:
            for flight in flights:
                db.add(
                    CompetitorFlightORM(
                        job_id=job.job_id,
                        ram_flight_id=ram_flight_id,
                        airline_name=flight.airline_name,
                        airline_iata=flight.airline_iata,
                        flight_number=flight.flight_number,
                        origin=flight.origin,
                        destination=flight.destination,
                        flight_date=flight.flight_date,
                        departure_time=flight.departure_time,
                        arrival_time=flight.arrival_time,
                        duration_minutes=flight.duration_minutes,
                        stop_type=flight.stop_type.value if flight.stop_type else None,
                        stop_count=flight.stop_count,
                        aircraft_type=flight.aircraft_type,
                        cabin=flight.cabin.value if flight.cabin else None,
                        fare_class=flight.fare_class,
                        price_amount=flight.price_amount,
                        price_currency=flight.price_currency,
                        booking_url=flight.booking_url,
                        is_codeshare=flight.is_codeshare,
                        operating_airline=flight.operating_airline,
                        source_website=flight.source_website,
                        search_timestamp=flight.search_timestamp,
                        scraping_duration_ms=flight.scraping_duration_ms,
                        confidence_score=flight.confidence_score,
                        raw_payload_ref=flight.raw_payload_ref,
                    )
                )
                if flight.price_amount is not None:
                    db.add(
                        HistoricalPriceORM(
                            flight_signature=flight.signature(),
                            price_amount=flight.price_amount,
                            price_currency=flight.price_currency or "UNKNOWN",
                            cabin=flight.cabin.value if flight.cabin else None,
                            recorded_at=flight.search_timestamp,
                            source_website=flight.source_website,
                        )
                    )
            db.commit()

    # -- reporting queries ----------------------------------------------------

    def get_session_data(self, session_id: str) -> dict:
        """Returns everything reporting_service needs for one session, as
        plain dicts/lists (keeps reporting_service decoupled from ORM types).

        Deliberately traces everything through `jobs` (always correctly
        scoped to this session_id) rather than through
        `ram_flights.session_id`. A RAM flight row is unique per
        (flight_number, flight_date) — if the same flight/date was ever
        scraped in an earlier session, that row's session_id still points
        at whichever session first created it, not this one. Going through
        jobs instead means the report is correct even when flights get
        re-scraped across multiple runs."""
        with self._SessionLocal() as db:
            session_row = db.get(SearchSessionORM, session_id)
            jobs = db.query(SearchJobORM).filter_by(session_id=session_id).all()

            job_ids = [j.job_id for j in jobs]
            ram_flight_ids = list({j.ram_flight_id for j in jobs})

            ram_flights = (
                db.query(RAMFlightORM).filter(RAMFlightORM.id.in_(ram_flight_ids)).all()
                if ram_flight_ids
                else []
            )
            competitor_flights = (
                db.query(CompetitorFlightORM)
                .filter(CompetitorFlightORM.job_id.in_(job_ids))
                .all()
                if job_ids
                else []
            )

            return {
                "session": self._row_to_dict(session_row) if session_row else {},
                "ram_flights": [self._row_to_dict(f) for f in ram_flights],
                "jobs": [self._row_to_dict(j) for j in jobs],
                "competitor_flights": [self._row_to_dict(c) for c in competitor_flights],
            }

    @staticmethod
    def _row_to_dict(row) -> dict:
        return {c.name: getattr(row, c.name) for c in row.__table__.columns}
