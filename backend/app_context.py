"""Application Context — wires Data Access, Integration Adapters, and Business Services (Figure 6)."""

from pathlib import Path
from typing import Optional

from backend.adapters.iot_adapter import IoTAdapter
from backend.adapters.maps_adapter import MapsAdapter
from backend.adapters.payment_adapter import PaymentAdapter
from backend.database import DatabaseManager
from backend.repositories.account_repo import AccountRepository
from backend.repositories.charging_repo import ChargingRepository
from backend.repositories.reporting_repo import ReportingRepository
from backend.repositories.reservation_repo import ReservationRepository
from backend.repositories.station_repo import StationRepository
from backend.services.account_service import AccountService
from backend.services.charging_service import ChargingService
from backend.services.payment_service import PaymentService
from backend.services.reporting_service import ReportingService
from backend.services.reservation_service import ReservationService
from backend.services.station_service import StationService


class ChargeSpotApp:
    """Centralized layered container — easy to test and deploy."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        backup_dir: Optional[Path] = None,
        seed_if_empty: bool = True,
    ):
        # 3. Data Access Layer
        self.db = DatabaseManager(db_path=db_path, backup_dir=backup_dir)
        self.db.initialize(seed_if_empty=seed_if_empty)

        self.account_repo = AccountRepository(self.db)
        self.station_repo = StationRepository(self.db)
        self.reservation_repo = ReservationRepository(self.db)
        self.charging_repo = ChargingRepository(self.db)
        self.reporting_repo = ReportingRepository(self.db)

        # Integration Adapters
        self.maps_adapter = MapsAdapter()
        self.payment_adapter = PaymentAdapter()
        self.iot_adapter = IoTAdapter()

        # 2. Business Logic Layer (6 Logical Services from Figure 6)
        self.account_service = AccountService(self.account_repo, self.payment_adapter)
        self.station_service = StationService(self.station_repo, self.maps_adapter)
        self.reservation_service = ReservationService(
            self.reservation_repo, self.station_repo, self.account_repo
        )
        self.charging_service = ChargingService(
            self.charging_repo, self.reservation_repo, self.station_repo, self.iot_adapter
        )
        self.payment_service = PaymentService(
            self.charging_repo, self.account_repo, self.payment_adapter
        )
        self.reporting_service = ReportingService(self.reporting_repo)
