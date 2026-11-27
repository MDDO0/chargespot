"""Reservation Service — Slot discovery, Atomic Reserve, Hold, Modify, Cancel, Expiry (US-16..20)."""

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from backend import config
from backend.repositories.account_repo import AccountRepository
from backend.repositories.reservation_repo import ReservationRepository
from backend.repositories.station_repo import StationRepository
from backend.validators import ValidationError, parse_iso_datetime, to_iso, utc_now, validate_time_window


class ReservationService:
    def __init__(
        self,
        reservation_repo: ReservationRepository,
        station_repo: StationRepository,
        account_repo: AccountRepository,
    ):
        self.repo = reservation_repo
        self.station_repo = station_repo
        self.account_repo = account_repo

    # Step 1-2 of Figure 8 Sequence Diagram: get compatible available slots for a charger
    def get_available_slots(
        self, charger_id: str, driver_id: str, vehicle_id: Optional[str] = None, date_str: Optional[str] = None
    ) -> Dict[str, Any]:
        charger = self.station_repo.get_charger(charger_id)
        if not charger:
            raise ValidationError("الشاحن غير موجود", 404)

        compatible = True
        incompatibility_reason = None
        if vehicle_id:
            vehicle = self.account_repo.get_vehicle(vehicle_id)
            if not vehicle or vehicle["driverId"] != driver_id:
                raise ValidationError("المركبة غير موجودة في حسابك", 400)
            if vehicle["connectorType"] != charger["connectorType"]:
                compatible = False
                incompatibility_reason = (
                    f"مقبض سيارتك ({vehicle['connectorType']}) لا يتوافق مع مقبض الشاحن ({charger['connectorType']})"
                )

        now = utc_now()
        if date_str:
            base_day = parse_iso_datetime(f"{date_str}T00:00:00Z", "التاريخ")
            start_cursor = max(
                base_day,
                now.replace(minute=(now.minute // 30) * 30, second=0, microsecond=0),
            )
        else:
            # Start from current rounded half-hour so driver can book immediately for demo/use
            minute_floor = (now.minute // 30) * 30
            start_cursor = now.replace(minute=minute_floor, second=0, microsecond=0)

        existing = self.repo.list_for_charger(charger_id, statuses=("Confirmed",))
        slots = []
        # Generate 16 hourly slots (covers both morning ص and evening م clearly)
        for i in range(16):
            slot_start = start_cursor + timedelta(minutes=60 * i)
            slot_end = slot_start + timedelta(minutes=60)
            s_iso = to_iso(slot_start)
            e_iso = to_iso(slot_end)
            is_booked = any(b["startTime"] < e_iso and b["endTime"] > s_iso for b in existing)
            slots.append(
                {
                    "startTime": s_iso,
                    "endTime": e_iso,
                    "durationMinutes": 60,
                    "available": (not is_booked) and charger["status"] != "OutOfService" and not charger["isFlagged"],
                    "compatible": compatible,
                }
            )

        return {
            "charger": charger,
            "compatible": compatible,
            "incompatibilityReason": incompatibility_reason,
            "gracePeriodMinutes": config.CHECKIN_GRACE_PERIOD_MINUTES,
            "existingBookings": existing,
            "slots": slots,
        }

    # US-16 & US-17: Atomic reservation & hold
    def create_reservation(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        vehicle_id = payload.get("vehicleId")
        charger_id = payload.get("chargerId")
        if not vehicle_id or not charger_id:
            raise ValidationError("يجب اختيار المركبة والشاحن لإتمام الحجز")

        start_dt, end_dt = validate_time_window(payload.get("startTime"), payload.get("endTime"))
        now_dt = utc_now()
        # Allow up to 35 min leeway for "book current slot now" UX
        if start_dt < now_dt - timedelta(minutes=35):
            raise ValidationError("لا يمكن الحجز في وقت ماضٍ")

        reservation = self.repo.create_atomic_reservation(
            driver_id=driver_id,
            vehicle_id=vehicle_id,
            charger_id=charger_id,
            start_dt=start_dt,
            end_dt=end_dt,
            now_dt=now_dt,
        )
        return {
            "reservation": reservation,
            "digitalBookingConfirmation": {
                "bookingCode": reservation["bookingCode"],
                "reservationId": reservation["reservationId"],
                "stationName": reservation["stationName"],
                "portCode": reservation["portCode"],
                "connectorType": reservation["connectorType"],
                "startTime": reservation["startTime"],
                "endTime": reservation["endTime"],
                "checkinDeadline": reservation["checkinDeadline"],
                "gracePeriodMinutes": config.CHECKIN_GRACE_PERIOD_MINUTES,
                "status": reservation["status"],
            },
        }

    # US-19: Modify an existing reservation
    def modify_reservation(self, driver_id: str, reservation_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        start_dt, end_dt = validate_time_window(payload.get("startTime"), payload.get("endTime"))
        now_dt = utc_now()
        if start_dt < now_dt - timedelta(minutes=35):
            raise ValidationError("لا يمكن تعديل الحجز إلى وقت ماضٍ")
        return self.repo.modify_atomic_reservation(
            reservation_id=reservation_id,
            driver_id=driver_id,
            new_start_dt=start_dt,
            new_end_dt=end_dt,
            new_vehicle_id=payload.get("vehicleId"),
            now_dt=now_dt,
        )

    # US-20: Cancel an existing reservation
    def cancel_reservation(self, actor_id: str, actor_role: str, reservation_id: str) -> Dict[str, Any]:
        return self.repo.cancel_reservation(
            reservation_id=reservation_id,
            actor_id=actor_id,
            actor_role=actor_role,
            now_iso=to_iso(utc_now()),
            new_status="Cancelled",
        )

    # US-18: Release reservation when driver misses check-in
    def release_no_show_admin(self, admin_id: str, reservation_id: str) -> Dict[str, Any]:
        return self.repo.cancel_reservation(
            reservation_id=reservation_id,
            actor_id=admin_id,
            actor_role="ADMIN",
            now_iso=to_iso(utc_now()),
            new_status="Expired",
        )

    def run_no_show_expiry(self, reference_now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        return self.repo.expire_no_shows(reference_now or utc_now())

    def list_driver_reservations(self, driver_id: str) -> List[Dict[str, Any]]:
        return self.repo.list_for_driver(driver_id)

    def list_all_reservations_admin(self, status: str = "", page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        return self.repo.list_all(status=status, page=page, page_size=page_size)
