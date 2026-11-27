"""Payment Service — Post-session tokenized payment & digital confirmations (US-23, US-24)."""

from typing import Any, Dict

from backend.adapters.payment_adapter import PaymentAdapter
from backend.repositories.account_repo import AccountRepository
from backend.repositories.charging_repo import ChargingRepository
from backend.validators import ValidationError, to_iso, utc_now


class PaymentService:
    def __init__(
        self,
        charging_repo: ChargingRepository,
        account_repo: AccountRepository,
        payment_adapter: PaymentAdapter,
    ):
        self.charging_repo = charging_repo
        self.account_repo = account_repo
        self.adapter = payment_adapter

    def process_session_payment(self, driver_id: str, session_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        sess = self.charging_repo.get_session(session_id)
        if not sess or sess["driverId"] != driver_id:
            raise ValidationError("جلسة الشحن غير موجودة", 404)
        if sess["status"] != "Completed":
            raise ValidationError("يتم الدفع بعد انتهاء جلسة الشحن وحساب الطاقة المستهلكة", 400)
        if sess["isPaid"]:
            raise ValidationError("تم سداد فاتورة هذه الجلسة مسبقاً", 409)

        driver = self.account_repo.get_driver_by_id(driver_id)
        saved_pm = driver.get("savedPaymentMethod") if driver else None
        token = payload.get("paymentToken") or (saved_pm["token"] if saved_pm else None)
        if not token:
            raise ValidationError("يرجى إضافة وسيلة دفع محفوظة أولاً من صفحة حسابي لإتمام الدفع", 400)

        simulate_failure = bool(payload.get("simulateFailure", False))
        amount = round(float(sess["totalCost"]), 2)
        gw_result = self.adapter.charge_token(token, amount, simulate_failure=simulate_failure)

        now_iso = to_iso(utc_now())
        status = "Succeeded" if gw_result["succeeded"] else "Failed"
        payment = self.charging_repo.record_payment_attempt(
            session_id=session_id,
            driver_id=driver_id,
            amount=amount,
            status=status,
            payment_token_used=token,
            gateway_reference=gw_result.get("gatewayReference"),
            confirmation_code=gw_result.get("confirmationCode"),
            failure_reason=gw_result.get("failureReason"),
            now_iso=now_iso,
        )

        refreshed = self.charging_repo.get_session(session_id)
        confirmation = None
        if status == "Succeeded":
            confirmation = {
                "confirmationCode": payment["confirmationCode"],
                "gatewayReference": payment["gatewayReference"],
                "bookingCode": refreshed["bookingCode"],
                "stationName": refreshed["stationName"],
                "portCode": refreshed["portCode"],
                "vehicleLabel": refreshed["vehicleLabel"],
                "plateNumber": refreshed["plateNumber"],
                "energyKWh": refreshed["energyKWh"],
                "appliedRatePerKWh": refreshed["appliedRatePerKWh"],
                "totalPaid": payment["amount"],
                "currency": "SAR",
                "paidAt": payment["paidAt"],
                "paymentMethod": f"{saved_pm['brand']} •••• {saved_pm['last4']}" if saved_pm else "وسيلة دفع رقمية",
            }

        return {
            "payment": payment,
            "session": refreshed,
            "digitalPaymentConfirmation": confirmation,
        }
