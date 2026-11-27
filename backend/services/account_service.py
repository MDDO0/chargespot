"""Account Service — Auth, Profiles, Vehicles, Tokenized Payment Methods, Admin Driver Mgmt (US-01..06, US-29)."""

import sqlite3
import uuid
from typing import Any, Dict, List

from backend import config
from backend.adapters.payment_adapter import PaymentAdapter
from backend.repositories.account_repo import AccountRepository
from backend.security import AuthError, create_token, hash_password, verify_password
from backend.validators import (
    ValidationError,
    require_non_empty_str,
    to_iso,
    utc_now,
    validate_connector_type,
    validate_email,
    validate_enum,
    validate_optional_phone,
    validate_password,
    validate_positive_float,
)


class AccountService:
    def __init__(self, account_repo: AccountRepository, payment_adapter: PaymentAdapter):
        self.repo = account_repo
        self.payment_adapter = payment_adapter

    # US-01: Driver registration and account creation
    def register_driver(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = require_non_empty_str(payload.get("name"), "الاسم", 120)
        email = validate_email(payload.get("email"))
        password = validate_password(payload.get("password"))
        phone = validate_optional_phone(payload.get("phone"))

        if self.repo.get_driver_by_email(email):
            raise ValidationError("هذا البريد الإلكتروني مسجل مسبقاً", 409)

        driver_id = f"drv-{uuid.uuid4().hex[:10]}"
        now_iso = to_iso(utc_now())
        driver = self.repo.create_driver(driver_id, name, email, phone, hash_password(password), now_iso)
        token = create_token(driver["driverId"], driver["email"], "DRIVER", driver["name"])
        return {"token": token, "role": "DRIVER", "driver": driver}

    # US-02: Secure driver login and authentication
    def login_driver(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        email = validate_email(payload.get("email"))
        password = payload.get("password") or ""
        driver = self.repo.get_driver_by_email(email, include_hash=True)
        if not driver or not verify_password(password, driver["passwordHash"]):
            raise AuthError("البريد الإلكتروني أو كلمة المرور غير صحيحة", 401)
        if driver["accountStatus"] != "Active":
            raise AuthError("تم إيقاف هذا الحساب من قبل إدارة المنصة", 403)

        driver.pop("passwordHash", None)
        token = create_token(driver["driverId"], driver["email"], "DRIVER", driver["name"])
        return {"token": token, "role": "DRIVER", "driver": driver}

    # US-03: Administrator login and role-based access
    def login_admin(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        email = validate_email(payload.get("email"))
        password = payload.get("password") or ""
        admin = self.repo.get_admin_by_email(email)
        if not admin or not verify_password(password, admin["passwordHash"]):
            raise AuthError("بيانات دخول المشرف غير صحيحة", 401)

        token = create_token(admin["adminId"], admin["email"], "ADMIN", admin["name"])
        return {
            "token": token,
            "role": "ADMIN",
            "admin": {
                "adminId": admin["adminId"],
                "name": admin["name"],
                "email": admin["email"],
                "createdAt": admin["createdAt"],
            },
        }

    # US-04: Driver profile management
    def get_driver_profile(self, driver_id: str) -> Dict[str, Any]:
        driver = self.repo.get_driver_by_id(driver_id)
        if not driver:
            raise ValidationError("حساب السائق غير موجود", 404)
        driver["vehicles"] = self.repo.list_vehicles_by_driver(driver_id)
        return driver

    def update_driver_profile(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = require_non_empty_str(payload.get("name"), "الاسم", 120)
        phone = validate_optional_phone(payload.get("phone"))
        updated = self.repo.update_driver_profile(driver_id, name, phone, to_iso(utc_now()))
        if not updated:
            raise ValidationError("حساب السائق غير موجود", 404)
        updated["vehicles"] = self.repo.list_vehicles_by_driver(driver_id)
        return updated

    # US-05: Vehicle information management
    def list_vehicles(self, driver_id: str) -> List[Dict[str, Any]]:
        return self.repo.list_vehicles_by_driver(driver_id)

    def add_vehicle(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        make = str(payload.get("make") or "").strip()[:60]
        model = str(payload.get("model") or "").strip()[:60]
        plate_number = require_non_empty_str(payload.get("plateNumber"), "رقم اللوحة", 30)
        connector_type = validate_connector_type(payload.get("connectorType"))
        battery_capacity = validate_positive_float(
            payload.get("batteryCapacityKWh"), "سعة البطارية (kWh)", min_val=10.0, max_val=300.0
        )
        current_soc = payload.get("currentSocPercent", 40.0)
        current_soc = validate_positive_float(current_soc, "نسبة الشحن الحالية", min_val=1.0, max_val=100.0)

        vehicle_id = f"veh-{uuid.uuid4().hex[:10]}"
        try:
            return self.repo.create_vehicle(
                vehicle_id,
                driver_id,
                make,
                model,
                plate_number,
                connector_type,
                battery_capacity,
                current_soc,
                to_iso(utc_now()),
            )
        except sqlite3.IntegrityError:
            raise ValidationError("توجد مركبة مسجلة بنفس رقم اللوحة في حسابك", 409)

    def update_vehicle(self, driver_id: str, vehicle_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        make = str(payload.get("make") or "").strip()[:60]
        model = str(payload.get("model") or "").strip()[:60]
        plate_number = require_non_empty_str(payload.get("plateNumber"), "رقم اللوحة", 30)
        connector_type = validate_connector_type(payload.get("connectorType"))
        battery_capacity = validate_positive_float(
            payload.get("batteryCapacityKWh"), "سعة البطارية (kWh)", min_val=10.0, max_val=300.0
        )
        current_soc = validate_positive_float(
            payload.get("currentSocPercent", 40.0), "نسبة الشحن الحالية", min_val=1.0, max_val=100.0
        )
        try:
            updated = self.repo.update_vehicle(
                vehicle_id,
                driver_id,
                make,
                model,
                plate_number,
                connector_type,
                battery_capacity,
                current_soc,
                to_iso(utc_now()),
            )
        except sqlite3.IntegrityError:
            raise ValidationError("رقم اللوحة مستخدم لمركبة أخرى في حسابك", 409)
        if not updated:
            raise ValidationError("المركبة غير موجودة", 404)
        return updated

    def delete_vehicle(self, driver_id: str, vehicle_id: str) -> Dict[str, Any]:
        try:
            deleted = self.repo.delete_vehicle(vehicle_id, driver_id)
        except ValueError as exc:
            raise ValidationError(str(exc), 409)
        if not deleted:
            raise ValidationError("المركبة غير موجودة", 404)
        return {"deleted": True, "vehicleId": vehicle_id}

    # US-06: Saved payment method management (tokenized only — never raw PAN)
    def save_payment_method(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        brand = require_non_empty_str(payload.get("brand"), "نوع البطاقة", 40)
        raw_number = str(payload.get("cardNumber") or "").replace(" ", "").replace("-", "")
        last4 = str(payload.get("last4") or (raw_number[-4:] if len(raw_number) >= 4 else "")).strip()
        if not last4.isdigit() or len(last4) != 4:
            raise ValidationError("يرجى إدخال آخر 4 أرقام صحيحة أو رقم بطاقة صالح")
        expiry = require_non_empty_str(payload.get("expiry"), "تاريخ الانتهاء (MM/YY)", 10)

        tokenized = self.payment_adapter.tokenize_payment_method(brand, last4, expiry)
        driver = self.repo.update_saved_payment_method(
            driver_id,
            tokenized["token"],
            tokenized["brand"],
            tokenized["last4"],
            tokenized["expiry"],
            to_iso(utc_now()),
        )
        if not driver:
            raise ValidationError("حساب السائق غير موجود", 404)
        return driver["savedPaymentMethod"]

    def remove_payment_method(self, driver_id: str) -> Dict[str, Any]:
        driver = self.repo.update_saved_payment_method(driver_id, None, None, None, None, to_iso(utc_now()))
        if not driver:
            raise ValidationError("حساب السائق غير موجود", 404)
        return {"removed": True}

    # US-29: Admin driver account management
    def list_drivers_for_admin(self, query: str = "", status: str = "", page: int = 1, page_size: int = 20) -> Dict[str, Any]:
        return self.repo.list_drivers_paginated(query=query, status=status, page=page, page_size=page_size)

    def update_driver_status_admin(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        new_status = validate_enum(
            payload.get("accountStatus"), config.VALID_DRIVER_ACCOUNT_STATUSES, "حالة الحساب"
        )
        updated = self.repo.set_driver_status(driver_id, new_status, to_iso(utc_now()))
        if not updated:
            raise ValidationError("حساب السائق غير موجود", 404)
        return updated
