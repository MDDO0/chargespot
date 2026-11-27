"""Background Scheduler — No-Show Expiry (US-18) & Live Simulated IoT Charging Auto-Stop (US-22, US-35)."""

import threading
import time

from backend import config
from backend.app_context import ChargeSpotApp


class BackgroundScheduler:
    def __init__(self, app: ChargeSpotApp, interval_seconds: float = config.SCHEDULER_INTERVAL_SECONDS):
        self.app = app
        self.interval = interval_seconds
        self._stop_event = threading.Event()
        self._thread = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="ChargeSpotScheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        while not self._stop_event.wait(self.interval):
            try:
                self.app.reservation_service.run_no_show_expiry()
                self.app.charging_service.tick_active_sessions(elapsed_seconds=self.interval)
            except Exception as exc:
                print(f"[Scheduler Warning] {exc}")
