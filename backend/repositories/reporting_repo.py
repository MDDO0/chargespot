"""Reporting & Analytics Repository (US-26..28, US-31..34)."""

from datetime import datetime, timedelta
from typing import Any, Dict, List

from backend.database import DatabaseManager
from backend.validators import to_iso, utc_now


class ReportingRepository:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    def get_dashboard_statistics(self) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            now = utc_now()
            today_prefix = now.strftime("%Y-%m-%d")

            active_stations = conn.execute(
                "SELECT COUNT(*) FROM charging_stations WHERE is_deleted = 0"
            ).fetchone()[0]
            total_drivers = conn.execute("SELECT COUNT(*) FROM drivers").fetchone()[0]
            active_drivers = conn.execute(
                "SELECT COUNT(*) FROM drivers WHERE account_status = 'Active'"
            ).fetchone()[0]

            charger_counts = conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM chargers
                WHERE is_deleted = 0
                GROUP BY status
                """
            ).fetchall()
            status_map = {"Available": 0, "Occupied": 0, "Reserved": 0, "OutOfService": 0}
            for row in charger_counts:
                status_map[row["status"]] = row["cnt"]
            total_chargers = sum(status_map.values())
            flagged_chargers = conn.execute(
                "SELECT COUNT(*) FROM chargers WHERE is_deleted = 0 AND (is_flagged = 1 OR status = 'OutOfService')"
            ).fetchone()[0]

            operational_chargers = max(1, total_chargers - status_map["OutOfService"])
            busy_chargers = status_map["Occupied"] + status_map["Reserved"]
            occupancy_rate = round((busy_chargers / operational_chargers) * 100.0, 1) if total_chargers else 0.0

            daily_sessions = conn.execute(
                "SELECT COUNT(*) FROM charging_sessions WHERE substr(started_at, 1, 10) = ?",
                (today_prefix,),
            ).fetchone()[0]
            active_sessions = conn.execute(
                "SELECT COUNT(*) FROM charging_sessions WHERE status = 'Active'"
            ).fetchone()[0]

            total_sessions = conn.execute("SELECT COUNT(*) FROM charging_sessions").fetchone()[0]
            total_energy = float(
                conn.execute("SELECT COALESCE(SUM(energy_kwh), 0) FROM charging_sessions").fetchone()[0]
            )
            total_revenue = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status = 'Succeeded'"
                ).fetchone()[0]
            )
            daily_revenue = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status = 'Succeeded' AND substr(paid_at, 1, 10) = ?",
                    (today_prefix,),
                ).fetchone()[0]
            )

            res_counts = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM reservations GROUP BY status"
            ).fetchall()
            res_map = {"Confirmed": 0, "Completed": 0, "Cancelled": 0, "Expired": 0}
            for r in res_counts:
                res_map[r["status"]] = r["cnt"]

            # Utilization rate = percentage of operational chargers with at least 1 session in last 7 days
            week_ago_iso = to_iso(now - timedelta(days=7))
            used_chargers_7d = conn.execute(
                "SELECT COUNT(DISTINCT charger_id) FROM charging_sessions WHERE started_at >= ?",
                (week_ago_iso,),
            ).fetchone()[0]
            utilization_rate = round(min(100.0, (used_chargers_7d / operational_chargers) * 100.0), 1) if total_chargers else 0.0

            return {
                "activeStations": active_stations,
                "totalChargers": total_chargers,
                "chargersByStatus": status_map,
                "flaggedChargers": flagged_chargers,
                "totalDrivers": total_drivers,
                "activeDrivers": active_drivers,
                "dailySessions": daily_sessions,
                "activeSessions": active_sessions,
                "totalSessions": total_sessions,
                "totalEnergyKWh": round(total_energy, 2),
                "totalRevenue": round(total_revenue, 2),
                "dailyRevenue": round(daily_revenue, 2),
                "occupancyRatePercent": occupancy_rate,
                "utilizationRatePercent": utilization_rate,
                "reservationsByStatus": res_map,
                "generatedAt": to_iso(now),
            }
        finally:
            conn.close()

    def get_utilization_analysis(self) -> Dict[str, Any]:
        """US-27 & US-34: Per-station and per-charger utilization & occupancy breakdown."""
        conn = self.db.connect()
        try:
            station_rows = conn.execute(
                """
                SELECT s.station_id, s.name, s.city,
                       COUNT(DISTINCT c.charger_id) AS total_chargers,
                       SUM(CASE WHEN c.status IN ('Occupied', 'Reserved') THEN 1 ELSE 0 END) AS busy_chargers,
                       SUM(CASE WHEN c.status = 'OutOfService' THEN 1 ELSE 0 END) AS out_of_service_chargers
                FROM charging_stations s
                LEFT JOIN chargers c ON c.station_id = s.station_id AND c.is_deleted = 0
                WHERE s.is_deleted = 0
                GROUP BY s.station_id
                ORDER BY s.name ASC
                """
            ).fetchall()

            stations = []
            for r in station_rows:
                sid = r["station_id"]
                metrics = conn.execute(
                    """
                    SELECT COUNT(cs.session_id) AS session_count,
                           COALESCE(SUM(cs.energy_kwh), 0) AS total_energy,
                           COALESCE(SUM(cs.total_cost), 0) AS total_revenue
                    FROM charging_sessions cs
                    JOIN chargers c ON c.charger_id = cs.charger_id
                    WHERE c.station_id = ?
                    """,
                    (sid,),
                ).fetchone()
                total_c = int(r["total_chargers"] or 0)
                oos_c = int(r["out_of_service_chargers"] or 0)
                busy_c = int(r["busy_chargers"] or 0)
                op_c = max(1, total_c - oos_c)
                occupancy = round((busy_c / op_c) * 100.0, 1) if total_c else 0.0
                # Session-weighted utilization proxy capped at 100%
                sess_cnt = int(metrics["session_count"] or 0)
                utilization = round(min(100.0, (sess_cnt / max(1, op_c * 3)) * 100.0), 1)
                stations.append(
                    {
                        "stationId": sid,
                        "stationName": r["name"],
                        "city": r["city"],
                        "totalChargers": total_c,
                        "busyChargers": busy_c,
                        "outOfServiceChargers": oos_c,
                        "sessionCount": sess_cnt,
                        "totalEnergyKWh": round(float(metrics["total_energy"]), 2),
                        "totalRevenue": round(float(metrics["total_revenue"]), 2),
                        "occupancyRatePercent": occupancy,
                        "utilizationRatePercent": utilization,
                    }
                )

            charger_rows = conn.execute(
                """
                SELECT c.charger_id, c.port_code, c.connector_type, c.charging_type, c.status,
                       s.name AS station_name,
                       COUNT(cs.session_id) AS session_count,
                       COALESCE(SUM(cs.energy_kwh), 0) AS total_energy,
                       COALESCE(SUM(cs.total_cost), 0) AS total_revenue
                FROM chargers c
                JOIN charging_stations s ON s.station_id = c.station_id
                LEFT JOIN charging_sessions cs ON cs.charger_id = c.charger_id
                WHERE c.is_deleted = 0 AND s.is_deleted = 0
                GROUP BY c.charger_id
                ORDER BY session_count DESC, c.port_code ASC
                """
            ).fetchall()

            chargers = [
                {
                    "chargerId": r["charger_id"],
                    "portCode": r["port_code"],
                    "stationName": r["station_name"],
                    "connectorType": r["connector_type"],
                    "chargingType": r["charging_type"],
                    "status": r["status"],
                    "sessionCount": int(r["session_count"]),
                    "totalEnergyKWh": round(float(r["total_energy"]), 2),
                    "totalRevenue": round(float(r["total_revenue"]), 2),
                    "utilizationRatePercent": round(min(100.0, (int(r["session_count"]) / 5.0) * 100.0), 1),
                }
                for r in charger_rows
            ]

            return {"stations": stations, "chargers": chargers}
        finally:
            conn.close()

    def get_reservation_trends(self, days: int = 14) -> List[Dict[str, Any]]:
        """US-28: Track reservation and cancellation trends day-by-day."""
        conn = self.db.connect()
        try:
            now = utc_now()
            start_day = (now - timedelta(days=days - 1)).date()
            buckets: Dict[str, Dict[str, Any]] = {}
            for i in range(days):
                d = (start_day + timedelta(days=i)).isoformat()
                buckets[d] = {
                    "date": d,
                    "total": 0,
                    "confirmed": 0,
                    "completed": 0,
                    "cancelled": 0,
                    "expired": 0,
                }

            since_iso = f"{start_day.isoformat()}T00:00:00Z"
            rows = conn.execute(
                """
                SELECT substr(created_at, 1, 10) AS day, status, COUNT(*) AS cnt
                FROM reservations
                WHERE created_at >= ?
                GROUP BY day, status
                """,
                (since_iso,),
            ).fetchall()

            for r in rows:
                day = r["day"]
                if day in buckets:
                    st = r["status"].lower()
                    buckets[day][st] = int(r["cnt"])
                    buckets[day]["total"] += int(r["cnt"])

            return list(buckets.values())
        finally:
            conn.close()

    def generate_period_report(self, period: str) -> Dict[str, Any]:
        """US-31 (daily), US-32 (weekly), US-33 (monthly) usage and revenue reports."""
        now = utc_now()
        days_map = {"daily": 1, "weekly": 7, "monthly": 30}
        days = days_map.get(period, 7)
        since_dt = now - timedelta(days=days)
        since_iso = to_iso(since_dt)

        conn = self.db.connect()
        try:
            summary_row = conn.execute(
                """
                SELECT COUNT(*) AS session_count,
                       COALESCE(SUM(energy_kwh), 0) AS total_energy,
                       COALESCE(SUM(total_cost), 0) AS billed_amount
                FROM charging_sessions
                WHERE started_at >= ?
                """,
                (since_iso,),
            ).fetchone()

            paid_revenue = float(
                conn.execute(
                    """
                    SELECT COALESCE(SUM(amount), 0)
                    FROM payments
                    WHERE status = 'Succeeded' AND created_at >= ?
                    """,
                    (since_iso,),
                ).fetchone()[0]
            )

            res_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS cnt
                FROM reservations
                WHERE created_at >= ?
                GROUP BY status
                """,
                (since_iso,),
            ).fetchall()
            res_summary = {"Confirmed": 0, "Completed": 0, "Cancelled": 0, "Expired": 0}
            for r in res_rows:
                res_summary[r["status"]] = int(r["cnt"])
            total_res = sum(res_summary.values())
            cancellation_rate = (
                round(((res_summary["Cancelled"] + res_summary["Expired"]) / total_res) * 100.0, 1)
                if total_res
                else 0.0
            )

            station_rows = conn.execute(
                """
                SELECT s.station_id, s.name AS station_name,
                       COUNT(cs.session_id) AS sessions,
                       COALESCE(SUM(cs.energy_kwh), 0) AS energy_kwh,
                       COALESCE(SUM(cs.total_cost), 0) AS revenue
                FROM charging_stations s
                LEFT JOIN chargers c ON c.station_id = s.station_id
                LEFT JOIN charging_sessions cs ON cs.charger_id = c.charger_id AND cs.started_at >= ?
                WHERE s.is_deleted = 0
                GROUP BY s.station_id
                ORDER BY revenue DESC, s.name ASC
                """,
                (since_iso,),
            ).fetchall()

            by_station = [
                {
                    "stationId": r["station_id"],
                    "stationName": r["station_name"],
                    "sessions": int(r["sessions"]),
                    "energyKWh": round(float(r["energy_kwh"]), 2),
                    "revenue": round(float(r["revenue"]), 2),
                }
                for r in station_rows
            ]

            return {
                "period": period,
                "daysCovered": days,
                "from": since_iso,
                "to": to_iso(now),
                "generatedAt": to_iso(now),
                "summary": {
                    "totalSessions": int(summary_row["session_count"]),
                    "totalEnergyKWh": round(float(summary_row["total_energy"]), 2),
                    "billedAmount": round(float(summary_row["billed_amount"]), 2),
                    "collectedRevenue": round(paid_revenue, 2),
                    "totalReservations": total_res,
                    "reservationsByStatus": res_summary,
                    "cancellationAndNoShowRatePercent": cancellation_rate,
                },
                "byStation": by_station,
            }
        finally:
            conn.close()
