"""Station Service — Station/Charger CRUD, Search & Filtering, Flagging, History (US-07..15, US-30)."""

import sqlite3
import uuid
from typing import Any, Dict, List, Optional

from backend.adapters.maps_adapter import MapsAdapter
from backend.repositories.station_repo import StationRepository
from backend.validators import (
    ValidationError,
    require_non_empty_str,
    to_iso,
    utc_now,
    validate_charger_status,
    validate_charging_type,
    validate_connector_type,
    validate_coordinates,
    validate_positive_float,
)


class StationService:
    def __init__(self, station_repo: StationRepository, maps_adapter: MapsAdapter):
        self.repo = station_repo
        self.maps = maps_adapter

    # US-07: Create, update, delete charging stations
    def list_stations_admin(self, query: str = "", include_deleted: bool = False, page: int = 1, page_size: int = 50) -> Dict[str, Any]:
        return self.repo.list_stations(include_deleted=include_deleted, query=query, page=page, page_size=page_size)

    def create_station(self, admin_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = require_non_empty_str(payload.get("name"), "اسم المحطة", 140)
        address = require_non_empty_str(payload.get("address"), "العنوان", 240)
        city = require_non_empty_str(payload.get("city", "الرياض"), "المدينة", 80)
        lat, lng = validate_coordinates(payload.get("latitude"), payload.get("longitude"))
        operating_hours = require_non_empty_str(payload.get("operatingHours", "24/7"), "ساعات العمل", 60)
        station_id = f"stn-{uuid.uuid4().hex[:10]}"
        return self.repo.create_station(
            station_id, name, address, city, lat, lng, operating_hours, admin_id, to_iso(utc_now())
        )

    def update_station(self, admin_id: str, station_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        name = require_non_empty_str(payload.get("name"), "اسم المحطة", 140)
        address = require_non_empty_str(payload.get("address"), "العنوان", 240)
        city = require_non_empty_str(payload.get("city", "الرياض"), "المدينة", 80)
        lat, lng = validate_coordinates(payload.get("latitude"), payload.get("longitude"))
        operating_hours = require_non_empty_str(payload.get("operatingHours", "24/7"), "ساعات العمل", 60)
        updated = self.repo.update_station(
            station_id, name, address, city, lat, lng, operating_hours, admin_id, to_iso(utc_now())
        )
        if not updated:
            raise ValidationError("المحطة غير موجودة", 404)
        return updated

    def delete_station(self, admin_id: str, station_id: str) -> Dict[str, Any]:
        try:
            ok = self.repo.soft_delete_station(station_id, admin_id, to_iso(utc_now()))
        except ValueError as exc:
            raise ValidationError(str(exc), 409)
        if not ok:
            raise ValidationError("المحطة غير موجودة", 404)
        return {"deleted": True, "stationId": station_id}

    # US-08: Register individual charger ports
    def create_charger(self, admin_id: str, station_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        port_code = require_non_empty_str(payload.get("portCode"), "رمز المنفذ", 40).upper()
        connector_type = validate_connector_type(payload.get("connectorType"))
        charging_type = validate_charging_type(payload.get("chargingType"))
        power_kw = validate_positive_float(payload.get("powerKw", 50.0), "القدرة (kW)", min_val=3.0, max_val=500.0)
        price_per_kwh = validate_positive_float(
            payload.get("pricePerKWh"), "السعر لكل kWh", min_val=0.1, max_val=50.0
        )
        status = validate_charger_status(payload.get("status", "Available"))
        charger_id = f"chg-{uuid.uuid4().hex[:10]}"
        try:
            return self.repo.create_charger(
                charger_id,
                station_id,
                port_code,
                connector_type,
                charging_type,
                power_kw,
                price_per_kwh,
                status,
                admin_id,
                to_iso(utc_now()),
            )
        except sqlite3.IntegrityError:
            raise ValidationError("رمز المنفذ (Port Code) مستخدم مسبقاً", 409)
        except ValueError as exc:
            raise ValidationError(str(exc), 404)

    # US-09: Update charger specifications and pricing
    def update_charger(self, admin_id: str, charger_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        connector_type = validate_connector_type(payload.get("connectorType"))
        charging_type = validate_charging_type(payload.get("chargingType"))
        power_kw = validate_positive_float(payload.get("powerKw", 50.0), "القدرة (kW)", min_val=3.0, max_val=500.0)
        price_per_kwh = validate_positive_float(
            payload.get("pricePerKWh"), "السعر لكل kWh", min_val=0.1, max_val=50.0
        )
        updated = self.repo.update_charger(
            charger_id, connector_type, charging_type, power_kw, price_per_kwh, admin_id, to_iso(utc_now())
        )
        if not updated:
            raise ValidationError("الشاحن غير موجود", 404)
        return updated

    # US-10: Maintain charger status
    def update_charger_status(self, admin_id: str, charger_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        status = validate_charger_status(payload.get("status"))
        is_flagged = payload.get("isFlagged")
        flag_reason = payload.get("flagReason")
        if is_flagged is not None:
            is_flagged = bool(is_flagged)
        updated = self.repo.update_charger_status(
            charger_id,
            status,
            admin_id,
            "ADMIN",
            to_iso(utc_now()),
            is_flagged=is_flagged,
            flag_reason=flag_reason,
        )
        if not updated:
            raise ValidationError("الشاحن غير موجود", 404)
        return updated

    # US-30: Manage flagged and out-of-service chargers
    def flag_charger(self, admin_id: str, charger_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        flagged = bool(payload.get("isFlagged", True))
        reason = str(payload.get("flagReason") or "").strip()[:200] or None
        status = "OutOfService" if flagged else "Available"
        updated = self.repo.update_charger_status(
            charger_id,
            status,
            admin_id,
            "ADMIN",
            to_iso(utc_now()),
            is_flagged=flagged,
            flag_reason=reason if flagged else None,
        )
        if not updated:
            raise ValidationError("الشاحن غير موجود", 404)
        return updated

    def list_flagged_chargers(self) -> List[Dict[str, Any]]:
        return self.repo.list_flagged_or_out_of_service_chargers()

    # US-11: Maintain historical station and charger records
    def list_history(self, entity_type: str = "", entity_id: str = "", limit: int = 100) -> List[Dict[str, Any]]:
        return self.repo.list_history(entity_type=entity_type, entity_id=entity_id, limit=limit)

    def list_all_chargers(self) -> List[Dict[str, Any]]:
        return self.repo.list_all_active_chargers()

    # US-12, US-13, US-14, US-15: Search, filter, details, and real-time/simulated availability
    def search_stations(
        self,
        lat: Optional[float] = None,
        lng: Optional[float] = None,
        query: str = "",
        max_distance_km: Optional[float] = None,
        connector_type: Optional[str] = None,
        charging_type: Optional[str] = None,
        max_price: Optional[float] = None,
        available_only: bool = False,
    ) -> Dict[str, Any]:
        user_lat, user_lng = self.maps.normalize_coords(lat, lng)
        raw = self.repo.list_stations(include_deleted=False, query=query, page=1, page_size=200)["items"]

        results = []
        for st in raw:
            distance_km = self.maps.haversine_km(user_lat, user_lng, st["latitude"], st["longitude"])
            if max_distance_km is not None and distance_km > max_distance_km:
                continue

            matching_chargers = []
            for ch in st["chargers"]:
                if connector_type and ch["connectorType"] != connector_type:
                    continue
                if charging_type and ch["chargingType"] != charging_type:
                    continue
                if max_price is not None and ch["pricePerKWh"] > max_price:
                    continue
                if available_only and ch["status"] != "Available":
                    continue
                matching_chargers.append(ch)

            # If any charger-level filter is active and no charger matched, exclude station
            if (connector_type or charging_type or max_price is not None or available_only) and not matching_chargers:
                continue

            all_chargers = st["chargers"]
            available_count = sum(1 for c in all_chargers if c["status"] == "Available")
            min_price = min((c["pricePerKWh"] for c in all_chargers), default=0.0)
            connectors = sorted({c["connectorType"] for c in all_chargers})

            enriched = {
                **st,
                "distanceKm": distance_km,
                "estimatedDriveMinutes": self.maps.estimate_drive_minutes(distance_km),
                "availableChargers": available_count,
                "totalChargers": len(all_chargers),
                "minPricePerKWh": min_price,
                "supportedConnectors": connectors,
                "matchingChargersCount": len(matching_chargers),
                "chargers": matching_chargers if (connector_type or charging_type or max_price is not None or available_only) else all_chargers,
            }
            results.append(enriched)

        results.sort(key=lambda item: item["distanceKm"])
        return {
            "userLocation": {"latitude": user_lat, "longitude": user_lng},
            "bounds": self.maps.build_map_bounds(results),
            "total": len(results),
            "stations": results,
        }

    def get_station_details(self, station_id: str, lat: Optional[float] = None, lng: Optional[float] = None) -> Dict[str, Any]:
        st = self.repo.get_station(station_id)
        if not st:
            raise ValidationError("المحطة غير موجودة", 404)
        user_lat, user_lng = self.maps.normalize_coords(lat, lng)
        dist = self.maps.haversine_km(user_lat, user_lng, st["latitude"], st["longitude"])
        st["distanceKm"] = dist
        st["estimatedDriveMinutes"] = self.maps.estimate_drive_minutes(dist)
        st["availableChargers"] = sum(1 for c in st["chargers"] if c["status"] == "Available")
        st["totalChargers"] = len(st["chargers"])
        return st
