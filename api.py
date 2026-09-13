"""
Thin HTTP wrapper around main.py's run_search_session() / generate_report(),
for n8n (or anything else) to trigger over HTTP instead of the CLI.

This is intentionally thin — no scraping/parsing/matching logic lives
here. It exists only to translate HTTP requests into calls to the exact
same functions the CLI uses, matching the blueprint's original plan
(Section 14: n8n integration).

WHY POLLING, NOT A SINGLE SYNCHRONOUS CALL:
A real Kayak run takes real time (~20+ seconds per flight, scaled by
however many flights are in the input file, plus retries on flaky
scrapes). A single HTTP request that blocks until everything finishes
risks timing out on n8n's side, or on any reverse proxy/tunnel sitting in
front of this service. So the flow is:

  1. POST /sessions          -> starts the run in a background thread,
                                 returns immediately with a session_id
  2. GET  /sessions/{id}      -> poll this until status is no longer "running"
  3. GET  /sessions/{id}/report -> once completed, fetch the actual Excel file

RUNNING THIS SERVICE:
    pip install fastapi uvicorn python-multipart
    uvicorn api:app --host 0.0.0.0 --port 8000

Then in n8n, point HTTP Request nodes at http://<this-machine>:8000
(or a tunnel/ngrok URL if n8n runs elsewhere, e.g. n8n Cloud).
"""
from __future__ import annotations

import re
import threading
import uuid
from datetime import date as date_cls, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config.settings import PROJECT_ROOT, settings
from main import generate_report, run_search_session
from models.flight import CabinClass
from services.input_service import InputValidationError
from services.live_search import LiveSearchError, run_live_search

app = FastAPI(
    title="RAM Competitor Flight Intelligence API",
    description="HTTP wrapper for triggering competitor-search runs and fetching reports, built for n8n.",
    version="1.1.0",
)

# In-memory job tracking. Fine for a single-process PoC; if this ever runs
# with multiple workers/processes, this would need to move to the same
# database the pipeline already uses (StorageService), not stay in memory.
_jobs: dict[str, dict] = {}

# Dashboard searches keyed by job id. Same reasoning as `_jobs`: single
# process, short-lived, and the result is a live view rather than a record.
_searches: dict[str, dict] = {}

_IATA_RE = re.compile(r"^[A-Z]{3}$")


class SessionStartResponse(BaseModel):
    session_id: str
    status: Literal["running"]


class SessionStatusResponse(BaseModel):
    session_id: str
    status: Literal["running", "completed", "failed"]
    error: str | None = None
    report_ready: bool = False


class StartSessionFromTextRequest(BaseModel):
    csv_content: str
    """Raw CSV text, e.g. 'Flight,Origin,Destination,Date\\nAT200,CMN,CDG,2026-07-15'.
    Use this instead of the file-upload endpoint from n8n — the HTTP
    Request node's multipart/form-data file handling has several open,
    unresolved bugs as of this writing (field names not respected, "No
    file field in request" errors, failures specific to n8n Cloud). A
    plain JSON string body sidesteps all of that. Build this string in
    n8n with a Set or Code node from whatever your real flight source is
    (Google Sheets, Airtable, a database, etc.)."""


def _run_in_background(job_id: str, input_file_path: str) -> None:
    try:
        session_id = run_search_session(input_file_path)
        _jobs[job_id]["status"] = "completed"
        _jobs[job_id]["session_id"] = session_id
    except Exception as exc:  # noqa: BLE001 — surface any failure to the poller rather than losing it
        _jobs[job_id]["status"] = "failed"
        _jobs[job_id]["error"] = str(exc)


def _start_background_job(upload_path: Path) -> SessionStartResponse:
    job_id = str(uuid.uuid4())
    _jobs[job_id] = {"status": "running", "session_id": None, "error": None}

    try:
        from services.input_service import load_ram_flights
        load_ram_flights(str(upload_path))
    except InputValidationError as exc:
        raise HTTPException(400, f"Invalid input file: {exc}") from exc

    thread = threading.Thread(target=_run_in_background, args=(job_id, str(upload_path)), daemon=True)
    thread.start()
    return SessionStartResponse(session_id=job_id, status="running")


