"""
Generates the daily Excel report: Competitor Overview, Competitor Detail,
and Run Summary sheets, with conditional formatting (see blueprint
Section 11).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from services.storage_service import StorageService

_RED_FILL = PatternFill(start_color="FFC7CE", end_color="FFC7CE", fill_type="solid")
_AMBER_FILL = PatternFill(start_color="FFEB9C", end_color="FFEB9C", fill_type="solid")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")


def generate_report(storage: StorageService, session_id: str, output_dir: Path) -> Path:
    data = storage.get_session_data(session_id)
    ram_flights = pd.DataFrame(data["ram_flights"])
    competitor_flights = pd.DataFrame(data["competitor_flights"])
    jobs = pd.DataFrame(data["jobs"])
    session = data["session"]

    overview_df = _build_overview(ram_flights, competitor_flights)
    detail_df = _build_detail(ram_flights, competitor_flights)
    summary_df = _build_summary(session, ram_flights, jobs, competitor_flights)

    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"competitor_report_{session_id[:8]}.xlsx"

    with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
        overview_df.to_excel(writer, sheet_name="Competitor Overview", index=False)
        detail_df.to_excel(writer, sheet_name="Competitor Detail", index=False)
        summary_df.to_excel(writer, sheet_name="Run Summary", index=False)

        _style_sheet(writer.sheets["Competitor Overview"], overview_df)
        _style_sheet(writer.sheets["Competitor Detail"], detail_df)
        _style_sheet(writer.sheets["Run Summary"], summary_df)
        _highlight_detail_sheet(writer.sheets["Competitor Detail"], detail_df)

    # Also drop a flat CSV of the detail sheet — the machine-consumable
    # artifact a downstream tool (or n8n) would ingest.
    csv_path = output_dir / f"competitor_report_{session_id[:8]}.csv"
    detail_df.to_csv(csv_path, index=False)

    return output_path


def _build_overview(ram_flights: pd.DataFrame, competitor_flights: pd.DataFrame) -> pd.DataFrame:
    if ram_flights.empty:
        return pd.DataFrame(
            columns=["RAM Flight", "Route", "Date", "# Competitors Found", "Cheapest Competitor",
                     "Cheapest Price", "Nearest Departure Competitor"]
        )

    rows = []
    for _, ram in ram_flights.iterrows():
        matches = competitor_flights[competitor_flights["ram_flight_id"] == ram["id"]] if not competitor_flights.empty else pd.DataFrame()
        cheapest = matches.dropna(subset=["price_amount"]).sort_values("price_amount").head(1) if not matches.empty else pd.DataFrame()

        rows.append(
            {
                "RAM Flight": ram["flight_number"],
                "Route": f"{ram['origin']}-{ram['destination']}",
                "Date": ram["flight_date"],
                "# Competitors Found": len(matches),
                "Cheapest Competitor": cheapest["airline_name"].iloc[0] if not cheapest.empty else "",
                "Cheapest Price": f"{cheapest['price_amount'].iloc[0]:.2f} {cheapest['price_currency'].iloc[0]}" if not cheapest.empty else "",
                "Nearest Departure Competitor": matches["airline_name"].iloc[0] if not matches.empty else "",
            }
        )
    return pd.DataFrame(rows)


def _build_detail(ram_flights: pd.DataFrame, competitor_flights: pd.DataFrame) -> pd.DataFrame:
    if competitor_flights.empty:
        return pd.DataFrame(
            columns=["RAM Flight", "Airline", "Flight #", "Dep Time", "Arr Time", "Duration (min)",
                     "Stops", "Cabin", "Price", "Currency", "Source", "Confidence", "Codeshare?"]
        )

    flight_lookup = ram_flights.set_index("id")["flight_number"] if not ram_flights.empty else pd.Series(dtype=str)

    detail = competitor_flights.copy()
    detail["RAM Flight"] = detail["ram_flight_id"].map(flight_lookup)
    return detail.rename(
        columns={
            "airline_name": "Airline",
            "flight_number": "Flight #",
            "departure_time": "Dep Time",
            "arrival_time": "Arr Time",
            "duration_minutes": "Duration (min)",
            "stop_count": "Stops",
            "cabin": "Cabin",
            "price_amount": "Price",
            "price_currency": "Currency",
            "source_website": "Source",
            "confidence_score": "Confidence",
            "is_codeshare": "Codeshare?",
        }
    )[
        ["RAM Flight", "Airline", "Flight #", "Dep Time", "Arr Time", "Duration (min)",
         "Stops", "Cabin", "Price", "Currency", "Source", "Confidence", "Codeshare?"]
    ]


def _build_summary(session: dict, ram_flights: pd.DataFrame, jobs: pd.DataFrame, competitor_flights: pd.DataFrame) -> pd.DataFrame:
    status_counts = jobs["status"].value_counts().to_dict() if not jobs.empty else {}
    sources_used = sorted(jobs["source"].unique().tolist()) if not jobs.empty else []

    duration = ""
    if session.get("started_at") and session.get("completed_at"):
        duration = str(session["completed_at"] - session["started_at"])

    metrics = {
        "Session ID": session.get("session_id", ""),
        "Status": session.get("status", ""),
        "RAM flights processed": len(ram_flights),
        "Jobs succeeded": status_counts.get("success", 0),
        "Jobs failed": status_counts.get("failed", 0),
        "Jobs retried at least once": len(jobs[jobs["attempts"] > 1]) if not jobs.empty else 0,
        "Sources used": ", ".join(sources_used),
        "Total competitor flights found": len(competitor_flights),
        "Session duration": duration,
    }
    return pd.DataFrame(list(metrics.items()), columns=["Metric", "Value"])


def _style_sheet(ws, df: pd.DataFrame) -> None:
    for col_idx, column in enumerate(df.columns, start=1):
        cell = ws.cell(row=1, column=col_idx)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
        if df.empty:
            max_len = 12
        else:
            max_len = df[column].apply(lambda v: len(str(v)) if v is not None else 0).max()
        width = max(12, min(40, int(max_len) + 2))
        ws.column_dimensions[get_column_letter(col_idx)].width = width
    ws.freeze_panes = "A2"


def _highlight_detail_sheet(ws, df: pd.DataFrame) -> None:
    if df.empty or "Confidence" not in df.columns:
        return
    confidence_col_idx = df.columns.get_loc("Confidence") + 1
    for row_idx, confidence in enumerate(df["Confidence"], start=2):
        if confidence is not None and confidence < 0.5:
            ws.cell(row=row_idx, column=confidence_col_idx).fill = _AMBER_FILL
