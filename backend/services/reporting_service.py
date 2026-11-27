"""Reporting Service — Admin Dashboard KPIs, Utilization, Trends, Daily/Weekly/Monthly Reports & CSV (US-26..28, US-31..34)."""

import csv
import io
from typing import Any, Dict

from backend.repositories.reporting_repo import ReportingRepository
from backend.validators import validate_enum


class ReportingService:
    def __init__(self, reporting_repo: ReportingRepository):
        self.repo = reporting_repo

    def get_dashboard(self) -> Dict[str, Any]:
        return self.repo.get_dashboard_statistics()

    def get_utilization(self) -> Dict[str, Any]:
        return self.repo.get_utilization_analysis()

    def get_trends(self, days: int = 14) -> Dict[str, Any]:
        safe_days = max(3, min(60, int(days)))
        return {"days": safe_days, "series": self.repo.get_reservation_trends(days=safe_days)}

    def generate_report(self, period: str = "daily") -> Dict[str, Any]:
        valid_period = validate_enum(period, ("daily", "weekly", "monthly"), "فترة التقرير")
        return self.repo.generate_period_report(valid_period)

    def export_report_csv(self, period: str = "daily") -> str:
        report = self.generate_report(period)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ChargeSpot Report", report["period"].upper(), "From", report["from"], "To", report["to"]])
        writer.writerow([])
        writer.writerow(["Summary Metric", "Value"])
        s = report["summary"]
        writer.writerow(["Total Sessions", s["totalSessions"]])
        writer.writerow(["Total Energy (kWh)", s["totalEnergyKWh"]])
        writer.writerow(["Billed Amount (SAR)", s["billedAmount"]])
        writer.writerow(["Collected Revenue (SAR)", s["collectedRevenue"]])
        writer.writerow(["Total Reservations", s["totalReservations"]])
        writer.writerow(["Cancellation/No-Show Rate (%)", s["cancellationAndNoShowRatePercent"]])
        writer.writerow([])
        writer.writerow(["Station ID", "Station Name", "Sessions", "Energy (kWh)", "Revenue (SAR)"])
        for row in report["byStation"]:
            writer.writerow([row["stationId"], row["stationName"], row["sessions"], row["energyKWh"], row["revenue"]])
        return buf.getvalue()
