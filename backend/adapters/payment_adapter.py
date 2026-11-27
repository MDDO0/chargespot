"""Payment Adapter — tokenized payment gateway simulation (Figure 6, US-06, US-23, US-24)."""

import uuid
from typing import Any, Dict


class PaymentAdapter:
    """Simulates a PCI-compliant payment gateway using tokens only (never raw card details)."""

    @staticmethod
    def tokenize_payment_method(card_brand: str, last4: str, expiry: str) -> Dict[str, str]:
        token = f"tok_{card_brand.lower().replace(' ', '').replace('/', '_')[:8]}_{uuid.uuid4().hex[:10]}"
        return {
            "token": token,
            "brand": card_brand,
            "last4": last4,
            "expiry": expiry,
        }

    @staticmethod
    def charge_token(payment_token: str, amount: float, simulate_failure: bool = False) -> Dict[str, Any]:
        if amount < 0:
            return {
                "succeeded": False,
                "gatewayReference": None,
                "failureReason": "مبلغ الدفع غير صالح",
            }
        if not payment_token:
            return {
                "succeeded": False,
                "gatewayReference": None,
                "failureReason": "لا توجد وسيلة دفع محفوظة صالحة",
            }
        if simulate_failure or "fail" in payment_token.lower():
            return {
                "succeeded": False,
                "gatewayReference": f"GW-FAIL-{uuid.uuid4().hex[:8].upper()}",
                "failureReason": "تعذر تفويض العملية من بوابة الدفع — يمكنك إعادة المحاولة",
            }
        return {
            "succeeded": True,
            "gatewayReference": f"GW-{uuid.uuid4().hex[:10].upper()}",
            "confirmationCode": f"RCPT-{uuid.uuid4().hex[:8].upper()}",
            "failureReason": None,
        }
