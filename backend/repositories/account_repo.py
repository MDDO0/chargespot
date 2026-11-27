"""Account Repository — Drivers, Vehicles, SystemAdmins (US-01..06, US-29)."""

import sqlite3
from typing import Any, Dict, List, Optional

from backend.database import DatabaseManager


class AccountRepository:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    @staticmethod
    def _driver_row_to_dict(row: sqlite3.Row, include_hash: bool = False) -> Dict[str, Any]:
        data = {
            "driverId": row["driver_id"],
            "name": row["name"],
            "email": row["email"],
            "phone": row["phone"],
            "accountStatus": row["account_status"],
            "savedPaymentMethod": (
                {
                    "token": row["saved_payment_token"],
                    "brand": row["payment_card_brand"],
                    "last4": row["payment_card_last4"],
                    "expiry": row["payment_card_expiry"],
                }
                if row["saved_payment_token"]
                else None
            ),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }
        if include_hash:
            data["passwordHash"] = row["password_hash"]
        return data

    @staticmethod
    def _vehicle_row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "vehicleId": row["vehicle_id"],
            "driverId": row["driver_id"],
            "make": row["make"],
            "model": row["model"],
            "plateNumber": row["plate_number"],
            "connectorType": row["connector_type"],
            "batteryCapacityKWh": row["battery_capacity_kwh"],
            "currentSocPercent": row["current_soc_percent"],
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    def get_driver_by_email(self, email: str, include_hash: bool = False) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM drivers WHERE lower(email) = lower(?)", (email,)).fetchone()
            return self._driver_row_to_dict(row, include_hash) if row else None
        finally:
            conn.close()

    def get_driver_by_id(self, driver_id: str, include_hash: bool = False) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
            return self._driver_row_to_dict(row, include_hash) if row else None
        finally:
            conn.close()

    def get_admin_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM system_admins WHERE lower(email) = lower(?)", (email,)).fetchone()
            if not row:
                return None
            return {
                "adminId": row["admin_id"],
                "name": row["name"],
                "email": row["email"],
                "passwordHash": row["password_hash"],
                "createdAt": row["created_at"],
            }
        finally:
            conn.close()

    def create_driver(
        self, driver_id: str, name: str, email: str, phone: Optional[str], password_hash: str, now_iso: str
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO drivers (
                    driver_id, name, email, phone, password_hash,
                    account_status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'Active', ?, ?)
                """,
                (driver_id, name, email, phone, password_hash, now_iso, now_iso),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
            return self._driver_row_to_dict(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_driver_profile(
        self, driver_id: str, name: str, phone: Optional[str], now_iso: str
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                "UPDATE drivers SET name = ?, phone = ?, updated_at = ? WHERE driver_id = ?",
                (name, phone, now_iso, driver_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
            return self._driver_row_to_dict(row) if row else None
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_saved_payment_method(
        self,
        driver_id: str,
        token: Optional[str],
        brand: Optional[str],
        last4: Optional[str],
        expiry: Optional[str],
        now_iso: str,
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                UPDATE drivers
                SET saved_payment_token = ?, payment_card_brand = ?,
                    payment_card_last4 = ?, payment_card_expiry = ?, updated_at = ?
                WHERE driver_id = ?
                """,
                (token, brand, last4, expiry, now_iso, driver_id),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
            return self._driver_row_to_dict(row) if row else None
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_vehicles_by_driver(self, driver_id: str) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                "SELECT * FROM vehicles WHERE driver_id = ? ORDER BY created_at DESC", (driver_id,)
            ).fetchall()
            return [self._vehicle_row_to_dict(r) for r in rows]
        finally:
            conn.close()

    def get_vehicle(self, vehicle_id: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
            return self._vehicle_row_to_dict(row) if row else None
        finally:
            conn.close()

    def create_vehicle(
        self,
        vehicle_id: str,
        driver_id: str,
        make: str,
        model: str,
        plate_number: str,
        connector_type: str,
        battery_capacity_kwh: float,
        current_soc_percent: float,
        now_iso: str,
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO vehicles (
                    vehicle_id, driver_id, make, model, plate_number,
                    connector_type, battery_capacity_kwh, current_soc_percent,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    vehicle_id,
                    driver_id,
                    make,
                    model,
                    plate_number,
                    connector_type,
                    battery_capacity_kwh,
                    current_soc_percent,
                    now_iso,
                    now_iso,
                ),
            )
            conn.commit()
            row = conn.execute("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
            return self._vehicle_row_to_dict(row)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_vehicle(
        self,
        vehicle_id: str,
        driver_id: str,
        make: str,
        model: str,
        plate_number: str,
        connector_type: str,
        battery_capacity_kwh: float,
        current_soc_percent: float,
        now_iso: str,
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cur = conn.execute(
                """
                UPDATE vehicles
                SET make = ?, model = ?, plate_number = ?, connector_type = ?,
                    battery_capacity_kwh = ?, current_soc_percent = ?, updated_at = ?
                WHERE vehicle_id = ? AND driver_id = ?
                """,
                (
                    make,
                    model,
                    plate_number,
                    connector_type,
                    battery_capacity_kwh,
                    current_soc_percent,
                    now_iso,
                    vehicle_id,
                    driver_id,
                ),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM vehicles WHERE vehicle_id = ?", (vehicle_id,)).fetchone()
            return self._vehicle_row_to_dict(row) if row else None
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def delete_vehicle(self, vehicle_id: str, driver_id: str) -> bool:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            active_res = conn.execute(
                "SELECT COUNT(*) FROM reservations WHERE vehicle_id = ? AND status = 'Confirmed'",
                (vehicle_id,),
            ).fetchone()[0]
            if active_res > 0:
                conn.rollback()
                raise ValueError("لا يمكن حذف مركبة مرتبطة بحجز نشط حالياً")
            # Check if referenced by historical reservations
            any_res = conn.execute(
                "SELECT COUNT(*) FROM reservations WHERE vehicle_id = ?", (vehicle_id,)
            ).fetchone()[0]
            if any_res > 0:
                conn.rollback()
                raise ValueError("لا يمكن حذف مركبة لها سجل حجوزات محفوظ للحفاظ على سلامة السجلات")
            cur = conn.execute(
                "DELETE FROM vehicles WHERE vehicle_id = ? AND driver_id = ?", (vehicle_id, driver_id)
            )
            conn.commit()
            return cur.rowcount > 0
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # --- US-29 & US-39: Admin driver listing with search & pagination ---
    def list_drivers_paginated(self, query: str = "", status: str = "", page: int = 1, page_size: int = 20) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            where_clauses = []
            params: List[Any] = []
            if query:
                where_clauses.append("(lower(d.name) LIKE lower(?) OR lower(d.email) LIKE lower(?) OR d.phone LIKE ?)")
                like = f"%{query}%"
                params.extend([like, like, like])
            if status in ("Active", "Suspended"):
                where_clauses.append("d.account_status = ?")
                params.append(status)

            where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
            total = conn.execute(f"SELECT COUNT(*) FROM drivers d {where_sql}", params).fetchone()[0]

            offset = (max(1, page) - 1) * page_size
            rows = conn.execute(
                f"""
                SELECT d.*,
                       (SELECT COUNT(*) FROM vehicles v WHERE v.driver_id = d.driver_id) AS vehicle_count,
                       (SELECT COUNT(*) FROM reservations r WHERE r.driver_id = d.driver_id) AS reservation_count,
                       (SELECT COALESCE(SUM(cs.total_cost), 0) FROM charging_sessions cs WHERE cs.driver_id = d.driver_id) AS total_spent
                FROM drivers d
                {where_sql}
                ORDER BY d.created_at DESC
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, offset],
            ).fetchall()

            items = []
            for r in rows:
                d = self._driver_row_to_dict(r)
                d["vehicleCount"] = r["vehicle_count"]
                d["reservationCount"] = r["reservation_count"]
                d["totalSpent"] = round(float(r["total_spent"]), 2)
                items.append(d)

            return {
                "items": items,
                "total": total,
                "page": page,
                "pageSize": page_size,
            }
        finally:
            conn.close()

    def set_driver_status(self, driver_id: str, account_status: str, now_iso: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cur = conn.execute(
                "UPDATE drivers SET account_status = ?, updated_at = ? WHERE driver_id = ?",
                (account_status, now_iso, driver_id),
            )
            conn.commit()
            if cur.rowcount == 0:
                return None
            row = conn.execute("SELECT * FROM drivers WHERE driver_id = ?", (driver_id,)).fetchone()
            return self._driver_row_to_dict(row) if row else None
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
