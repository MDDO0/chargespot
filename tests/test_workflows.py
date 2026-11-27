"""Comprehensive Automated Workflow & Integrity Tests (US-40, US-36, US-37, US-38)."""

import concurrent.futures
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path

from backend.api_server import create_server
from backend.app_context import ChargeSpotApp
from backend.validators import to_iso, utc_now


class ChargeSpotWorkflowTests(unittest.TestCase):
    """End-to-end verification of ChargeSpot's 40 User Stories over the real HTTP REST API."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(cls._tmpdir.name)
        cls.app = ChargeSpotApp(
            db_path=tmp_path / "test_chargespot.db",
            backup_dir=tmp_path / "backups",
            seed_if_empty=True,
        )
        cls.server, _, _ = create_server(app=cls.app, host="127.0.0.1", port=0, enable_scheduler=False)
        cls.port = cls.server.server_address[1]
        cls.base_url = f"http://127.0.0.1:{cls.port}"
        cls._thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls._thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls._tmpdir.cleanup()

    def _req(self, method: str, path: str, body=None, token: str = None, extra_headers: dict = None):
        url = f"{self.base_url}{path}"
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if extra_headers:
            headers.update(extra_headers)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read().decode("utf-8")
                ctype = resp.headers.get("Content-Type", "")
                parsed = json.loads(raw) if "application/json" in ctype else raw
                return resp.status, parsed
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
            except Exception:
                parsed = {"raw": raw}
            return err.code, parsed

    def test_01_auth_rbac_profile_vehicle_payment_method(self):
        # US-01: Register new driver
        status, reg = self._req(
            "POST",
            "/api/auth/register",
            {"name": "متعب العبدالواحد", "email": "muteb@test.sa", "password": "Password123", "phone": "0550001122"},
        )
        self.assertEqual(status, 201)
        driver_token = reg["token"]

        # US-02: Invalid login rejected
        status, _ = self._req("POST", "/api/auth/login", {"email": "muteb@test.sa", "password": "wrong"})
        self.assertEqual(status, 401)

        # US-38: Driver cannot access admin endpoints
        status, _ = self._req("GET", "/api/admin/dashboard", token=driver_token)
        self.assertEqual(status, 403)

        # US-04: Update driver profile
        status, prof = self._req(
            "PUT", "/api/driver/profile", {"name": "متعب عبدالله", "phone": "0559998877"}, token=driver_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(prof["name"], "متعب عبدالله")

        # US-05: Add & update vehicle
        status, veh = self._req(
            "POST",
            "/api/driver/vehicles",
            {
                "make": "بي واي دي",
                "model": "Seal",
                "plateNumber": "ق ر س 1234",
                "connectorType": "CCS2",
                "batteryCapacityKWh": 82.5,
                "currentSocPercent": 40,
            },
            token=driver_token,
        )
        self.assertEqual(status, 201)
        self.assertEqual(veh["connectorType"], "CCS2")

        # US-06: Save tokenized payment method (never raw PAN stored)
        status, pm = self._req(
            "POST",
            "/api/driver/payment-method",
            {"brand": "مدى", "cardNumber": "4111222233339876", "expiry": "12/29"},
            token=driver_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(pm["last4"], "9876")
        self.assertTrue(pm["token"].startswith("tok_"))

    def test_02_admin_station_charger_crud_and_history(self):
        # US-03: Admin login
        status, adm = self._req("POST", "/api/auth/admin/login", {"email": "admin@chargespot.sa", "password": "Admin@123"})
        self.assertEqual(status, 200)
        admin_token = adm["token"]

        # US-07: Create station
        status, st = self._req(
            "POST",
            "/api/admin/stations",
            {
                "name": "محطة اختبارية — طريق الملك سلمان",
                "address": "الرياض، حي الياسمين",
                "city": "الرياض",
                "latitude": 24.835,
                "longitude": 46.665,
                "operatingHours": "24/7",
            },
            token=admin_token,
        )
        self.assertEqual(status, 201)
        station_id = st["stationId"]

        # US-08: Register charger port
        status, chg = self._req(
            "POST",
            f"/api/admin/stations/{station_id}/chargers",
            {
                "portCode": "TEST-DC-99",
                "connectorType": "CCS2",
                "chargingType": "DC",
                "powerKw": 150,
                "pricePerKWh": 1.5,
                "status": "Available",
            },
            token=admin_token,
        )
        self.assertEqual(status, 201)
        charger_id = chg["chargerId"]

        # US-09: Update price & specs
        status, updated = self._req(
            "PUT",
            f"/api/admin/chargers/{charger_id}",
            {"connectorType": "CCS2", "chargingType": "DC", "powerKw": 180, "pricePerKWh": 1.75},
            token=admin_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["pricePerKWh"], 1.75)

        # US-10 & US-30: Flag charger -> OutOfService & verify flagged list
        status, flagged = self._req(
            "PATCH",
            f"/api/admin/chargers/{charger_id}/flag",
            {"isFlagged": True, "flagReason": "فحص دوري للمقبض"},
            token=admin_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(flagged["status"], "OutOfService")
        status, flagged_list = self._req("GET", "/api/admin/chargers/flagged", token=admin_token)
        self.assertTrue(any(c["chargerId"] == charger_id for c in flagged_list["chargers"]))

        # Restore back to Available
        status, restored = self._req(
            "PATCH",
            f"/api/admin/chargers/{charger_id}/flag",
            {"isFlagged": False},
            token=admin_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(restored["status"], "Available")

        # US-11: Historical records exist
        status, hist = self._req("GET", f"/api/admin/history?entityId={charger_id}", token=admin_token)
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(hist["history"]), 3)

    def test_03_search_filter_and_concurrent_reservation_protection(self):
        # Login two drivers
        _, d1 = self._req("POST", "/api/auth/login", {"email": "driver@chargespot.sa", "password": "Driver@123"})
        _, d2 = self._req("POST", "/api/auth/login", {"email": "meshal@chargespot.sa", "password": "Driver@123"})
        t1, t2 = d1["token"], d2["token"]

        # US-12 & US-13: Search & filter by connector & price
        status, res = self._req(
            "GET", "/api/stations/search?lat=24.8129&lng=46.7014&connectorType=CCS2&maxPrice=1.7&availableOnly=true"
        )
        self.assertEqual(status, 200)
        self.assertGreater(res["total"], 0)

        # Incompatible connector rejected (veh-0002 is Type2, chg-0001 is CCS2)
        now = utc_now()
        start_iso = to_iso(now + timedelta(minutes=10))
        end_iso = to_iso(now + timedelta(minutes=70))
        status, err = self._req(
            "POST",
            "/api/reservations",
            {"vehicleId": "veh-0002", "chargerId": "chg-0001", "startTime": start_iso, "endTime": end_iso},
            token=t1,
        )
        self.assertEqual(status, 400)
        self.assertIn("غير متوافق", err["error"])

        # US-16 & US-17: Concurrent double-booking race test — EXACTLY ONE succeeds, the other gets 409!
        def attempt_book(token, vehicle_id):
            return self._req(
                "POST",
                "/api/reservations",
                {"vehicleId": vehicle_id, "chargerId": "chg-0001", "startTime": start_iso, "endTime": end_iso},
                token=token,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(attempt_book, t1, "veh-0001")
            f2 = pool.submit(attempt_book, t2, "veh-0003")
            s1, r1 = f1.result()
            s2, r2 = f2.result()

        statuses = sorted([s1, s2])
        self.assertEqual(statuses, [201, 409], f"Expected one 201 and one 409, got {statuses}")

        winner_token, winner_res = (t1, r1["reservation"]) if s1 == 201 else (t2, r2["reservation"])
        res_id = winner_res["reservationId"]

        # US-19: Modify reservation
        new_start = to_iso(now + timedelta(minutes=15))
        new_end = to_iso(now + timedelta(minutes=80))
        status, mod = self._req(
            "PUT",
            f"/api/reservations/{res_id}",
            {"startTime": new_start, "endTime": new_end},
            token=winner_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(mod["startTime"], new_start)

        # US-20: Cancel reservation releases charger back to Available
        status, cancelled = self._req("POST", f"/api/reservations/{res_id}/cancel", {}, token=winner_token)
        self.assertEqual(status, 200)
        self.assertEqual(cancelled["status"], "Cancelled")
        chg = self.app.station_repo.get_charger("chg-0001")
        self.assertEqual(chg["status"], "Available")

    def test_04_checkin_iot_autostop_frozen_rate_payment_and_noshow(self):
        _, d1 = self._req("POST", "/api/auth/login", {"email": "driver@chargespot.sa", "password": "Driver@123"})
        _, adm = self._req("POST", "/api/auth/admin/login", {"email": "admin@chargespot.sa", "password": "Admin@123"})
        driver_token, admin_token = d1["token"], adm["token"]

        # Book chg-0004 (CCS2, 1.65 SAR/kWh)
        now = utc_now()
        status, booked = self._req(
            "POST",
            "/api/reservations",
            {
                "vehicleId": "veh-0001",
                "chargerId": "chg-0004",
                "startTime": to_iso(now),
                "endTime": to_iso(now + timedelta(minutes=60)),
            },
            token=driver_token,
        )
        self.assertEqual(status, 201)
        res = booked["reservation"]
        self.assertIn("digitalBookingConfirmation", booked)

        # US-21: Check-in via charger QR / portCode
        status, sess = self._req("POST", "/api/sessions/checkin", {"portCode": "ROSHN-DC-01"}, token=driver_token)
        self.assertEqual(status, 201)
        session_id = sess["sessionId"]
        frozen_rate = sess["appliedRatePerKWh"]
        self.assertEqual(frozen_rate, 1.65)

        # Change charger price mid-session -> session must preserve frozen appliedRatePerKWh (Figure 9)!
        status, _ = self._req(
            "PUT",
            "/api/admin/chargers/chg-0004",
            {"connectorType": "CCS2", "chargingType": "DC", "powerKw": 180, "pricePerKWh": 2.50},
            token=admin_token,
        )
        self.assertEqual(status, 200)

        # US-35 & US-22: Send simulated IoT energy telemetry that hits target energy -> Auto-End!
        target_kwh = sess["targetEnergyKWh"]
        status, iot_res = self._req(
            "POST",
            "/api/iot/telemetry",
            {"chargerId": "chg-0004", "status": "Occupied", "energyDeltaKWh": target_kwh + 5.0},
            extra_headers={"X-IoT-Sensor-Key": "CHARGESPOT-IOT-SIM-2026"},
        )
        self.assertEqual(status, 201)
        completed_sess = iot_res["session"]
        self.assertEqual(completed_sess["status"], "Completed")
        self.assertEqual(completed_sess["endReason"], "AUTO_BATTERY_FULL")
        # US-23: Verify frozen rate calculation
        expected_cost = round(completed_sess["energyKWh"] * frozen_rate, 2)
        self.assertEqual(completed_sess["totalCost"], expected_cost)

        # US-24: Simulate failed payment first, then successful retry (multiple payment records, max 1 success)
        status, fail_pay = self._req(
            "POST", f"/api/sessions/{session_id}/pay", {"simulateFailure": True}, token=driver_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(fail_pay["payment"]["status"], "Failed")

        status, ok_pay = self._req(
            "POST", f"/api/sessions/{session_id}/pay", {"simulateFailure": False}, token=driver_token
        )
        self.assertEqual(status, 200)
        self.assertEqual(ok_pay["payment"]["status"], "Succeeded")
        self.assertIsNotNone(ok_pay["digitalPaymentConfirmation"]["confirmationCode"])

        # Second successful payment attempt must be rejected (409)
        status, _ = self._req("POST", f"/api/sessions/{session_id}/pay", {}, token=driver_token)
        self.assertEqual(status, 409)

        # US-18: Test No-Show auto-expiry after 15-min grace period
        past_start = now - timedelta(minutes=25)
        past_end = now + timedelta(minutes=35)
        status, b_ns = self._req(
            "POST",
            "/api/reservations",
            {
                "vehicleId": "veh-0001",
                "chargerId": "chg-0009",
                "startTime": to_iso(past_start),
                "endTime": to_iso(past_end),
            },
            token=driver_token,
        )
        self.assertEqual(status, 201)
        ns_id = b_ns["reservation"]["reservationId"]
        status, exp_res = self._req("POST", "/api/admin/reservations/expire-noshows", {}, token=admin_token)
        self.assertEqual(status, 200)
        self.assertTrue(any(r["reservationId"] == ns_id for r in exp_res["expiredReservations"]))

    def test_05_reports_analytics_and_backup_restore(self):
        _, adm = self._req("POST", "/api/auth/admin/login", {"email": "admin@chargespot.sa", "password": "Admin@123"})
        admin_token = adm["token"]

        # US-26..28, US-31..34
        for ep in [
            "/api/admin/dashboard",
            "/api/admin/analytics/utilization",
            "/api/admin/analytics/trends?days=14",
            "/api/admin/reports?period=daily",
            "/api/admin/reports?period=weekly",
            "/api/admin/reports?period=monthly",
        ]:
            status, payload = self._req("GET", ep, token=admin_token)
            self.assertEqual(status, 200, f"Endpoint {ep} failed: {payload}")

        status, csv_text = self._req("GET", "/api/admin/reports?period=monthly&format=csv", token=admin_token)
        self.assertEqual(status, 200)
        self.assertIn("ChargeSpot Report", csv_text)

        # US-37: Create backup -> mutate -> restore -> verify restored state
        status, bk = self._req("POST", "/api/admin/backups", {"label": "before_mutation"}, token=admin_token)
        self.assertEqual(status, 201)
        bk_file = bk["filename"]

        status, temp_st = self._req(
            "POST",
            "/api/admin/stations",
            {"name": "محطة مؤقتة ستحذف بالاستعادة", "address": "الرياض", "latitude": 24.8, "longitude": 46.7},
            token=admin_token,
        )
        self.assertEqual(status, 201)
        temp_id = temp_st["stationId"]

        status, restored = self._req("POST", f"/api/admin/backups/{bk_file}/restore", {}, token=admin_token)
        self.assertEqual(status, 200)
        self.assertEqual(restored["restoredFrom"], bk_file)
        # Temporary station created after backup must no longer exist!
        self.assertIsNone(self.app.station_repo.get_station(temp_id))

    def test_06_presentation_layers_served_cleanly(self):
        for asset in [
            "/driver/",
            "/driver/styles.css",
            "/driver/app.js",
            "/driver/manifest.json",
            "/admin/",
            "/admin/styles.css",
            "/admin/app.js",
            "/shared/theme.css",
            "/shared/api-client.js",
            "/api/health",
        ]:
            status, body = self._req("GET", asset)
            self.assertEqual(status, 200, f"Asset {asset} failed with status {status}")
            self.assertTrue(len(str(body)) > 50, f"Asset {asset} returned empty body")


if __name__ == "__main__":
    unittest.main(verbosity=2)
