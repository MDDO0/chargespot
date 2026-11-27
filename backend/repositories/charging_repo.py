"""Charging Session & Payment Repository (Figure 9, US-21..25)."""

import sqlite3
import uuid
from typing import Any, Dict, List, Optional

from backend.database import DatabaseManager
from backend.validators import ValidationError


class ChargingRepository:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    _SESSION_SELECT = """
        SELECT cs.*,
               r.booking_code, r.start_time AS reservation_start, r.end_time AS reservation_end,
               d.name AS driver_name,
               v.make AS vehicle_make, v.model AS vehicle_model, v.plate_number,
               v.battery_capacity_kwh, v.connector_type AS vehicle_connector_type,
               c.port_code, c.charging_type, c.power_kw,
               s.station_id, s.name AS station_name, s.address AS station_address
        FROM charging_sessions cs
        JOIN reservations r ON r.reservation_id = cs.reservation_id
        JOIN drivers d ON d.driver_id = cs.driver_id
        JOIN vehicles v ON v.vehicle_id = cs.vehicle_id
        JOIN chargers c ON c.charger_id = cs.charger_id
        JOIN charging_stations s ON s.station_id = c.station_id
    """

    @staticmethod
    def _payment_row(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "paymentId": row["payment_id"],
            "sessionId": row["session_id"],
            "driverId": row["driver_id"],
            "amount": float(row["amount"]),
            "status": row["status"],
            "gatewayReference": row["gateway_reference"],
            "confirmationCode": row["confirmation_code"],
            "failureReason": row["failure_reason"],
            "paidAt": row["paid_at"],
            "createdAt": row["created_at"],
        }

    def _hydrate_session(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
        p_rows = conn.execute(
            "SELECT * FROM payments WHERE session_id = ? ORDER BY created_at DESC",
            (row["session_id"],),
        ).fetchall()
        payments = [self._payment_row(p) for p in p_rows]
        succeeded_payment = next((p for p in payments if p["status"] == "Succeeded"), None)

        return {
            "sessionId": row["session_id"],
            "reservationId": row["reservation_id"],
            "bookingCode": row["booking_code"],
            "reservationStart": row["reservation_start"],
            "reservationEnd": row["reservation_end"],
            "driverId": row["driver_id"],
            "driverName": row["driver_name"],
            "vehicleId": row["vehicle_id"],
            "vehicleLabel": f"{row['vehicle_make']} {row['vehicle_model']}".strip() or row["plate_number"],
            "plateNumber": row["plate_number"],
            "batteryCapacityKWh": float(row["battery_capacity_kwh"]),
            "chargerId": row["charger_id"],
            "portCode": row["port_code"],
            "chargingType": row["charging_type"],
            "powerKw": float(row["power_kw"]),
            "stationId": row["station_id"],
            "stationName": row["station_name"],
            "stationAddress": row["station_address"],
            "startedAt": row["started_at"],
            "endedAt": row["ended_at"],
            "startSocPercent": float(row["start_soc_percent"]),
            "currentSocPercent": float(row["current_soc_percent"]),
            "targetEnergyKWh": float(row["target_energy_kwh"]),
            "energyKWh": float(row["energy_kwh"]),
            "appliedRatePerKWh": float(row["applied_rate_per_kwh"]),
            "totalCost": float(row["total_cost"]),
            "endReason": row["end_reason"],
            "status": row["status"],
            "isPaid": succeeded_payment is not None,
            "paymentConfirmation": succeeded_payment,
            "payments": payments,
        }

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                f"{self._SESSION_SELECT} WHERE cs.session_id = ?", (session_id,)
            ).fetchone()
            return self._hydrate_session(conn, row) if row else None
        finally:
            conn.close()

    def get_active_session_for_driver(self, driver_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                f"{self._SESSION_SELECT} WHERE cs.driver_id = ? AND cs.status = 'Active' ORDER BY cs.started_at DESC LIMIT 1",
                (driver_id,),
            ).fetchone()
            return self._hydrate_session(conn, row) if row else None
        finally:
            conn.close()

    def get_active_session_for_charger(self, charger_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                f"{self._SESSION_SELECT} WHERE cs.charger_id = ? AND cs.status = 'Active' LIMIT 1",
                (charger_id,),
            ).fetchone()
            return self._hydrate_session(conn, row) if row else None
        finally:
            conn.close()

    def list_active_sessions(self) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                f"{self._SESSION_SELECT} WHERE cs.status = 'Active' ORDER BY cs.started_at ASC"
            ).fetchall()
            return [self._hydrate_session(conn, r) for r in rows]
        finally:
            conn.close()

    def list_sessions_for_driver(self, driver_id: str) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                f"{self._SESSION_SELECT} WHERE cs.driver_id = ? ORDER BY cs.started_at DESC",
                (driver_id,),
            ).fetchall()
            return [self._hydrate_session(conn, r) for r in rows]
        finally:
            conn.close()

    def start_session_atomic(self, reservation_id: str, driver_id: str, now_iso: str) -> Dict[str, Any]:
        """US-21: Check in to start charging session, freezing applied_rate_per_kwh from charger."""
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            res = conn.execute(
                "SELECT * FROM reservations WHERE reservation_id = ? AND driver_id = ?",
                (reservation_id, driver_id),
            ).fetchone()
            if not res:
                conn.rollback()
                raise ValidationError("الحجز غير موجود أو لا ينتمي لحسابك", 404)
            if res["status"] != "Confirmed":
                conn.rollback()
                raise ValidationError(f"لا يمكن بدء الشحن لأن حالة الحجز هي ({res['status']})", 400)

            existing = conn.execute(
                "SELECT session_id FROM charging_sessions WHERE reservation_id = ?", (reservation_id,)
            ).fetchone()
            if existing:
                conn.rollback()
                raise ValidationError("تم بدء جلسة الشحن لهذا الحجز مسبقاً", 409)

            charger = conn.execute("SELECT * FROM chargers WHERE charger_id = ?", (res["charger_id"],)).fetchone()
            if not charger or charger["status"] == "OutOfService" or charger["is_flagged"] == 1:
                conn.rollback()
                raise ValidationError("الشاحن خارج الخدمة حالياً", 409)
            if charger["status"] == "Occupied":
                conn.rollback()
                raise ValidationError("الشاحن مشغول حالياً بجلسة أخرى", 409)

            vehicle = conn.execute("SELECT * FROM vehicles WHERE vehicle_id = ?", (res["vehicle_id"],)).fetchone()
            start_soc = float(vehicle["current_soc_percent"])
            if start_soc >= 95.0:
                start_soc = 35.0  # Allow full demo charging cycle if vehicle was previously full
            battery_kwh = float(vehicle["battery_capacity_kwh"])
            target_energy = round(max(5.0, battery_kwh * ((100.0 - start_soc) / 100.0)), 2)

            session_id = f"ses-{uuid.uuid4().hex[:12]}"
            applied_rate = float(charger["price_per_kwh"])

            conn.execute(
                """
                INSERT INTO charging_sessions (
                    session_id, reservation_id, driver_id, charger_id, vehicle_id,
                    started_at, ended_at, start_soc_percent, current_soc_percent,
                    target_energy_kwh, energy_kwh, applied_rate_per_kwh, total_cost,
                    end_reason, status
                ) VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?, ?, 0.0, ?, 0.0, NULL, 'Active')
                """,
                (
                    session_id,
                    reservation_id,
                    driver_id,
                    res["charger_id"],
                    res["vehicle_id"],
                    now_iso,
                    start_soc,
                    start_soc,
                    target_energy,
                    applied_rate,
                ),
            )
            conn.execute(
                "UPDATE chargers SET status = 'Occupied', last_iot_heartbeat = ?, updated_at = ? WHERE charger_id = ?",
                (now_iso, now_iso, res["charger_id"]),
            )
            conn.commit()
            return self.get_session(session_id)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def add_energy_and_maybe_end(
        self,
        session_id: str,
        energy_delta_kwh: float,
        now_iso: str,
        force_end_reason: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Updates session energy, recalculates cost using frozen applied_rate_per_kwh, and ends if full/ended."""
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            sess = conn.execute(
                """
                SELECT cs.*, v.battery_capacity_kwh, r.end_time AS reservation_end
                FROM charging_sessions cs
                JOIN vehicles v ON v.vehicle_id = cs.vehicle_id
                JOIN reservations r ON r.reservation_id = cs.reservation_id
                WHERE cs.session_id = ?
                """,
                (session_id,),
            ).fetchone()
            if not sess or sess["status"] != "Active":
                conn.rollback()
                return None

            new_energy = round(float(sess["energy_kwh"]) + max(0.0, float(energy_delta_kwh)), 3)
            target_energy = float(sess["target_energy_kwh"])
            end_reason = force_end_reason

            if new_energy >= target_energy:
                new_energy = round(target_energy, 3)
                if not end_reason:
                    end_reason = "AUTO_BATTERY_FULL"

            if not end_reason and now_iso >= sess["reservation_end"]:
                end_reason = "AUTO_END_TIME_REACHED"

            battery_kwh = float(sess["battery_capacity_kwh"])
            new_soc = min(100.0, round(float(sess["start_soc_percent"]) + (new_energy / battery_kwh) * 100.0, 1))
            total_cost = round(new_energy * float(sess["applied_rate_per_kwh"]), 2)

            if end_reason:
                conn.execute(
                    """
                    UPDATE charging_sessions
                    SET energy_kwh = ?, current_soc_percent = ?, total_cost = ?,
                        ended_at = ?, end_reason = ?, status = 'Completed'
                    WHERE session_id = ?
                    """,
                    (new_energy, new_soc, total_cost, now_iso, end_reason, session_id),
                )
                conn.execute(
                    "UPDATE reservations SET status = 'Completed', updated_at = ? WHERE reservation_id = ?",
                    (now_iso, sess["reservation_id"]),
                )
                conn.execute(
                    "UPDATE vehicles SET current_soc_percent = ?, updated_at = ? WHERE vehicle_id = ?",
                    (new_soc, now_iso, sess["vehicle_id"]),
                )
                # Release charger back to Reserved (if another booking exists) or Available
                other_confirmed = conn.execute(
                    "SELECT COUNT(*) FROM reservations WHERE charger_id = ? AND status = 'Confirmed'",
                    (sess["charger_id"],),
                ).fetchone()[0]
                next_status = "Reserved" if other_confirmed > 0 else "Available"
                conn.execute(
                    """
                    UPDATE chargers
                    SET status = CASE WHEN is_flagged = 1 OR status = 'OutOfService' THEN status ELSE ? END,
                        last_iot_heartbeat = ?, updated_at = ?
                    WHERE charger_id = ?
                    """,
                    (next_status, now_iso, now_iso, sess["charger_id"]),
                )
            else:
                conn.execute(
                    """
                    UPDATE charging_sessions
                    SET energy_kwh = ?, current_soc_percent = ?, total_cost = ?
                    WHERE session_id = ?
                    """,
                    (new_energy, new_soc, total_cost, session_id),
                )
                conn.execute(
                    "UPDATE chargers SET last_iot_heartbeat = ?, updated_at = ? WHERE charger_id = ?",
                    (now_iso, now_iso, sess["charger_id"]),
                )

            conn.commit()
            return self.get_session(session_id)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def record_payment_attempt(
        self,
        session_id: str,
        driver_id: str,
        amount: float,
        status: str,
        payment_token_used: Optional[str],
        gateway_reference: Optional[str],
        confirmation_code: Optional[str],
        failure_reason: Optional[str],
        now_iso: str,
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            already_paid = conn.execute(
                "SELECT payment_id FROM payments WHERE session_id = ? AND status = 'Succeeded'",
                (session_id,),
            ).fetchone()
            if already_paid:
                conn.rollback()
                raise ValidationError("تم سداد هذه الجلسة بنجاح مسبقاً", 409)

            payment_id = f"pay-{uuid.uuid4().hex[:12]}"
            paid_at = now_iso if status == "Succeeded" else None
            conn.execute(
                """
                INSERT INTO payments (
                    payment_id, session_id, driver_id, amount, status,
                    payment_token_used, gateway_reference, confirmation_code,
                    failure_reason, paid_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payment_id,
                    session_id,
                    driver_id,
                    round(amount, 2),
                    status,
                    payment_token_used,
                    gateway_reference,
                    confirmation_code,
                    failure_reason,
                    paid_at,
                    now_iso,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM payments WHERE payment_id = ?", (payment_id,)).fetchone()
            return self._payment_row(row)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def log_iot_event(
        self,
        charger_id: str,
        reported_status: str,
        energy_delta_kwh: float,
        power_kw: Optional[float],
        sensor_fault: Optional[str],
        now_iso: str,
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            event_id = f"iot-{uuid.uuid4().hex[:12]}"
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO iot_events (
                    event_id, charger_id, reported_status, energy_delta_kwh, power_kw, sensor_fault, received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, charger_id, reported_status, energy_delta_kwh, power_kw, sensor_fault, now_iso),
            )
            conn.commit()
            return {
                "eventId": event_id,
                "chargerId": charger_id,
                "reportedStatus": reported_status,
                "energyDeltaKWh": energy_delta_kwh,
                "powerKw": power_kw,
                "sensorFault": sensor_fault,
                "receivedAt": now_iso,
            }
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def list_recent_iot_events(self, limit: int = 30) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """
                SELECT e.*, c.port_code, s.name AS station_name
                FROM iot_events e
                JOIN chargers c ON c.charger_id = e.charger_id
                JOIN charging_stations s ON s.station_id = c.station_id
                ORDER BY e.received_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [
                {
                    "eventId": r["event_id"],
                    "chargerId": r["charger_id"],
                    "portCode": r["port_code"],
                    "stationName": r["station_name"],
                    "reportedStatus": r["reported_status"],
                    "energyDeltaKWh": float(r["energy_delta_kwh"]),
                    "powerKw": float(r["power_kw"]) if r["power_kw"] is not None else None,
                    "sensorFault": r["sensor_fault"],
                    "receivedAt": r["received_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()
