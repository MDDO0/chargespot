#!/usr/bin/env python3
"""One-command launcher for ChargeSpot (Shared Layered Backend + Driver Mobile App + Admin Web Dashboard)."""

import socket
import sys

from backend import config
from backend.api_server import create_server


def _get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main() -> None:
    server, _, scheduler = create_server(host=config.HOST, port=config.PORT, enable_scheduler=True)
    local_ip = _get_local_ip()
    print("=" * 68)
    print("  ⚡ ChargeSpot — Electric Vehicle Charging Station Management System")
    print("=" * 68)
    print(f"  Driver Mobile App (PWA):  http://localhost:{config.PORT}/driver/")
    print(f"  Admin Web Dashboard:      http://localhost:{config.PORT}/admin/")
    print(f"  Mobile on Same Wi-Fi:     http://{local_ip}:{config.PORT}/driver/")
    print(f"  REST API Health Check:    http://localhost:{config.PORT}/api/health")
    print("-" * 68)
    print("  Demo Driver Account:      driver@chargespot.sa / Driver@123")
    print("  Demo Admin Account:       admin@chargespot.sa  / Admin@123")
    print("=" * 68)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down ChargeSpot server...")
    finally:
        if scheduler:
            scheduler.stop()
        server.server_close()
        sys.exit(0)


if __name__ == "__main__":
    main()
