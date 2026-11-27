"""Reservation Repository — atomic conflict-checked bookings & expiry (Figure 8, 10, US-16..20)."""

import sqlite3
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend import config
from backend.database import DatabaseManager
from backend.validators import ValidationError, parse_iso_datetime, to_iso


class ReservationRepository:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "reservationId": row["reservation_id"],
            "bookingCode": row["booking_code"],
            "driverId": row["driver_id"],
            "driverName": row["driver_name"],
            "vehicleId": row["vehicle_id"],
            "vehicleLabel": f"{row['vehicle_make']} {row['vehicle_model']}".strip() or row["plate_number"],
            "plateNumber": row["plate_number"],
            "vehicleConnectorType": row["vehicle_connector_type"],
            "chargerId": row["charger_id"],
            "portCode": row["port_code"],
            "connectorType": row["charger_connector_type"],
            "chargingType": row["charging_type"],
            "powerKw": float(row["power_kw"]),
            "pricePerKWh": float(row["price_per_kwh"]),
            "stationId": row["station_id"],
            "stationName": row["station_name"],
            "stationAddress": row["station_address"],
            "startTime": row["start_time"],
            "endTime": row["end_time"],
            "checkinDeadline": row["checkin_deadline"],
            "status": row["status"],
            "sessionId": row["session_id"],
            "sessionStatus": row["session_status"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    _BASE_SELECT = """
        SELECT r.*,
               d.name AS driver_name,
               v.make AS vehicle_make, v.model AS vehicle_model,
               v.plate_number, v.connector_type AS vehicle_connector_type,
               c.port_code, c.connector_type AS charger_connector_type,
               c.charging_type, c.power_kw, c.price_per_kwh,
               s.station_id, s.name AS station_name, s.address AS station_address,
               cs.session_id, cs.status AS session_status
        FROM reservations r
        JOIN drivers d ON d.driver_id = r.driver_id
        JOIN vehicles v ON v.vehicle_id = r.vehicle_id
        JOIN chargers c ON c.charger_id = r.charger_id
        JOIN charging_stations s ON s.station_id = c.station_id
        LEFT JOIN charging_sessions cs ON cs.reservation_id = r.reservation_id
    """

    def get_reservation(self, reservation_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                f"{self._BASE_SELECT} WHERE r.reservation_id = ?", (reservation_id,)
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            conn.close()

    def get_by_booking_code(self, booking_code: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                f"{self._BASE_SELECT} WHERE lower(r.booking_code) = lower(?)", (booking_code.strip(),)
            ).fetchone()
            return self._row_to_dict(row) if row else None
        finally:
            conn.close()

    def list_for_charger(self, charger_id: str, statuses: tuple = ("Confirmed",)) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            placeholders = ",".join("?" for _ in statuses)
            rows = conn.execute(
                f"{self._BASE_SELECT} WHERE r.charger_id = ? AND r.status IN ({placeholders}) ORDER BY r.start_time ASC",
                [charger_id, *statuses],
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def list_for_driver(self, driver_id: str) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                f"{self._BASE_SELECT} WHERE r.driver_id = ? ORDER BY r.created_at DESC",
                (driver_id,),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def list_all(self, status: str = "", page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            clauses = []
            params: List[Any] = []
            if status in config.VALID_RESERVATION_STATUSES:
                clauses.append("r.status = ?")
                params.append(status)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            total = conn.execute(f"SELECT COUNT(*) FROM reservations r {where_sql}", params).fetchone()[0]
            offset = (max(1, page) - 1) * page_size
            rows = conn.execute(
                f"{self._BASE_SELECT} {where_sql} ORDER BY r.created_at DESC LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()
            return {
                "items": [self._row_to_dict(r) for r in rows],
                "total": total,
                "page": page,
                "pageSize": page_size,
            }
        finally:
            conn.close()

    def create_atomic_reservation(
        self,
        driver_id: str,
        vehicle_id: str,
        charger_id: str,
        start_dt: datetime,
        end_dt: datetime,
        now_dt: datetime,
    ) -> Dict[str, Any]:
        """
        Single protected database transaction (Figure 8 & Figure 10):
        1. Validate vehicle ownership
        2. Validate charger exists & is not OutOfService
        3. Validate Vehicle.connectorType == Charger.connectorType
        4. Re-check overlapping active bookings for this charger
        5. Save reservation and hold charger slot together
        """
        start_iso = to_iso(start_dt)
        end_iso = to_iso(end_dt)
        deadline_iso = to_iso(start_dt + timedelta(minutes=config.CHECKIN_GRACE_PERIOD_MINUTES))
        now_iso = to_iso(now_dt)

        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")

            driver = conn.execute(
                "SELECT account_status FROM drivers WHERE driver_id = ?", (driver_id,)
            ).fetchone()
            if not driver or driver["account_status"] != "Active":
                conn.rollback()
                raise ValidationError("حساب السائق غير نشط أو موقوف", 403)

            vehicle = conn.execute(
                "SELECT * FROM vehicles WHERE vehicle_id = ? AND driver_id = ?",
                (vehicle_id, driver_id),
            ).fetchone()
            if not vehicle:
                conn.rollback()
                raise ValidationError("المركبة المختارة غير موجودة أو لا تنتمي لحسابك", 400)

            charger = conn.execute(
                "SELECT * FROM chargers WHERE charger_id = ? AND is_deleted = 0",
                (charger_id,),
            ).fetchone()
            if not charger:
                conn.rollback()
                raise ValidationError("الشاحن المطلوب غير موجود", 404)
            if charger["status"] == "OutOfService" or charger["is_flagged"] == 1:
                conn.rollback()
                raise ValidationError("الشاحن خارج الخدمة حالياً ولا يمكن حجزه", 409)

            if vehicle["connector_type"] != charger["connector_type"]:
                conn.rollback()
                raise ValidationError(
                    f"مقبض السيارة ({vehicle['connector_type']}) غير متوافق مع مقبض الشاحن ({charger['connector_type']})",
                    400,
                )

            # Check overlapping confirmed reservations for the same charger
            overlap = conn.execute(
                """
                SELECT reservation_id, booking_code, start_time, end_time
                FROM reservations
                WHERE charger_id = ?
                  AND status = 'Confirmed'
                  AND start_time < ?
                  AND end_time > ?
                LIMIT 1
                """,
                (charger_id, end_iso, start_iso),
            ).fetchone()
            if overlap:
                conn.rollback()
                raise ValidationError(
                    "الفترة الزمنية المختارة محجوزة مسبقاً على هذا الشاحن — يرجى اختيار وقت أو شاحن آخر",
                    409,
                )

            res_id = f"res-{uuid.uuid4().hex[:12]}"
            booking_code = f"CS-{now_dt.year}-{uuid.uuid4().hex[:6].upper()}"
            conn.execute(
                """
                INSERT INTO reservations (
                    reservation_id, booking_code, driver_id, vehicle_id, charger_id,
                    start_time, end_time, checkin_deadline, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Confirmed', ?, ?)
                """,
                (res_id, booking_code, driver_id, vehicle_id, charger_id, start_iso, end_iso, deadline_iso, now_iso, now_iso),
            )

            # US-17: Automatically hold charger if it is currently Available
            if charger["status"] == "Available":
                conn.execute(
                    "UPDATE chargers SET status = 'Reserved', updated_at = ? WHERE charger_id = ?",
                    (now_iso, charger_id),
                )

            conn.commit()
            return self.get_reservation(res_id)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def modify_atomic_reservation(
        self,
        reservation_id: str,
        driver_id: str,
        new_start_dt: datetime,
        new_end_dt: datetime,
        new_vehicle_id: Optional[str],
        now_dt: datetime,
    ) -> Dict[str, Any]:
        """US-19: Modify an existing confirmed reservation with full overlap & compatibility re-check."""
        start_iso = to_iso(new_start_dt)
        end_iso = to_iso(new_end_dt)
        deadline_iso = to_iso(new_start_dt + timedelta(minutes=config.CHECKIN_GRACE_PERIOD_MINUTES))
        now_iso = to_iso(now_dt)

        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            res = conn.execute(
                "SELECT * FROM reservations WHERE reservation_id = ? AND driver_id = ?",
                (reservation_id, driver_id),
            ).fetchone()
            if not res:
                conn.rollback()
                raise ValidationError("الحجز غير موجود", 404)
            if res["status"] != "Confirmed":
                conn.rollback()
                raise ValidationError("يمكن تعديل الحجوزات المؤكدة فقط", 400)

            has_session = conn.execute(
                "SELECT session_id FROM charging_sessions WHERE reservation_id = ?", (reservation_id,)
            ).fetchone()
            if has_session:
                conn.rollback()
                raise ValidationError("لا يمكن تعديل الحجز بعد بدء جلسة الشحن", 400)

            target_vehicle_id = new_vehicle_id or res["vehicle_id"]
            vehicle = conn.execute(
                "SELECT * FROM vehicles WHERE vehicle_id = ? AND driver_id = ?",
                (target_vehicle_id, driver_id),
            ).fetchone()
            charger = conn.execute(
                "SELECT * FROM chargers WHERE charger_id = ?", (res["charger_id"],)
            ).fetchone()
            if not vehicle or vehicle["connector_type"] != charger["connector_type"]:
                conn.rollback()
                raise ValidationError("المركبة غير متوافقة مع مقبض هذا الشاحن", 400)

            overlap = conn.execute(
                """
                SELECT reservation_id FROM reservations
                WHERE charger_id = ?
                  AND reservation_id != ?
                  AND status = 'Confirmed'
                  AND start_time < ?
                  AND end_time > ?
                LIMIT 1
                """,
                (res["charger_id"], reservation_id, end_iso, start_iso),
            ).fetchone()
            if overlap:
                conn.rollback()
                raise ValidationError("الوقت الجديد يتعارض مع حجز آخر على نفس الشاحن", 409)

            conn.execute(
                """
                UPDATE reservations
                SET vehicle_id = ?, start_time = ?, end_time = ?, checkin_deadline = ?, updated_at = ?
                WHERE reservation_id = ?
                """,
                (target_vehicle_id, start_iso, end_iso, deadline_iso, now_iso, reservation_id),
            )
            conn.commit()
            return self.get_reservation(reservation_id)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def cancel_reservation(
        self, reservation_id: str, actor_id: str, actor_role: str, now_iso: str, new_status: str = "Cancelled"
    ) -> Dict[str, Any]:
        """US-20 / US-18: Cancel or release reservation and free charger if no other active booking/session."""
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            res = conn.execute(
                "SELECT * FROM reservations WHERE reservation_id = ?", (reservation_id,)
            ).fetchone()
            if not res:
                conn.rollback()
                raise ValidationError("الحجز غير موجود", 404)
            if actor_role == "DRIVER" and res["driver_id"] != actor_id:
                conn.rollback()
                raise ValidationError("لا تملك صلاحية تعديل هذا الحجز", 403)
            if res["status"] != "Confirmed":
                conn.rollback()
                raise ValidationError("هذا الحجز ليس في حالة مؤكد حالياً", 400)

            has_session = conn.execute(
                "SELECT session_id FROM charging_sessions WHERE reservation_id = ?", (reservation_id,)
            ).fetchone()
            if has_session:
                conn.rollback()
                raise ValidationError("لا يمكن إلغاء حجز بدأت جلسة الشحن الخاصة به بالفعل", 400)

            conn.execute(
                "UPDATE reservations SET status = ?, updated_at = ? WHERE reservation_id = ?",
                (new_status, now_iso, reservation_id),
            )
            self._refresh_charger_hold_status(conn, res["charger_id"], now_iso)
            conn.commit()
            return self.get_reservation(reservation_id)
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def expire_no_shows(self, now_dt: datetime) -> List[Dict[str, Any]]:
        """
        US-18 & Section 4.1 Scheduled work:
        Expires Confirmed reservations whose checkin_deadline has passed AND have no ChargingSession started.
        """
        now_iso = to_iso(now_dt)
        expired_ids: List[str] = []
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            rows = conn.execute(
                """
                SELECT r.reservation_id, r.charger_id
                FROM reservations r
                LEFT JOIN charging_sessions cs ON cs.reservation_id = r.reservation_id
                WHERE r.status = 'Confirmed'
                  AND r.checkin_deadline <= ?
                  AND cs.session_id IS NULL
                """,
                (now_iso,),
            ).fetchall()

            for row in rows:
                conn.execute(
                    "UPDATE reservations SET status = 'Expired', updated_at = ? WHERE reservation_id = ?",
                    (now_iso, row["reservation_id"]),
                )
                self._refresh_charger_hold_status(conn, row["charger_id"], now_iso)
                expired_ids.append(row["reservation_id"])

            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

        return [self.get_reservation(rid) for rid in expired_ids if rid]

    @staticmethod
    def _refresh_charger_hold_status(conn: sqlite3.Connection, charger_id: str, now_iso: str) -> None:
        charger = conn.execute("SELECT status, is_flagged FROM chargers WHERE charger_id = ?", (charger_id,)).fetchone()
        if not charger or charger["status"] in ("OutOfService", "Occupied") or charger["is_flagged"] == 1:
            return
        other_confirmed = conn.execute(
            "SELECT COUNT(*) FROM reservations WHERE charger_id = ? AND status = 'Confirmed'",
            (charger_id,),
        ).fetchone()[0]
        next_status = "Reserved" if other_confirmed > 0 else "Available"
        conn.execute(
            "UPDATE chargers SET status = ?, updated_at = ? WHERE charger_id = ?",
            (next_status, now_iso, charger_id),
        )
