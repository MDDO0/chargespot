"""IoT Adapter — validates and normalizes simulated IoT charger telemetry (Figure 6, US-35)."""

from typing import Any, Dict, Optional

from backend import config
from backend.validators import ValidationError, validate_charger_status


class IoTAdapter:
    """Validates telemetry from simulated IoT sensors (designed for real hardware swap later)."""

    @staticmethod
    def validate_telemetry(payload: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            raise ValidationError("بيانات حساس IoT يجب أن تكون كائن JSON صالح")

        charger_id = payload.get("chargerId")
        port_code = payload.get("portCode")
        if not charger_id and not port_code:
            raise ValidationError("يجب تحديد معرف الشاحن (chargerId) أو رمز المنفذ (portCode)")

        reported_status = payload.get("status")
        if reported_status is not None:
            reported_status = validate_charger_status(reported_status)

        energy_delta = payload.get("energyDeltaKWh", 0.0)
        try:
            energy_delta = float(energy_delta)
        except (TypeError, ValueError):
            raise ValidationError("قراءة الطاقة (energyDeltaKWh) يجب أن تكون رقماً")
        if energy_delta < 0 or energy_delta > 500:
            raise ValidationError("قراءة الطاقة خارج النطاق المقبول (0 - 500 kWh)")

        power_kw: Optional[float] = payload.get("powerKw")
        if power_kw is not None:
            try:
                power_kw = float(power_kw)
            except (TypeError, ValueError):
                raise ValidationError("قراءة القدرة (powerKw) يجب أن تكون رقماً")
            if power_kw < 0 or power_kw > 1000:
                raise ValidationError("قراءة القدرة خارج النطاق المقبول")

        sensor_fault = payload.get("sensorFault")
        if sensor_fault is not None:
            sensor_fault = str(sensor_fault).strip()[:200] or None

        # If a hardware fault is reported, automatically normalize status to OutOfService
        if sensor_fault and not reported_status:
            reported_status = "OutOfService"

        if reported_status is None:
            reported_status = "Occupied" if energy_delta > 0 else "Available"

        if reported_status not in config.VALID_CHARGER_STATUSES:
            raise ValidationError("حالة الشاحن القادمة من حساس IoT غير صالحة")

        return {
            "chargerId": charger_id,
            "portCode": port_code,
            "reportedStatus": reported_status,
            "energyDeltaKWh": round(energy_delta, 4),
            "powerKw": round(power_kw, 2) if power_kw is not None else None,
            "sensorFault": sensor_fault,
        }