@app.post("/sessions/from-text", response_model=SessionStartResponse)
async def start_session_from_text(body: StartSessionFromTextRequest) -> SessionStartResponse:
    """RECOMMENDED endpoint for n8n. Accepts the flight list as a plain
    JSON string (CSV content) instead of a file upload — avoids n8n's
    documented multipart/form-data reliability issues entirely. In n8n,
    send a normal 'JSON' body: {"csv_content": "Flight,Origin,..."}."""
    job_id_seed = str(uuid.uuid4())
    upload_path = settings.input_dir / f"upload_{job_id_seed}.csv"
    upload_path.write_text(body.csv_content, encoding="utf-8")
    return _start_background_job(upload_path)


@app.post("/sessions", response_model=SessionStartResponse)
async def start_session(file: UploadFile) -> SessionStartResponse:
    """Accepts an uploaded RAM flight list (CSV or Excel) and starts a
    search session in the background.

    NOTE for n8n users: prefer POST /sessions/from-text instead. n8n's
    HTTP Request node has several open, unresolved bugs around sending
    multipart/form-data file uploads (as of 2026) — this endpoint is kept
    for direct API use (curl, Postman, another Python script, etc.) where
    multipart uploads aren't a problem."""
    if not file.filename or not file.filename.lower().endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(400, "File must be .csv, .xlsx, or .xls")

    job_id = str(uuid.uuid4())
    upload_path = settings.input_dir / f"upload_{job_id}_{file.filename}"
    upload_path.write_bytes(await file.read())
    return _start_background_job(upload_path)


@app.get("/sessions/{job_id}", response_model=SessionStatusResponse)
async def get_session_status(job_id: str) -> SessionStatusResponse:
    """Poll this endpoint until status is 'completed' or 'failed'."""
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, f"No session found with id {job_id}")

    return SessionStatusResponse(
        session_id=job_id,
        status=job["status"],
        error=job.get("error"),
        report_ready=job["status"] == "completed",
    )


@app.get("/sessions/{job_id}/report")
async def get_session_report(job_id: str, format: Literal["xlsx", "csv"] = "xlsx") -> FileResponse:
    """Once status is 'completed', fetches the generated report file.
    Generates it on first request and caches the path for subsequent calls."""
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(404, f"No session found with id {job_id}")
    if job["status"] == "running":
        raise HTTPException(409, "Session is still running — poll GET /sessions/{job_id} until completed")
    if job["status"] == "failed":
        raise HTTPException(500, f"Session failed: {job.get('error')}")

    if "report_path" not in job:
        job["report_path"] = generate_report(job["session_id"])

    report_path = Path(job["report_path"])
    if format == "csv":
        report_path = report_path.with_suffix(".csv")

    if not report_path.exists():
        raise HTTPException(500, f"Report file not found at expected path: {report_path}")

    media_type = "text/csv" if format == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return FileResponse(path=report_path, filename=report_path.name, media_type=media_type)


@app.get("/health")
async def health() -> dict:
    """Simple reachability check — point an n8n 'test connection' step here."""
    return {"status": "ok", "active_sources": settings.active_sources}


# ---------------------------------------------------------------------------
# Dashboard endpoints
#
# The n8n endpoints above drive the batch pipeline from a flight list. The
# dashboard drives the same scrapers the other way round: one route + date,
# live, rendered in the browser. See services/live_search.py for why it
# doesn't go through StorageService.
# ---------------------------------------------------------------------------


class RouteSearchRequest(BaseModel):
    origin: str
    destination: str
    date: str
    cabin: str = "economy"


class RouteSearchAccepted(BaseModel):
    job_id: str
    status: Literal["running"]


