"""Centralized configuration and Section 6.5 design policy decisions."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
BACKUP_DIR = DATA_DIR / "backups"
FRONTEND_DIR = BASE_DIR / "frontend"

DB_PATH = Path(os.environ.get("CHARGESPOT_DB_PATH", str(DATA_DIR / "chargespot.db")))
HOST = os.environ.get("CHARGESPOT_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("CHARGESPOT_PORT", "8080")))

# Security settings
TOKEN_SECRET = os.environ.get("CHARGESPOT_SECRET", "chargespot-cs1350-imam-university-secret-2026")
TOKEN_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days
PBKDF2_ITERATIONS = 120_000

# Section 6.5 Confirmed Design Decisions
CHECKIN_GRACE_PERIOD_MINUTES = 15       # Auto-expire reservation if driver misses check-in by 15 min
AUTO_STOP_ON_FULL_OR_END_TIME = True    # Automatically end session at 100% battery OR reservation endTime
PAYMENT_TIMING = "POST_SESSION"         # Pay after session finishes based on energy delivered (kWh)

# Domain Constants (aligned with Class Diagram Figure 9)
VALID_CONNECTOR_TYPES = ("CCS2", "Type2", "CHAdeMO", "Tesla-NACS")
VALID_CHARGING_TYPES = ("AC", "DC")
VALID_CHARGER_STATUSES = ("Available", "Occupied", "Reserved", "OutOfService")
VALID_RESERVATION_STATUSES = ("Confirmed", "Cancelled", "Expired", "Completed")
VALID_PAYMENT_STATUSES = ("Pending", "Succeeded", "Failed")
VALID_ROLES = ("DRIVER", "ADMIN")
VALID_DRIVER_ACCOUNT_STATUSES = ("Active", "Suspended")

# Scheduler tick interval (seconds)
SCHEDULER_INTERVAL_SECONDS = 5
