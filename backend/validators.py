"""Input validation and domain integrity helpers (US-36)."""

import re
from datetime import datetime, timezone
from typing import Any, Optional

from backend import config

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\-\s]{8,20}$")


class ValidationError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def require_non_empty_str(value: Any, field_name: str, max_len: int = 200) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"الحقل ({field_name}) مطلوب ولا يمكن أن يكون فارغاً")
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ValidationError(f"الحقل ({field_name}) يتجاوز الحد الأقصى ({max_len} حرف)")
    return cleaned


def validate_email(email: Any) -> str:
    cleaned = require_non_empty_str(email, "البريد الإلكتروني", 150).lower()
    if not EMAIL_RE.match(cleaned):
        raise ValidationError("صيغة البريد الإلكتروني غير صحيحة")
    return cleaned


def validate_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < 6:
        raise ValidationError("كلمة المرور يجب أن تكون 6 أحرف على الأقل")
    if len(password) > 128:
        raise ValidationError("كلمة المرور طويلة جداً")
    return password


def validate_optional_phone(phone: Any) -> Optional[str]:
    if phone is None or str(phone).strip() == "":
        return None
    cleaned = str(phone).strip()
    if not PHONE_RE.match(cleaned):
        raise ValidationError("صيغة رقم الجوال غير صحيحة")
    return cleaned


def validate_positive_float(value: Any, field_name: str, min_val: float = 0.01, max_val: float = 100000.0) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"القيمة في ({field_name}) يجب أن تكون رقماً صالحاً")
    if num < min_val or num > max_val:
        raise ValidationError(f"القيمة في ({field_name}) يجب أن تكون بين {min_val} و {max_val}")
    return round(num, 4)


def validate_coordinates(lat: Any, lng: Any) -> tuple:
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        raise ValidationError("إحداثيات الموقع (خط العرض والطول) يجب أن تكون أرقاماً صالحة")
    if not (-90.0 <= lat_f <= 90.0) or not (-180.0 <= lng_f <= 180.0):
        raise ValidationError("إحداثيات الموقع خارج النطاق الجغرافي الصحيح")
    return round(lat_f, 6), round(lng_f, 6)


def validate_enum(value: Any, allowed: tuple, field_name: str) -> str:
    if value not in allowed:
        raise ValidationError(f"قيمة غير صالحة لـ ({field_name}). القيم المسموحة: {', '.join(allowed)}")
    return str(value)


def parse_iso_datetime(value: Any, field_name: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"الوقت ({field_name}) مطلوب بصيغة ISO-8601")
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        raise ValidationError(f"صيغة الوقت في ({field_name}) غير صحيحة")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def validate_time_window(start_str: Any, end_str: Any) -> tuple:
    start_dt = parse_iso_datetime(start_str, "وقت البداية")
    end_dt = parse_iso_datetime(end_str, "وقت النهاية")
    if end_dt <= start_dt:
        raise ValidationError("وقت النهاية يجب أن يكون بعد وقت البداية")
    duration_minutes = (end_dt - start_dt).total_seconds() / 60.0
    if duration_minutes < 15:
        raise ValidationError("أقل مدة حجز هي 15 دقيقة")
    if duration_minutes > 480:
        raise ValidationError("أقصى مدة حجز هي 8 ساعات")
    return start_dt, end_dt


def validate_connector_type(value: Any) -> str:
    return validate_enum(value, config.VALID_CONNECTOR_TYPES, "نوع المقبض")


def validate_charging_type(value: Any) -> str:
    return validate_enum(value, config.VALID_CHARGING_TYPES, "نوع الشحن (AC/DC)")


def validate_charger_status(value: Any) -> str:
    return validate_enum(value, config.VALID_CHARGER_STATUSES, "حالة الشاحن")
