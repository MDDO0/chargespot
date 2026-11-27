"""Station & Charger Repository — CRUD, status, flagging, and historical audit records (US-07..15, US-30)."""

import json
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

from backend.database import DatabaseManager


class StationRepository:
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager

    @staticmethod
    def _station_row(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "stationId": row["station_id"],
            "name": row["name"],
            "address": row["address"],
            "city": row["city"],
            "latitude": float(row["latitude"]),
            "longitude": float(row["longitude"]),
            "operatingHours": row["operating_hours"],
            "isDeleted": bool(row["is_deleted"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _charger_row(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "chargerId": row["charger_id"],
            "stationId": row["station_id"],
            "portCode": row["port_code"],
            "connectorType": row["connector_type"],
            "chargingType": row["charging_type"],
            "powerKw": float(row["power_kw"]),
            "pricePerKWh": float(row["price_per_kwh"]),
            "status": row["status"],
            "isFlagged": bool(row["is_flagged"]),
            "flagReason": row["flag_reason"],
            "lastIotHeartbeat": row["last_iot_heartbeat"],
            "isDeleted": bool(row["is_deleted"]),
            "createdAt": row["created_at"],
            "updatedAt": row["updated_at"],
        }

    @staticmethod
    def _log_history(
        conn: sqlite3.Connection,
        entity_type: str,
        entity_id: str,
        action: str,
        actor_id: Optional[str],
        actor_role: str,
        details: Dict[str, Any],
        now_iso: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO station_charger_history (
                history_id, entity_type, entity_id, action, actor_id, actor_role, details_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"hist-{uuid.uuid4().hex[:12]}",
                entity_type,
                entity_id,
                action,
                actor_id,
                actor_role,
                json.dumps(details, ensure_ascii=False),
                now_iso,
            ),
        )

    def list_stations(self, include_deleted: bool = False, query: str = "", page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            clauses = []
            params: List[Any] = []
            if not include_deleted:
                clauses.append("is_deleted = 0")
            if query:
                clauses.append("(lower(name) LIKE lower(?) OR lower(address) LIKE lower(?) OR lower(city) LIKE lower(?))")
                like = f"%{query}%"
                params.extend([like, like, like])
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            total = conn.execute(f"SELECT COUNT(*) FROM charging_stations {where_sql}", params).fetchone()[0]
            offset = (max(1, page) - 1) * page_size
            rows = conn.execute(
                f"SELECT * FROM charging_stations {where_sql} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*params, page_size, offset],
            ).fetchall()

            stations = []
            for r in rows:
                st = self._station_row(r)
                charger_clause = "" if include_deleted else "AND is_deleted = 0"
                c_rows = conn.execute(
                    f"SELECT * FROM chargers WHERE station_id = ? {charger_clause} ORDER BY port_code ASC",
                    (st["stationId"],),
                ).fetchall()
                st["chargers"] = [self._charger_row(c) for c in c_rows]
                stations.append(st)

            return {"items": stations, "total": total, "page": page, "pageSize": page_size}
        finally:
            conn.close()

    def get_station(self, station_id: str, include_deleted: bool = False) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            clause = "" if include_deleted else "AND is_deleted = 0"
            row = conn.execute(
                f"SELECT * FROM charging_stations WHERE station_id = ? {clause}", (station_id,)
            ).fetchone()
            if not row:
                return None
            st = self._station_row(row)
            c_rows = conn.execute(
                f"SELECT * FROM chargers WHERE station_id = ? {clause} ORDER BY port_code ASC",
                (station_id,),
            ).fetchall()
            st["chargers"] = [self._charger_row(c) for c in c_rows]
            return st
        finally:
            conn.close()

    def create_station(
        self,
        station_id: str,
        name: str,
        address: str,
        city: str,
        latitude: float,
        longitude: float,
        operating_hours: str,
        actor_id: str,
        now_iso: str,
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            conn.execute(
                """
                INSERT INTO charging_stations (
                    station_id, name, address, city, latitude, longitude,
                    operating_hours, is_deleted, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (station_id, name, address, city, latitude, longitude, operating_hours, now_iso, now_iso),
            )
            self._log_history(
                conn,
                "STATION",
                station_id,
                "CREATED",
                actor_id,
                "ADMIN",
                {"name": name, "address": address, "city": city, "latitude": latitude, "longitude": longitude},
                now_iso,
            )
            conn.commit()
            return self.get_station(station_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_station(
        self,
        station_id: str,
        name: str,
        address: str,
        city: str,
        latitude: float,
        longitude: float,
        operating_hours: str,
        actor_id: str,
        now_iso: str,
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            cur = conn.execute(
                """
                UPDATE charging_stations
                SET name = ?, address = ?, city = ?, latitude = ?, longitude = ?,
                    operating_hours = ?, updated_at = ?
                WHERE station_id = ? AND is_deleted = 0
                """,
                (name, address, city, latitude, longitude, operating_hours, now_iso, station_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return None
            self._log_history(
                conn,
                "STATION",
                station_id,
                "UPDATED",
                actor_id,
                "ADMIN",
                {"name": name, "address": address, "city": city, "operatingHours": operating_hours},
                now_iso,
            )
            conn.commit()
            return self.get_station(station_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def soft_delete_station(self, station_id: str, actor_id: str, now_iso: str) -> bool:
        """Soft-deletes station & chargers while preserving US-11 historical records."""
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            active_bookings = conn.execute(
                """
                SELECT COUNT(*) FROM reservations r
                JOIN chargers c ON c.charger_id = r.charger_id
                WHERE c.station_id = ? AND r.status = 'Confirmed'
                """,
                (station_id,),
            ).fetchone()[0]
            if active_bookings > 0:
                conn.rollback()
                raise ValueError("لا يمكن حذف محطة تحتوي على حجوزات مؤكدة نشطة")

            cur = conn.execute(
                "UPDATE charging_stations SET is_deleted = 1, updated_at = ? WHERE station_id = ? AND is_deleted = 0",
                (now_iso, station_id),
            )
            if cur.rowcount == 0:
                conn.rollback()
                return False
            conn.execute(
                "UPDATE chargers SET is_deleted = 1, status = 'OutOfService', updated_at = ? WHERE station_id = ?",
                (now_iso, station_id),
            )
            self._log_history(
                conn,
                "STATION",
                station_id,
                "DELETED_SOFT",
                actor_id,
                "ADMIN",
                {"note": "تم أرشفة المحطة مع الاحتفاظ بسجلاتها التاريخية"},
                now_iso,
            )
            conn.commit()
            return True
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def get_charger(self, charger_id: str, include_deleted: bool = False) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            clause = "" if include_deleted else "AND c.is_deleted = 0"
            row = conn.execute(
                f"""
                SELECT c.*, s.name AS station_name, s.address AS station_address,
                       s.latitude AS station_lat, s.longitude AS station_lng
                FROM chargers c
                JOIN charging_stations s ON s.station_id = c.station_id
                WHERE c.charger_id = ? {clause}
                """,
                (charger_id,),
            ).fetchone()
            if not row:
                return None
            data = self._charger_row(row)
            data["stationName"] = row["station_name"]
            data["stationAddress"] = row["station_address"]
            data["stationLatitude"] = float(row["station_lat"])
            data["stationLongitude"] = float(row["station_lng"])
            return data
        finally:
            conn.close()

    def get_charger_by_port_code(self, port_code: str) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            row = conn.execute(
                "SELECT charger_id FROM chargers WHERE lower(port_code) = lower(?) AND is_deleted = 0",
                (port_code.strip(),),
            ).fetchone()
            return self.get_charger(row["charger_id"]) if row else None
        finally:
            conn.close()

    def create_charger(
        self,
        charger_id: str,
        station_id: str,
        port_code: str,
        connector_type: str,
        charging_type: str,
        power_kw: float,
        price_per_kwh: float,
        status: str,
        actor_id: str,
        now_iso: str,
    ) -> Dict[str, Any]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            st = conn.execute(
                "SELECT station_id FROM charging_stations WHERE station_id = ? AND is_deleted = 0",
                (station_id,),
            ).fetchone()
            if not st:
                conn.rollback()
                raise ValueError("المحطة غير موجودة")
            conn.execute(
                """
                INSERT INTO chargers (
                    charger_id, station_id, port_code, connector_type, charging_type,
                    power_kw, price_per_kwh, status, is_flagged, flag_reason,
                    last_iot_heartbeat, is_deleted, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, 0, ?, ?)
                """,
                (
                    charger_id,
                    station_id,
                    port_code,
                    connector_type,
                    charging_type,
                    power_kw,
                    price_per_kwh,
                    status,
                    now_iso,
                    now_iso,
                    now_iso,
                ),
            )
            self._log_history(
                conn,
                "CHARGER",
                charger_id,
                "CREATED",
                actor_id,
                "ADMIN",
                {
                    "stationId": station_id,
                    "portCode": port_code,
                    "connectorType": connector_type,
                    "chargingType": charging_type,
                    "powerKw": power_kw,
                    "pricePerKWh": price_per_kwh,
                    "status": status,
                },
                now_iso,
            )
            conn.commit()
            return self.get_charger(charger_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_charger(
        self,
        charger_id: str,
        connector_type: str,
        charging_type: str,
        power_kw: float,
        price_per_kwh: float,
        actor_id: str,
        now_iso: str,
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            old = conn.execute(
                "SELECT * FROM chargers WHERE charger_id = ? AND is_deleted = 0", (charger_id,)
            ).fetchone()
            if not old:
                conn.rollback()
                return None
            conn.execute(
                """
                UPDATE chargers
                SET connector_type = ?, charging_type = ?, power_kw = ?, price_per_kwh = ?, updated_at = ?
                WHERE charger_id = ?
                """,
                (connector_type, charging_type, power_kw, price_per_kwh, now_iso, charger_id),
            )
            self._log_history(
                conn,
                "CHARGER",
                charger_id,
                "SPECS_OR_PRICE_UPDATED",
                actor_id,
                "ADMIN",
                {
                    "portCode": old["port_code"],
                    "oldPrice": old["price_per_kwh"],
                    "newPrice": price_per_kwh,
                    "connectorType": connector_type,
                    "chargingType": charging_type,
                    "powerKw": power_kw,
                },
                now_iso,
            )
            conn.commit()
            return self.get_charger(charger_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def update_charger_status(
        self,
        charger_id: str,
        status: str,
        actor_id: Optional[str],
        actor_role: str,
        now_iso: str,
        is_flagged: Optional[bool] = None,
        flag_reason: Optional[str] = None,
        heartbeat: bool = False,
    ) -> Optional[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            old = conn.execute(
                "SELECT * FROM chargers WHERE charger_id = ? AND is_deleted = 0", (charger_id,)
            ).fetchone()
            if not old:
                conn.rollback()
                return None

            new_flagged = int(is_flagged) if is_flagged is not None else old["is_flagged"]
            new_reason = flag_reason if is_flagged is not None else old["flag_reason"]
            if status == "Available" and is_flagged is None:
                # Restoring to Available clears flag automatically
                new_flagged = 0
                new_reason = None

            new_hb = now_iso if heartbeat else old["last_iot_heartbeat"]
            conn.execute(
                """
                UPDATE chargers
                SET status = ?, is_flagged = ?, flag_reason = ?, last_iot_heartbeat = ?, updated_at = ?
                WHERE charger_id = ?
                """,
                (status, new_flagged, new_reason, new_hb, now_iso, charger_id),
            )
            self._log_history(
                conn,
                "CHARGER",
                charger_id,
                "STATUS_CHANGED",
                actor_id,
                actor_role,
                {
                    "portCode": old["port_code"],
                    "oldStatus": old["status"],
                    "newStatus": status,
                    "isFlagged": bool(new_flagged),
                    "flagReason": new_reason,
                },
                now_iso,
            )
            conn.commit()
            return self.get_charger(charger_id)
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def list_flagged_or_out_of_service_chargers(self) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """
                SELECT c.*, s.name AS station_name, s.address AS station_address
                FROM chargers c
                JOIN charging_stations s ON s.station_id = c.station_id
                WHERE c.is_deleted = 0 AND (c.is_flagged = 1 OR c.status = 'OutOfService')
                ORDER BY c.updated_at DESC
                """
            ).fetchall()
            result = []
            for r in rows:
                d = self._charger_row(r)
                d["stationName"] = r["station_name"]
                d["stationAddress"] = r["station_address"]
                result.append(d)
            return result
        finally:
            conn.close()

    def list_history(self, entity_type: str = "", entity_id: str = "", limit: int = 100) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            clauses = []
            params: List[Any] = []
            if entity_type in ("STATION", "CHARGER"):
                clauses.append("entity_type = ?")
                params.append(entity_type)
            if entity_id:
                clauses.append("entity_id = ?")
                params.append(entity_id)
            where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM station_charger_history {where_sql} ORDER BY created_at DESC LIMIT ?",
                [*params, limit],
            ).fetchall()
            return [
                {
                    "historyId": r["history_id"],
                    "entityType": r["entity_type"],
                    "entityId": r["entity_id"],
                    "action": r["action"],
                    "actorId": r["actor_id"],
                    "actorRole": r["actor_role"],
                    "details": json.loads(r["details_json"]),
                    "createdAt": r["created_at"],
                }
                for r in rows
            ]
        finally:
            conn.close()

    def list_all_active_chargers(self) -> List[Dict[str, Any]]:
        conn = self.db.connect()
        try:
            rows = conn.execute(
                """
                SELECT c.*, s.name AS station_name, s.address AS station_address
                FROM chargers c
                JOIN charging_stations s ON s.station_id = c.station_id
                WHERE c.is_deleted = 0 AND s.is_deleted = 0
                ORDER BY s.name ASC, c.port_code ASC
                """
            ).fetchall()
            out = []
            for r in rows:
                d = self._charger_row(r)
                d["stationName"] = r["station_name"]
                d["stationAddress"] = r["station_address"]
                out.append(d)
            return out
        finally:
            conn.close()
