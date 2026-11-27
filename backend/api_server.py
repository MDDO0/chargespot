"""API / Request Handling Layer & Static Presentation Server (Figure 6, US-36, US-38)."""

import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from backend import config
from backend.app_context import ChargeSpotApp
from backend.scheduler import BackgroundScheduler
from backend.security import AuthError, extract_bearer_token, require_role, verify_token
from backend.validators import ValidationError

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("application/javascript", ".js")


def _qs_first(qs: Dict[str, list], key: str, default: Optional[str] = None) -> Optional[str]:
    vals = qs.get(key)
    return vals[0] if vals else default


def _qs_float(qs: Dict[str, list], key: str) -> Optional[float]:
    val = _qs_first(qs, key)
    if val is None or val == "":
        return None
    try:
        return float(val)
    except ValueError:
        raise ValidationError(f"قيمة المعامل ({key}) يجب أن تكون رقماً")


def _qs_int(qs: Dict[str, list], key: str, default: int) -> int:
    val = _qs_first(qs, key)
    if val is None or val == "":
        return default
    try:
        return int(val)
    except ValueError:
        raise ValidationError(f"قيمة المعامل ({key}) يجب أن تكون عدداً صحيحاً")


def make_handler(app: ChargeSpotApp, frontend_dir: Path = config.FRONTEND_DIR):
    class ChargeSpotRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # Concise structured server log
            print(f"[ChargeSpot API] {self.address_string()} - {format % args}")

        def _send_json(self, data: Any, status_code: int = 200) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, text: str, content_type: str, status_code: int = 200, filename: Optional[str] = None) -> None:
            body = text.encode("utf-8-sig" if "csv" in content_type else "utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Dict[str, Any]:
            length_str = self.headers.get("Content-Length", "0")
            try:
                length = int(length_str)
            except ValueError:
                raise ValidationError("ترويسة Content-Length غير صالحة")
            if length <= 0:
                return {}
            if length > 2_000_000:
                raise ValidationError("حجم الطلب كبير جداً", 413)
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                raise ValidationError("محتوى الطلب ليس JSON صالحاً")
            if not isinstance(parsed, dict):
                raise ValidationError("يجب أن يكون جسم الطلب كائن JSON")
            return parsed

        def _authenticate(self) -> Optional[Dict[str, Any]]:
            token = extract_bearer_token(self.headers.get("Authorization"))
            if not token:
                return None
            return verify_token(token)

        def _serve_static(self, path: str) -> None:
            # Landing page redirects cleanly to Driver App or shows portal
            if path in ("/", ""):
                self.send_response(302)
                self.send_header("Location", "/driver/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path == "/driver":
                self.send_response(302)
                self.send_header("Location", "/driver/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if path == "/admin":
                self.send_response(302)
                self.send_header("Location", "/admin/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            rel = unquote(path.lstrip("/"))
            if rel.endswith("/"):
                rel += "index.html"
            target = (frontend_dir / rel).resolve()
            try:
                target.relative_to(frontend_dir.resolve())
            except ValueError:
                self._send_json({"error": "مسار غير مصرح به"}, 403)
                return

            if not target.exists() or not target.is_file():
                self._send_json({"error": "الملف غير موجود"}, 404)
                return

            ctype, _ = mimetypes.guess_type(str(target))
            ctype = ctype or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "application/manifest+json"):
                ctype = f"{ctype}; charset=utf-8"

            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            self._dispatch("GET")

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_PUT(self) -> None:
            self._dispatch("PUT")

        def do_PATCH(self) -> None:
            self._dispatch("PATCH")

        def do_DELETE(self) -> None:
            self._dispatch("DELETE")

        def _dispatch(self, method: str) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)

            if not path.startswith("/api/"):
                if method == "GET":
                    self._serve_static(path)
                else:
                    self._send_json({"error": "الطريقة غير مسموحة"}, 405)
                return

            try:
                self._handle_api(method, path, qs)
            except AuthError as err:
                self._send_json({"error": err.message}, err.status_code)
            except ValidationError as err:
                self._send_json({"error": err.message}, err.status_code)
            except FileNotFoundError as err:
                self._send_json({"error": str(err)}, 404)
            except ValueError as err:
                self._send_json({"error": str(err)}, 400)
            except Exception as exc:
                print(f"[ChargeSpot Server Error] {method} {path}: {exc}")
                self._send_json({"error": "حدث خطأ غير متوقع في الخادم", "details": str(exc)}, 500)

        def _handle_api(self, method: str, path: str, qs: Dict[str, list]) -> None:
            # --- Health & System Policy Info ---
            if method == "GET" and path == "/api/health":
                self._send_json(
                    {
                        "status": "ok",
                        "service": "ChargeSpot Layered Backend API",
                        "policies": {
                            "checkinGracePeriodMinutes": config.CHECKIN_GRACE_PERIOD_MINUTES,
                            "autoStopCondition": "100% Battery OR Reservation End Time (whichever first)",
                            "paymentTiming": config.PAYMENT_TIMING,
                        },
                    }
                )
                return

            # --- Authentication (US-01, US-02, US-03) ---
            if method == "POST" and path == "/api/auth/register":
                res = app.account_service.register_driver(self._read_json_body())
                self._send_json(res, 201)
                return

            if method == "POST" and path == "/api/auth/login":
                res = app.account_service.login_driver(self._read_json_body())
                self._send_json(res, 200)
                return

            if method == "POST" and path == "/api/auth/admin/login":
                res = app.account_service.login_admin(self._read_json_body())
                self._send_json(res, 200)
                return

            # --- Public / Shared Station Search & Details (US-12..15) ---
            if method == "GET" and path == "/api/stations/search":
                res = app.station_service.search_stations(
                    lat=_qs_float(qs, "lat"),
                    lng=_qs_float(qs, "lng"),
                    query=_qs_first(qs, "q", "") or "",
                    max_distance_km=_qs_float(qs, "maxDistanceKm"),
                    connector_type=_qs_first(qs, "connectorType"),
                    charging_type=_qs_first(qs, "chargingType"),
                    max_price=_qs_float(qs, "maxPrice"),
                    available_only=(_qs_first(qs, "availableOnly") == "true"),
                )
                self._send_json(res)
                return

            m = re.fullmatch(r"/api/stations/([^/]+)", path)
            if method == "GET" and m:
                res = app.station_service.get_station_details(
                    m.group(1), lat=_qs_float(qs, "lat"), lng=_qs_float(qs, "lng")
                )
                self._send_json(res)
                return

            # --- Driver Protected Routes (Role = DRIVER) ---
            if path.startswith("/api/driver/") or path.startswith("/api/reservations") or path.startswith("/api/sessions") or re.fullmatch(r"/api/chargers/[^/]+/slots", path):
                claims = require_role(self._authenticate(), "DRIVER")
                driver_id = claims["sub"]

                # US-04: Profile
                if method == "GET" and path == "/api/driver/profile":
                    self._send_json(app.account_service.get_driver_profile(driver_id))
                    return
                if method == "PUT" and path == "/api/driver/profile":
                    self._send_json(app.account_service.update_driver_profile(driver_id, self._read_json_body()))
                    return

                # US-05: Vehicles
                if method == "GET" and path == "/api/driver/vehicles":
                    self._send_json({"vehicles": app.account_service.list_vehicles(driver_id)})
                    return
                if method == "POST" and path == "/api/driver/vehicles":
                    self._send_json(app.account_service.add_vehicle(driver_id, self._read_json_body()), 201)
                    return
                m = re.fullmatch(r"/api/driver/vehicles/([^/]+)", path)
                if m and method == "PUT":
                    self._send_json(app.account_service.update_vehicle(driver_id, m.group(1), self._read_json_body()))
                    return
                if m and method == "DELETE":
                    self._send_json(app.account_service.delete_vehicle(driver_id, m.group(1)))
                    return

                # US-06: Saved Payment Method (tokenized)
                if method == "POST" and path == "/api/driver/payment-method":
                    self._send_json(app.account_service.save_payment_method(driver_id, self._read_json_body()))
                    return
                if method == "DELETE" and path == "/api/driver/payment-method":
                    self._send_json(app.account_service.remove_payment_method(driver_id))
                    return

                # US-25: Driver History
                if method == "GET" and path == "/api/driver/history":
                    self._send_json(app.charging_service.get_driver_history(driver_id))
                    return

                # US-15 / Sequence Diagram Step 1-2: Charger Slots
                m = re.fullmatch(r"/api/chargers/([^/]+)/slots", path)
                if m and method == "GET":
                    res = app.reservation_service.get_available_slots(
                        charger_id=m.group(1),
                        driver_id=driver_id,
                        vehicle_id=_qs_first(qs, "vehicleId"),
                        date_str=_qs_first(qs, "date"),
                    )
                    self._send_json(res)
                    return

                # US-16, 17, 19, 20: Reservations
                if method == "GET" and path == "/api/reservations":
                    self._send_json({"reservations": app.reservation_service.list_driver_reservations(driver_id)})
                    return
                if method == "POST" and path == "/api/reservations":
                    self._send_json(app.reservation_service.create_reservation(driver_id, self._read_json_body()), 201)
                    return
                m = re.fullmatch(r"/api/reservations/([^/]+)", path)
                if m and method == "PUT":
                    self._send_json(app.reservation_service.modify_reservation(driver_id, m.group(1), self._read_json_body()))
                    return
                m = re.fullmatch(r"/api/reservations/([^/]+)/cancel", path)
                if m and method == "POST":
                    self._send_json(app.reservation_service.cancel_reservation(driver_id, "DRIVER", m.group(1)))
                    return

                # US-21..24: Sessions & Post-session Payment
                if method == "GET" and path == "/api/sessions/active":
                    self._send_json({"session": app.charging_service.get_active_session(driver_id)})
                    return
                if method == "POST" and path == "/api/sessions/checkin":
                    self._send_json(app.charging_service.check_in_and_start(driver_id, self._read_json_body()), 201)
                    return
                m = re.fullmatch(r"/api/sessions/([^/]+)", path)
                if m and method == "GET":
                    self._send_json(app.charging_service.get_session_for_driver(driver_id, m.group(1)))
                    return
                m = re.fullmatch(r"/api/sessions/([^/]+)/stop", path)
                if m and method == "POST":
                    body = self._read_json_body()
                    self._send_json(
                        app.charging_service.end_session(
                            driver_id,
                            m.group(1),
                            energy_delta_kwh=float(body.get("energyDeltaKWh", 0.0)),
                            reason=str(body.get("reason") or "DRIVER_STOPPED"),
                        )
                    )
                    return
                m = re.fullmatch(r"/api/sessions/([^/]+)/simulate-complete", path)
                if m and method == "POST":
                    # Fast-forward IoT telemetry to 100% battery auto-stop (US-22 demo helper)
                    sess = app.charging_service.get_session_for_driver(driver_id, m.group(1))
                    remaining = max(1.0, float(sess["targetEnergyKWh"]) - float(sess["energyKWh"]))
                    res = app.charging_service.process_iot_telemetry(
                        {"chargerId": sess["chargerId"], "status": "Occupied", "energyDeltaKWh": remaining}
                    )
                    self._send_json(res["session"] or app.charging_service.get_session_for_driver(driver_id, m.group(1)))
                    return
                m = re.fullmatch(r"/api/sessions/([^/]+)/pay", path)
                if m and method == "POST":
                    self._send_json(
                        app.payment_service.process_session_payment(driver_id, m.group(1), self._read_json_body())
                    )
                    return

                self._send_json({"error": "نقطة النهاية غير موجودة"}, 404)
                return

            # --- IoT Simulator Ingestion Endpoint (US-35) ---
            if method == "POST" and path == "/api/iot/telemetry":
                # Allow either Admin Bearer token or simulated IoT header
                iot_key = self.headers.get("X-IoT-Sensor-Key")
                if iot_key != "CHARGESPOT-IOT-SIM-2026":
                    require_role(self._authenticate(), "ADMIN")
                self._send_json(app.charging_service.process_iot_telemetry(self._read_json_body()), 201)
                return

            # --- Admin Protected Routes (Role = ADMIN — US-03, US-07..11, US-18, US-26..35, US-37..39) ---
            if path.startswith("/api/admin/"):
                claims = require_role(self._authenticate(), "ADMIN")
                admin_id = claims["sub"]

                # US-26: Dashboard Statistics
                if method == "GET" and path == "/api/admin/dashboard":
                    self._send_json(app.reporting_service.get_dashboard())
                    return

                # US-27 & US-34: Utilization & Occupancy
                if method == "GET" and path == "/api/admin/analytics/utilization":
                    self._send_json(app.reporting_service.get_utilization())
                    return

                # US-28: Reservation & Cancellation Trends
                if method == "GET" and path == "/api/admin/analytics/trends":
                    days = _qs_int(qs, "days", 14)
                    self._send_json(app.reporting_service.get_trends(days=days))
                    return

                # US-31, 32, 33: Daily / Weekly / Monthly Usage & Revenue Reports (+ CSV)
                if method == "GET" and path == "/api/admin/reports":
                    period = _qs_first(qs, "period", "daily") or "daily"
                    fmt = _qs_first(qs, "format", "json")
                    if fmt == "csv":
                        csv_data = app.reporting_service.export_report_csv(period)
                        self._send_text(csv_data, "text/csv", 200, filename=f"chargespot_{period}_report.csv")
                    else:
                        self._send_json(app.reporting_service.generate_report(period))
                    return

                # US-07: Stations CRUD
                if method == "GET" and path == "/api/admin/stations":
                    self._send_json(
                        app.station_service.list_stations_admin(
                            query=_qs_first(qs, "q", "") or "",
                            include_deleted=(_qs_first(qs, "includeDeleted") == "true"),
                            page=_qs_int(qs, "page", 1),
                            page_size=_qs_int(qs, "pageSize", 50),
                        )
                    )
                    return
                if method == "POST" and path == "/api/admin/stations":
                    self._send_json(app.station_service.create_station(admin_id, self._read_json_body()), 201)
                    return
                m = re.fullmatch(r"/api/admin/stations/([^/]+)", path)
                if m and method == "PUT":
                    self._send_json(app.station_service.update_station(admin_id, m.group(1), self._read_json_body()))
                    return
                if m and method == "DELETE":
                    self._send_json(app.station_service.delete_station(admin_id, m.group(1)))
                    return

                # US-08, 09, 10, 30: Chargers CRUD, status, flagging
                m = re.fullmatch(r"/api/admin/stations/([^/]+)/chargers", path)
                if m and method == "POST":
                    self._send_json(app.station_service.create_charger(admin_id, m.group(1), self._read_json_body()), 201)
                    return
                if method == "GET" and path == "/api/admin/chargers":
                    self._send_json({"chargers": app.station_service.list_all_chargers()})
                    return
                if method == "GET" and path == "/api/admin/chargers/flagged":
                    self._send_json({"chargers": app.station_service.list_flagged_chargers()})
                    return
                m = re.fullmatch(r"/api/admin/chargers/([^/]+)", path)
                if m and method == "PUT":
                    self._send_json(app.station_service.update_charger(admin_id, m.group(1), self._read_json_body()))
                    return
                m = re.fullmatch(r"/api/admin/chargers/([^/]+)/status", path)
                if m and method == "PATCH":
                    self._send_json(app.station_service.update_charger_status(admin_id, m.group(1), self._read_json_body()))
                    return
                m = re.fullmatch(r"/api/admin/chargers/([^/]+)/flag", path)
                if m and method == "PATCH":
                    self._send_json(app.station_service.flag_charger(admin_id, m.group(1), self._read_json_body()))
                    return

                # US-11: Historical Station & Charger Records
                if method == "GET" and path == "/api/admin/history":
                    self._send_json(
                        {
                            "history": app.station_service.list_history(
                                entity_type=_qs_first(qs, "entityType", "") or "",
                                entity_id=_qs_first(qs, "entityId", "") or "",
                                limit=_qs_int(qs, "limit", 100),
                            )
                        }
                    )
                    return

                # US-29: Manage Driver Accounts
                if method == "GET" and path == "/api/admin/drivers":
                    self._send_json(
                        app.account_service.list_drivers_for_admin(
                            query=_qs_first(qs, "q", "") or "",
                            status=_qs_first(qs, "status", "") or "",
                            page=_qs_int(qs, "page", 1),
                            page_size=_qs_int(qs, "pageSize", 20),
                        )
                    )
                    return
                m = re.fullmatch(r"/api/admin/drivers/([^/]+)/status", path)
                if m and method == "PATCH":
                    self._send_json(app.account_service.update_driver_status_admin(m.group(1), self._read_json_body()))
                    return

                # US-18: Reservations Management & No-Show Release
                if method == "GET" and path == "/api/admin/reservations":
                    self._send_json(
                        app.reservation_service.list_all_reservations_admin(
                            status=_qs_first(qs, "status", "") or "",
                            page=_qs_int(qs, "page", 1),
                            page_size=_qs_int(qs, "pageSize", 50),
                        )
                    )
                    return
                if method == "POST" and path == "/api/admin/reservations/expire-noshows":
                    expired = app.reservation_service.run_no_show_expiry()
                    self._send_json({"expiredCount": len(expired), "expiredReservations": expired})
                    return
                m = re.fullmatch(r"/api/admin/reservations/([^/]+)/release", path)
                if m and method == "POST":
                    self._send_json(app.reservation_service.release_no_show_admin(admin_id, m.group(1)))
                    return

                # US-35: Recent IoT Events
                if method == "GET" and path == "/api/admin/iot/events":
                    self._send_json({"events": app.charging_service.list_recent_iot_events(limit=_qs_int(qs, "limit", 30))})
                    return

                # US-37: Backup & Recovery
                if method == "GET" and path == "/api/admin/backups":
                    self._send_json({"backups": app.db.list_backups()})
                    return
                if method == "POST" and path == "/api/admin/backups":
                    body = self._read_json_body()
                    self._send_json(app.db.create_backup(label=str(body.get("label") or "admin")), 201)
                    return
                m = re.fullmatch(r"/api/admin/backups/([^/]+)/restore", path)
                if m and method == "POST":
                    self._send_json(app.db.restore_backup(unquote(m.group(1))))
                    return

                self._send_json({"error": "نقطة النهاية غير موجودة"}, 404)
                return

            self._send_json({"error": "نقطة النهاية غير موجودة"}, 404)

    return ChargeSpotRequestHandler


def create_server(
    app: Optional[ChargeSpotApp] = None,
    host: str = config.HOST,
    port: int = config.PORT,
    enable_scheduler: bool = True,
) -> Tuple[ThreadingHTTPServer, ChargeSpotApp, Optional[BackgroundScheduler]]:
    app_instance = app or ChargeSpotApp()
    handler_cls = make_handler(app_instance)
    server = ThreadingHTTPServer((host, port), handler_cls)
    scheduler = None
    if enable_scheduler:
        scheduler = BackgroundScheduler(app_instance)
        scheduler.start()
    return server, app_instance, scheduler