def _validate_route(origin: str, destination: str, raw_date: str) -> tuple[str, str, date_cls]:
    origin = origin.strip().upper()
    destination = destination.strip().upper()
    for label, code in (("origin", origin), ("destination", destination)):
        if not _IATA_RE.match(code):
            raise HTTPException(400, f"{label} must be a 3-letter IATA code, got {code!r}")

    if origin == destination:
        raise HTTPException(400, "Origin and destination must differ")

    try:
        flight_date = datetime.strptime(raw_date.strip(), "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(400, f"date must be YYYY-MM-DD, got {raw_date!r}") from None

    if flight_date < date_cls.today():
        raise HTTPException(400, f"date must not be in the past: {flight_date}")

    return origin, destination, flight_date


# Cabin is validated against the domain enum rather than a loose string so
# an unsupported cabin is rejected up front instead of silently falling
# back to economy inside the scraper and returning fares the caller did
# not ask for.
_VALID_CABINS = {c.value for c in CabinClass}


def _validate_cabin(cabin: str) -> str:
    cabin = (cabin or "economy").strip().lower()
    if cabin not in _VALID_CABINS:
        raise HTTPException(400, f"cabin must be one of {sorted(_VALID_CABINS)}, got {cabin!r}")
    return cabin


def _run_route_search(job_id: str, origin: str, destination: str, flight_date: date_cls, cabin: str) -> None:
    try:
        _searches[job_id]["result"] = run_live_search(origin, destination, flight_date, cabin=cabin)
        _searches[job_id]["status"] = "completed"
    except LiveSearchError as exc:
        _searches[job_id]["status"] = "failed"
        _searches[job_id]["error"] = str(exc)
    except Exception as exc:  # noqa: BLE001 — surface any failure to the poller
        _searches[job_id]["status"] = "failed"
        _searches[job_id]["error"] = f"{type(exc).__name__}: {exc}"


@app.get("/api/config")
async def dashboard_config() -> dict:
    """Tells the UI which sources are live, so it can label results honestly
    instead of implying coverage the configuration doesn't actually have."""
    return {
        "active_sources": settings.active_sources,
        "cabin_default": "economy",
        "cabins": [
            {"value": "economy", "label": "Economy Cabin"},
            {"value": "premium_economy", "label": "Premium economy Cabin"},
            {"value": "business", "label": "Business Cabin"},
            {"value": "first", "label": "First Cabin"},
        ],
    }


@app.post("/api/search", response_model=RouteSearchAccepted)
async def search_route(body: RouteSearchRequest) -> RouteSearchAccepted:
    """Starts a live competitor search for one route/date and returns a job
    id to poll. A real Kayak run takes 20-60s (plus retries), far too long
    to hold an HTTP request open behind a proxy or tunnel."""
    origin, destination, flight_date = _validate_route(body.origin, body.destination, body.date)
    cabin = _validate_cabin(body.cabin)

    job_id = str(uuid.uuid4())
    _searches[job_id] = {
        "status": "running",
        "query": {
            "origin": origin,
            "destination": destination,
            "flight_date": flight_date.isoformat(),
            "cabin": cabin,
        },
        "result": None,
        "error": None,
    }

    thread = threading.Thread(
        target=_run_route_search, args=(job_id, origin, destination, flight_date, cabin), daemon=True
    )
    thread.start()
    return RouteSearchAccepted(job_id=job_id, status="running")


@app.get("/api/search/{job_id}")
async def get_search_result(job_id: str) -> dict[str, Any]:
    job = _searches.get(job_id)
    if job is None:
        raise HTTPException(404, f"No search found with id {job_id}")
    return job


# Mounted last so every route above wins over the static file handler.
_web_dir = PROJECT_ROOT / "web"
if _web_dir.is_dir():
    app.mount("/", StaticFiles(directory=str(_web_dir), html=True), name="dashboard")
