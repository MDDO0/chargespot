"""Charging Service — Check-in, Simulated IoT Telemetry, Auto-Stop, Cost Calc, History (US-21..23, US-25, US-35)."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from backend.adapters.iot_adapter import IoTAdapter
from backend.repositories.charging_repo import ChargingRepository
from backend.repositories.reservation_repo import ReservationRepository
from backend.repositories.station_repo import StationRepository
from backend.validators import ValidationError, to_iso, utc_now


class ChargingService:
    def __init__(
        self,
        charging_repo: ChargingRepository,
        reservation_repo: ReservationRepository,
        station_repo: StationRepository,
        iot_adapter: IoTAdapter,
    ):
        self.repo = charging_repo
        self.reservation_repo = reservation_repo
        self.station_repo = station_repo
        self.iot_adapter = iot_adapter

    # US-21: Check in to start a charging session (by reservationId, bookingCode, or scanned charger portCode!)
    def check_in_and_start(self, driver_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        reservation_id = payload.get("reservationId")
        booking_code = payload.get("bookingCode")
        port_code = payload.get("portCode")

        if not reservation_id and booking_code:
            res = self.reservation_repo.get_by_booking_code(booking_code)
            if not res or res["driverId"] != driver_id:
                raise ValidationError("لم يتم العثور على حجز مطابق لهذا الرمز في حسابك", 404)
            reservation_id = res["reservationId"]

        if not reservation_id and port_code:
            charger = self.station_repo.get_charger_by_port_code(port_code)
            if not charger:
                raise ValidationError("لم يتم العثور على شاحن بهذا الرمز (QR / Port Code)", 404)
            my_res = self.reservation_repo.list_for_driver(driver_id)
            match = next(
                (r for r in my_res if r["chargerId"] == charger["chargerId"] and r["status"] == "Confirmed" and not r["sessionId"]),
                None,
            )
            if not match:
                raise ValidationError(
                    f"لا يوجد لديك حجز مؤكد نشط على الشاحن ({charger['portCode']}) — يرجى الحجز أولاً", 404
                )
            reservation_id = match["reservationId"]

        if not reservation_id:
            raise ValidationError("يرجى تحديد الحجز أو مسح رمز الشاحن لبدء الجلسة")

        return self.repo.start_session_atomic(reservation_id, driver_id, to_iso(utc_now()))

    def get_active_session(self, driver_id: str) -> Optional[Dict[str, Any]]:
        return self.repo.get_active_session_for_driver(driver_id)

    def get_session_for_driver(self, driver_id: str, session_id: str) -> Dict[str, Any]:
        sess = self.repo.get_session(session_id)
        if not sess or sess["driverId"] != driver_id:
            raise ValidationError("جلسة الشحن غير موجودة", 404)
        return sess

    # US-22 & US-23: End session (automatic or manual trigger / demo fast-forward)
    def end_session(
        self, driver_id: str, session_id: str, energy_delta_kwh: float = 0.0, reason: str = "DRIVER_STOPPED"
    ) -> Dict[str, Any]:
        sess = self.repo.get_session(session_id)
        if not sess or sess["driverId"] != driver_id:
            raise ValidationError("جلسة الشحن غير موجودة", 404)
        if sess["status"] != "Active":
            return sess
        # Ensure at least small energy delivered if stopped immediately in demo
        delta = max(0.0, float(energy_delta_kwh))
        if sess["energyKWh"] + delta <= 0.0:
            delta = 1.5
        updated = self.repo.add_energy_and_maybe_end(
            session_id, delta, to_iso(utc_now()), force_end_reason=reason
        )
        return updated

    # US-35: Ingest simulated IoT sensor input for charger status & energy readings
    def process_iot_telemetry(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        normalized = self.iot_adapter.validate_telemetry(payload)
        charger = None
        if normalized["chargerId"]:
            charger = self.station_repo.get_charger(normalized["chargerId"])
        elif normalized["portCode"]:
            charger = self.station_repo.get_charger_by_port_code(normalized["portCode"])
        if not charger:
            raise ValidationError("الشاحن المحدد في رسالة IoT غير موجود", 404)

        now_iso = to_iso(utc_now())
        event = self.repo.log_iot_event(
            charger["chargerId"],
            normalized["reportedStatus"],
            normalized["energyDeltaKWh"],
            normalized["powerKw"],
            normalized["sensorFault"],
            now_iso,
        )

        updated_session = None
        active_session = self.repo.get_active_session_for_charger(charger["chargerId"])

        if normalized["sensorFault"]:
            # Hardware fault reported by IoT sensor -> flag charger & halt active session safely
            if active_session:
                updated_session = self.repo.add_energy_and_maybe_end(
                    active_session["sessionId"],
                    normalized["energyDeltaKWh"],
                    now_iso,
                    force_end_reason="IOT_SENSOR_FAULT",
                )
            updated_charger = self.station_repo.update_charger_status(
                charger["chargerId"],
                "OutOfService",
                actor_id="IOT-SIMULATOR",
                actor_role="IOT",
                now_iso=now_iso,
                is_flagged=True,
                flag_reason=normalized["sensorFault"],
                heartbeat=True,
            )
        else:
            if active_session and normalized["energyDeltaKWh"] >= 0:
                updated_session = self.repo.add_energy_and_maybe_end(
                    active_session["sessionId"],
                    normalized["energyDeltaKWh"],
                    now_iso,
                )
            # Only overwrite status if session did not just auto-complete & set it cleanly
            if updated_session and updated_session["status"] == "Completed":
                updated_charger = self.station_repo.get_charger(charger["chargerId"])
            else:
                updated_charger = self.station_repo.update_charger_status(
                    charger["chargerId"],
                    normalized["reportedStatus"],
                    actor_id="IOT-SIMULATOR",
                    actor_role="IOT",
                    now_iso=now_iso,
                    heartbeat=True,
                )

        return {
            "event": event,
            "charger": updated_charger,
            "session": updated_session,
        }

    # Background scheduler tick: advance active sessions using simulated IoT power & auto-stop (US-22, US-35)
    def tick_active_sessions(self, elapsed_seconds: float = 5.0, now_dt: Optional[datetime] = None) -> List[Dict[str, Any]]:
        now_iso = to_iso(now_dt or utc_now())
        active_sessions = self.repo.list_active_sessions()
        updated = []
        for sess in active_sessions:
            # Accelerated demo rate so user sees real kWh & cost rise smoothly (e.g. ~1.5-3.5 kWh per 5s tick)
            power_kw = float(sess["powerKw"])
            simulated_delta = round(max(0.4, (power_kw / 60.0) * (elapsed_seconds / 2.5)), 3)
            res = self.repo.add_energy_and_maybe_end(sess["sessionId"], simulated_delta, now_iso)
            if res:
                updated.append(res)
        return updated

    # US-25: Driver reservation and charging history
    def get_driver_history(self, driver_id: str) -> Dict[str, Any]:
        reservations = self.reservation_repo.list_for_driver(driver_id)
        sessions = self.repo.list_sessions_for_driver(driver_id)
        total_kwh = round(sum(s["energyKWh"] for s in sessions), 2)
        total_spent = round(sum(s["totalCost"] for s in sessions if s["isPaid"]), 2)
        return {
            "summary": {
                "totalReservations": len(reservations),
                "totalSessions": len(sessions),
                "totalEnergyKWh": total_kwh,
                "totalPaid": total_spent,
            },
            "reservations": reservations,
            "sessions": sessions,
        }

    def list_recent_iot_events(self, limit: int = 30) -> List[Dict[str, Any]]:
        return self.repo.list_recent_iot_events(limit=limit)
