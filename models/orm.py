"""
SQLAlchemy ORM models — the persistence-side twin of models/flight.py.

Kept deliberately separate from the Pydantic domain models: the domain
models flow through the pipeline in memory, these describe what gets
written to disk. StorageService is the only module that should import
both and translate between them.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class SearchSessionORM(Base):
    __tablename__ = "search_sessions"

    session_id = Column(String, primary_key=True)
    started_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    ram_flights_count = Column(Integer, default=0)
    total_competitors_found = Column(Integer, default=0)
    status = Column(String, nullable=False, default="running")

    ram_flights = relationship("RAMFlightORM", back_populates="session")
    jobs = relationship("SearchJobORM", back_populates="session")


class RAMFlightORM(Base):
    __tablename__ = "ram_flights"
    __table_args__ = (UniqueConstraint("flight_number", "flight_date", name="uq_ram_flight_date"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    flight_number = Column(String, nullable=False)
    origin = Column(String(3), nullable=False)
    destination = Column(String(3), nullable=False)
    flight_date = Column(Date, nullable=False)
    scheduled_departure = Column(Time, nullable=True)
    scheduled_arrival = Column(Time, nullable=True)
    session_id = Column(String, ForeignKey("search_sessions.session_id"))

    session = relationship("SearchSessionORM", back_populates="ram_flights")
    jobs = relationship("SearchJobORM", back_populates="ram_flight")
    competitor_flights = relationship("CompetitorFlightORM", back_populates="ram_flight")


class SearchJobORM(Base):
    __tablename__ = "search_jobs"

    job_id = Column(String, primary_key=True)
    session_id = Column(String, ForeignKey("search_sessions.session_id"), nullable=False)
    ram_flight_id = Column(Integer, ForeignKey("ram_flights.id"), nullable=False)
    source = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    attempts = Column(Integer, default=0)
    last_error = Column(String, nullable=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    session = relationship("SearchSessionORM", back_populates="jobs")
    ram_flight = relationship("RAMFlightORM", back_populates="jobs")
    competitor_flights = relationship("CompetitorFlightORM", back_populates="job")


class CompetitorFlightORM(Base):
    __tablename__ = "competitor_flights"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job_id = Column(String, ForeignKey("search_jobs.job_id"), nullable=False)
    ram_flight_id = Column(Integer, ForeignKey("ram_flights.id"), nullable=False)

    airline_name = Column(String, nullable=False)
    airline_iata = Column(String(3), nullable=True)
    flight_number = Column(String, nullable=True)
    origin = Column(String(3), nullable=False)
    destination = Column(String(3), nullable=False)
    flight_date = Column(Date, nullable=False)
    departure_time = Column(DateTime, nullable=True)
    arrival_time = Column(DateTime, nullable=True)
    duration_minutes = Column(Integer, nullable=True)
    stop_type = Column(String, nullable=True)
    stop_count = Column(Integer, default=0)
    aircraft_type = Column(String, nullable=True)
    cabin = Column(String, nullable=True)
    fare_class = Column(String, nullable=True)
    price_amount = Column(Float, nullable=True)
    price_currency = Column(String, nullable=True)
    booking_url = Column(String, nullable=True)
    is_codeshare = Column(Boolean, default=False)
    operating_airline = Column(String, nullable=True)

    source_website = Column(String, nullable=False)
    search_timestamp = Column(DateTime, nullable=False)
    scraping_duration_ms = Column(Integer, nullable=True)
    confidence_score = Column(Float, default=1.0)
    raw_payload_ref = Column(String, nullable=True)

    job = relationship("SearchJobORM", back_populates="competitor_flights")
    ram_flight = relationship("RAMFlightORM", back_populates="competitor_flights")


class HistoricalPriceORM(Base):
    __tablename__ = "historical_prices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    flight_signature = Column(String, nullable=False)
    price_amount = Column(Float, nullable=False)
    price_currency = Column(String, nullable=False)
    cabin = Column(String, nullable=True)
    recorded_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    source_website = Column(String, nullable=False)


Index("idx_competitor_route_date", CompetitorFlightORM.origin, CompetitorFlightORM.destination, CompetitorFlightORM.flight_date)
Index("idx_historical_signature", HistoricalPriceORM.flight_signature, HistoricalPriceORM.recorded_at)
Index("idx_jobs_session", SearchJobORM.session_id)
