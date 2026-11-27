"""Persistent SQLite Database, Schema (Figure 9 Class Diagram), Seed Data & Backup/Restore (US-36, US-37)."""

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend import config
from backend.security import hash_password
from backend.validators import to_iso, utc_now

_DB_LOCK = threading.RLock()


class DatabaseManager:
    """Thread-safe SQLite manager supporting ACID transactions and online backups."""

    def __init__(self, db_path: Optional[Path] = None, backup_dir: Optional[Path] = None):
        self.db_path = Path(db_path) if db_path else config.DB_PATH
        self.backup_dir = Path(backup_dir) if backup_dir else config.BACKUP_DIR
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        return conn

    def initialize(self, seed_if_empty: bool = True) -> None:
        with _DB_LOCK:
            conn = self.connect()
            try:
                self._create_schema(conn)
                if seed_if_empty:
                    self._seed_demo_data(conn)
            finally:
                conn.close()

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            -- SystemAdmin (Figure 9)
            CREATE TABLE IF NOT EXISTS system_admins (
                admin_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            -- Driver (Figure 9) + saved payment token metadata (never raw card details)
            CREATE TABLE IF NOT EXISTS drivers (
                driver_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                phone TEXT,
                password_hash TEXT NOT NULL,
                saved_payment_token TEXT,
                payment_card_brand TEXT,
                payment_card_last4 TEXT,
                payment_card_expiry TEXT,
                account_status TEXT NOT NULL DEFAULT 'Active' CHECK (account_status IN ('Active', 'Suspended')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Vehicle (Figure 9): Driver 1 -> 0..* Vehicle
            CREATE TABLE IF NOT EXISTS vehicles (
                vehicle_id TEXT PRIMARY KEY,
                driver_id TEXT NOT NULL,
                make TEXT NOT NULL DEFAULT '',
                model TEXT NOT NULL DEFAULT '',
                plate_number TEXT NOT NULL,
                connector_type TEXT NOT NULL CHECK (connector_type IN ('CCS2', 'Type2', 'CHAdeMO', 'Tesla-NACS')),
                battery_capacity_kwh REAL NOT NULL CHECK (battery_capacity_kwh > 0),
                current_soc_percent REAL NOT NULL DEFAULT 35.0 CHECK (current_soc_percent >= 0 AND current_soc_percent <= 100),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(driver_id, plate_number),
                FOREIGN KEY (driver_id) REFERENCES drivers(driver_id) ON DELETE CASCADE
            );

            -- ChargingStation (Figure 9) + soft-delete for US-11 historical retention
            CREATE TABLE IF NOT EXISTS charging_stations (
                station_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                address TEXT NOT NULL,
                city TEXT NOT NULL DEFAULT 'الرياض',
                latitude REAL NOT NULL CHECK (latitude >= -90 AND latitude <= 90),
                longitude REAL NOT NULL CHECK (longitude >= -180 AND longitude <= 180),
                operating_hours TEXT NOT NULL DEFAULT '24/7',
                is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            -- Charger (Figure 9): ChargingStation 1 -> 0..* Charger
            CREATE TABLE IF NOT EXISTS chargers (
                charger_id TEXT PRIMARY KEY,
                station_id TEXT NOT NULL,
                port_code TEXT NOT NULL UNIQUE,
                connector_type TEXT NOT NULL CHECK (connector_type IN ('CCS2', 'Type2', 'CHAdeMO', 'Tesla-NACS')),
                charging_type TEXT NOT NULL CHECK (charging_type IN ('AC', 'DC')),
                power_kw REAL NOT NULL DEFAULT 50.0 CHECK (power_kw > 0),
                price_per_kwh REAL NOT NULL CHECK (price_per_kwh > 0),
                status TEXT NOT NULL DEFAULT 'Available' CHECK (status IN ('Available', 'Occupied', 'Reserved', 'OutOfService')),
                is_flagged INTEGER NOT NULL DEFAULT 0 CHECK (is_flagged IN (0, 1)),
                flag_reason TEXT,
                last_iot_heartbeat TEXT,
                is_deleted INTEGER NOT NULL DEFAULT 0 CHECK (is_deleted IN (0, 1)),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (station_id) REFERENCES charging_stations(station_id) ON DELETE CASCADE
            );

            -- US-11: Maintain historical station and charger records
            CREATE TABLE IF NOT EXISTS station_charger_history (
                history_id TEXT PRIMARY KEY,
                entity_type TEXT NOT NULL CHECK (entity_type IN ('STATION', 'CHARGER')),
                entity_id TEXT NOT NULL,
                action TEXT NOT NULL,
                actor_id TEXT,
                actor_role TEXT,
                details_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            -- Reservation (Figure 9)
            CREATE TABLE IF NOT EXISTS reservations (
                reservation_id TEXT PRIMARY KEY,
                booking_code TEXT NOT NULL UNIQUE,
                driver_id TEXT NOT NULL,
                vehicle_id TEXT NOT NULL,
                charger_id TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                checkin_deadline TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Confirmed' CHECK (status IN ('Confirmed', 'Cancelled', 'Expired', 'Completed')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (end_time > start_time),
                FOREIGN KEY (driver_id) REFERENCES drivers(driver_id),
                FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id),
                FOREIGN KEY (charger_id) REFERENCES chargers(charger_id)
            );

            -- ChargingSession (Figure 9): Reservation 1 -> 0..1 ChargingSession
            CREATE TABLE IF NOT EXISTS charging_sessions (
                session_id TEXT PRIMARY KEY,
                reservation_id TEXT NOT NULL UNIQUE,
                driver_id TEXT NOT NULL,
                charger_id TEXT NOT NULL,
                vehicle_id TEXT NOT NULL,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                start_soc_percent REAL NOT NULL DEFAULT 30.0,
                current_soc_percent REAL NOT NULL DEFAULT 30.0,
                target_energy_kwh REAL NOT NULL DEFAULT 40.0,
                energy_kwh REAL NOT NULL DEFAULT 0.0 CHECK (energy_kwh >= 0),
                applied_rate_per_kwh REAL NOT NULL CHECK (applied_rate_per_kwh > 0),
                total_cost REAL NOT NULL DEFAULT 0.0 CHECK (total_cost >= 0),
                end_reason TEXT,
                status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Completed')),
                FOREIGN KEY (reservation_id) REFERENCES reservations(reservation_id),
                FOREIGN KEY (driver_id) REFERENCES drivers(driver_id),
                FOREIGN KEY (charger_id) REFERENCES chargers(charger_id),
                FOREIGN KEY (vehicle_id) REFERENCES vehicles(vehicle_id)
            );

            -- Payment (Figure 9): ChargingSession 1 -> 0..* Payment (at most one Succeeded)
            CREATE TABLE IF NOT EXISTS payments (
                payment_id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                driver_id TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount >= 0),
                status TEXT NOT NULL CHECK (status IN ('Pending', 'Succeeded', 'Failed')),
                payment_token_used TEXT,
                gateway_reference TEXT,
                confirmation_code TEXT,
                failure_reason TEXT,
                paid_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES charging_sessions(session_id),
                FOREIGN KEY (driver_id) REFERENCES drivers(driver_id)
            );

            -- Enforce "at most one payment succeeds per session" (Figure 9 constraint)
            CREATE UNIQUE INDEX IF NOT EXISTS idx_payments_single_success
                ON payments(session_id) WHERE status = 'Succeeded';

            -- IoT Telemetry Event Log (US-35)
            CREATE TABLE IF NOT EXISTS iot_events (
                event_id TEXT PRIMARY KEY,
                charger_id TEXT NOT NULL,
                reported_status TEXT NOT NULL,
                energy_delta_kwh REAL NOT NULL DEFAULT 0.0,
                power_kw REAL,
                sensor_fault TEXT,
                received_at TEXT NOT NULL,
                FOREIGN KEY (charger_id) REFERENCES chargers(charger_id)
            );

            -- Scalability Indexes (US-39)
            CREATE INDEX IF NOT EXISTS idx_vehicles_driver ON vehicles(driver_id);
            CREATE INDEX IF NOT EXISTS idx_chargers_station ON chargers(station_id);
            CREATE INDEX IF NOT EXISTS idx_chargers_status ON chargers(status);
            CREATE INDEX IF NOT EXISTS idx_reservations_charger_time ON reservations(charger_id, start_time, end_time);
            CREATE INDEX IF NOT EXISTS idx_reservations_driver ON reservations(driver_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_sessions_driver ON charging_sessions(driver_id, started_at);
            CREATE INDEX IF NOT EXISTS idx_payments_session ON payments(session_id);
            CREATE INDEX IF NOT EXISTS idx_history_entity ON station_charger_history(entity_type, entity_id, created_at);
            """
        )

    def _seed_demo_data(self, conn: sqlite3.Connection) -> None:
        existing_admin = conn.execute("SELECT COUNT(*) FROM system_admins").fetchone()[0]
        if existing_admin > 0:
            return

        now = utc_now()
        now_iso = to_iso(now)

        conn.execute("BEGIN IMMEDIATE;")
        try:
            # 1. Seed System Admin (US-03)
            admin_id = "adm-0001"
            conn.execute(
                """
                INSERT INTO system_admins (admin_id, name, email, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (admin_id, "مدير منصة ChargeSpot", "admin@chargespot.sa", hash_password("Admin@123"), now_iso),
            )

            # 2. Seed Demo Drivers (matching team / realistic Riyadh drivers)
            drivers = [
                (
                    "drv-0001",
                    "محمد الأحمري",
                    "driver@chargespot.sa",
                    "0502009133",
                    hash_password("Driver@123"),
                    "tok_mada_4242",
                    "مدى / Visa",
                    "4242",
                    "09/28",
                    "Active",
                ),
                (
                    "drv-0002",
                    "مشعل الشهراني",
                    "meshal@chargespot.sa",
                    "0551122334",
                    hash_password("Driver@123"),
                    "tok_mc_8811",
                    "Mastercard",
                    "8811",
                    "11/27",
                    "Active",
                ),
                (
                    "drv-0003",
                    "عبدالله الهويمل",
                    "abdullah@chargespot.sa",
                    "0549988776",
                    hash_password("Driver@123"),
                    "tok_apple_1099",
                    "Apple Pay",
                    "1099",
                    "05/29",
                    "Active",
                ),
            ]
            for d in drivers:
                conn.execute(
                    """
                    INSERT INTO drivers (
                        driver_id, name, email, phone, password_hash,
                        saved_payment_token, payment_card_brand, payment_card_last4, payment_card_expiry,
                        account_status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*d, now_iso, now_iso),
                )

            # 3. Seed Vehicles (US-05)
            vehicles = [
                ("veh-0001", "drv-0001", "لوسيد", "Air Touring", "ح ن ر 9512", "CCS2", 92.0, 38.0),
                ("veh-0002", "drv-0001", "تسلا", "Model 3", "أ ب ج 4021", "Type2", 75.0, 52.0),
                ("veh-0003", "drv-0002", "هيونداي", "IONIQ 5", "د س ق 7731", "CCS2", 77.4, 29.0),
                ("veh-0004", "drv-0003", "نيسان", "Leaf", "ك م ع 1180", "CHAdeMO", 62.0, 44.0),
            ]
            for v in vehicles:
                conn.execute(
                    """
                    INSERT INTO vehicles (
                        vehicle_id, driver_id, make, model, plate_number,
                        connector_type, battery_capacity_kwh, current_soc_percent, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*v, now_iso, now_iso),
                )

            # 4. Seed Riyadh Charging Stations (near Imam University & Riyadh landmarks)
            stations = [
                (
                    "stn-0001",
                    "محطة جامعة الإمام — البوابة الشمالية",
                    "طريق الأمير محمد بن سلمان، حي الفلاح، الرياض",
                    "الرياض",
                    24.8129,
                    46.7014,
                    "24/7",
                ),
                (
                    "stn-0002",
                    "محطة واجهة روشن (Roshn Front)",
                    "طريق المطار، الرياض",
                    "الرياض",
                    24.8419,
                    46.7318,
                    "24/7",
                ),
                (
                    "stn-0003",
                    "محطة مركز الملك عبدالله المالي (KAFD)",
                    "طريق الملك فهد، العقيق، الرياض",
                    "الرياض",
                    24.7659,
                    46.6416,
                    "06:00 - 02:00",
                ),
                (
                    "stn-0004",
                    "محطة بوليفارد سيتي — مواقف EV",
                    "حي حطين، طريق الأمير تركي الأول، الرياض",
                    "الرياض",
                    24.7684,
                    46.6042,
                    "24/7",
                ),
                (
                    "stn-0005",
                    "محطة النخيل مول — الشحن السريع",
                    "طريق الإمام سعود بن عبدالعزيز، المغرزات، الرياض",
                    "الرياض",
                    24.7681,
                    46.7152,
                    "08:00 - 00:00",
                ),
            ]
            for s in stations:
                conn.execute(
                    """
                    INSERT INTO charging_stations (
                        station_id, name, address, city, latitude, longitude,
                        operating_hours, is_deleted, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (*s, now_iso, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO station_charger_history (
                        history_id, entity_type, entity_id, action, actor_id, actor_role, details_json, created_at
                    ) VALUES (?, 'STATION', ?, 'CREATED', ?, 'ADMIN', ?, ?)
                    """,
                    (
                        f"hist-{uuid.uuid4().hex[:10]}",
                        s[0],
                        admin_id,
                        json.dumps({"name": s[1], "address": s[2]}, ensure_ascii=False),
                        now_iso,
                    ),
                )

            # 5. Seed Charger Ports across the 5 stations
            chargers = [
                # Station 1: Imam University
                ("chg-0001", "stn-0001", "IMAM-DC-01", "CCS2", "DC", 120.0, 1.45, "Available", 0, None),
                ("chg-0002", "stn-0001", "IMAM-AC-02", "Type2", "AC", 22.0, 0.85, "Available", 0, None),
                ("chg-0003", "stn-0001", "IMAM-DC-03", "CHAdeMO", "DC", 50.0, 1.25, "Available", 0, None),
                # Station 2: Roshn Front
                ("chg-0004", "stn-0002", "ROSHN-DC-01", "CCS2", "DC", 180.0, 1.65, "Available", 0, None),
                ("chg-0005", "stn-0002", "ROSHN-AC-02", "Type2", "AC", 22.0, 0.90, "Occupied", 0, None),
                ("chg-0006", "stn-0002", "ROSHN-DC-03", "Tesla-NACS", "DC", 150.0, 1.55, "Available", 0, None),
                # Station 3: KAFD
                ("chg-0007", "stn-0003", "KAFD-DC-01", "CCS2", "DC", 200.0, 1.80, "Available", 0, None),
                ("chg-0008", "stn-0003", "KAFD-AC-02", "Type2", "AC", 22.0, 0.95, "OutOfService", 1, "عطل في حساس القفل الكهربائي — بانتظار الصيانة"),
                # Station 4: Boulevard City
                ("chg-0009", "stn-0004", "BLVD-DC-01", "CCS2", "DC", 150.0, 1.60, "Available", 0, None),
                ("chg-0010", "stn-0004", "BLVD-AC-02", "Type2", "AC", 22.0, 0.88, "Available", 0, None),
                # Station 5: Nakheel Mall
                ("chg-0011", "stn-0005", "NKHL-DC-01", "CCS2", "DC", 100.0, 1.35, "Available", 0, None),
                ("chg-0012", "stn-0005", "NKHL-DC-02", "CHAdeMO", "DC", 50.0, 1.20, "OutOfService", 1, "انقطاع اتصال وحدة القياس IoT"),
            ]
            for c in chargers:
                conn.execute(
                    """
                    INSERT INTO chargers (
                        charger_id, station_id, port_code, connector_type, charging_type,
                        power_kw, price_per_kwh, status, is_flagged, flag_reason,
                        last_iot_heartbeat, is_deleted, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (*c, now_iso, now_iso, now_iso),
                )
                conn.execute(
                    """
                    INSERT INTO station_charger_history (
                        history_id, entity_type, entity_id, action, actor_id, actor_role, details_json, created_at
                    ) VALUES (?, 'CHARGER', ?, 'CREATED', ?, 'ADMIN', ?, ?)
                    """,
                    (
                        f"hist-{uuid.uuid4().hex[:10]}",
                        c[0],
                        admin_id,
                        json.dumps({"portCode": c[2], "connectorType": c[3], "pricePerKWh": c[6], "status": c[7]}, ensure_ascii=False),
                        now_iso,
                    ),
                )

            # 6. Seed Historical Completed, Cancelled, and Expired Reservations + Sessions + Payments (for rich Analytics/Reports US-25..34)
            historical_bookings = [
                # (days_ago, driver_id, vehicle_id, charger_id, status, energy_kwh, rate, duration_min)
                (0, "drv-0001", "veh-0001", "chg-0001", "Completed", 42.5, 1.45, 45),
                (0, "drv-0002", "veh-0003", "chg-0004", "Completed", 35.0, 1.65, 35),
                (1, "drv-0001", "veh-0002", "chg-0002", "Completed", 18.4, 0.85, 60),
                (1, "drv-0003", "veh-0004", "chg-0003", "Cancelled", 0.0, 1.25, 45),
                (2, "drv-0002", "veh-0003", "chg-0007", "Completed", 51.2, 1.80, 40),
                (3, "drv-0001", "veh-0001", "chg-0009", "Completed", 38.0, 1.60, 45),
                (4, "drv-0003", "veh-0004", "chg-0003", "Expired", 0.0, 1.25, 30),
                (5, "drv-0002", "veh-0003", "chg-0011", "Completed", 29.5, 1.35, 35),
                (6, "drv-0001", "veh-0001", "chg-0004", "Cancelled", 0.0, 1.65, 45),
                (10, "drv-0001", "veh-0001", "chg-0001", "Completed", 46.0, 1.45, 50),
                (14, "drv-0002", "veh-0003", "chg-0007", "Completed", 48.0, 1.80, 45),
                (20, "drv-0003", "veh-0004", "chg-0003", "Completed", 27.0, 1.25, 50),
            ]
            for idx, (days_ago, drv_id, veh_id, chg_id, status, energy, rate, dur) in enumerate(historical_bookings, start=1):
                end_dt = now - timedelta(days=days_ago, hours=2 + (idx % 4))
                start_dt = end_dt - timedelta(minutes=dur)
                deadline_dt = start_dt + timedelta(minutes=config.CHECKIN_GRACE_PERIOD_MINUTES)
                res_id = f"res-seed-{idx:03d}"
                booking_code = f"CS-2026-{1000 + idx}"
                conn.execute(
                    """
                    INSERT INTO reservations (
                        reservation_id, booking_code, driver_id, vehicle_id, charger_id,
                        start_time, end_time, checkin_deadline, status, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        res_id,
                        booking_code,
                        drv_id,
                        veh_id,
                        chg_id,
                        to_iso(start_dt),
                        to_iso(end_dt),
                        to_iso(deadline_dt),
                        status,
                        to_iso(start_dt - timedelta(hours=1)),
                        to_iso(end_dt),
                    ),
                )
                if status == "Completed":
                    sess_id = f"ses-seed-{idx:03d}"
                    total_cost = round(energy * rate, 2)
                    conn.execute(
                        """
                        INSERT INTO charging_sessions (
                            session_id, reservation_id, driver_id, charger_id, vehicle_id,
                            started_at, ended_at, start_soc_percent, current_soc_percent,
                            target_energy_kwh, energy_kwh, applied_rate_per_kwh, total_cost,
                            end_reason, status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 30.0, 95.0, ?, ?, ?, ?, 'AUTO_END_TIME_REACHED', 'Completed')
                        """,
                        (
                            sess_id,
                            res_id,
                            drv_id,
                            chg_id,
                            veh_id,
                            to_iso(start_dt + timedelta(minutes=2)),
                            to_iso(end_dt),
                            energy,
                            energy,
                            rate,
                            total_cost,
                        ),
                    )
                    conn.execute(
                        """
                        INSERT INTO payments (
                            payment_id, session_id, driver_id, amount, status,
                            payment_token_used, gateway_reference, confirmation_code,
                            paid_at, created_at
                        ) VALUES (?, ?, ?, ?, 'Succeeded', 'tok_saved_seed', ?, ?, ?, ?)
                        """,
                        (
                            f"pay-seed-{idx:03d}",
                            sess_id,
                            drv_id,
                            total_cost,
                            f"GW-SEED-{1000 + idx}",
                            f"RCPT-2026-{1000 + idx}",
                            to_iso(end_dt + timedelta(minutes=1)),
                            to_iso(end_dt + timedelta(minutes=1)),
                        ),
                    )

            conn.commit()
        except Exception:
            conn.rollback()
            raise

    # --- US-37: Real Online Backup & Recovery ---
    def create_backup(self, label: str = "manual") -> Dict[str, Any]:
        with _DB_LOCK:
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            safe_label = "".join(ch for ch in label if ch.isalnum() or ch in ("-", "_"))[:24] or "manual"
            filename = f"chargespot_{safe_label}_{stamp}.db"
            dest_path = self.backup_dir / filename

            src_conn = self.connect()
            dst_conn = sqlite3.connect(str(dest_path))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            size_bytes = dest_path.stat().st_size
            return {
                "filename": filename,
                "sizeBytes": size_bytes,
                "createdAt": to_iso(utc_now()),
                "label": safe_label,
            }

    def list_backups(self) -> List[Dict[str, Any]]:
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(self.backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
        result = []
        for f in files:
            stat = f.stat()
            result.append(
                {
                    "filename": f.name,
                    "sizeBytes": stat.st_size,
                    "createdAt": to_iso(datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)),
                }
            )
        return result

    def restore_backup(self, filename: str) -> Dict[str, Any]:
        if "/" in filename or "\\" in filename or ".." in filename or not filename.endswith(".db"):
            raise ValueError("اسم ملف النسخة الاحتياطية غير صالح")
        source_path = self.backup_dir / filename
        if not source_path.exists():
            raise FileNotFoundError("النسخة الاحتياطية المطلوبة غير موجودة")

        with _DB_LOCK:
            # Take automatic pre-restore safety backup first
            safety = self.create_backup(label="pre_restore")
            src_conn = sqlite3.connect(str(source_path))
            dst_conn = self.connect()
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            return {
                "restoredFrom": filename,
                "safetyBackupCreated": safety["filename"],
                "restoredAt": to_iso(utc_now()),
            }


# Default global instance
db = DatabaseManager()
