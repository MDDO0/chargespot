"""Maps Adapter — location queries, Haversine distance, and map bounds (Figure 6, US-12..13)."""

import math
from typing import Dict, List, Tuple

# Default location: Imam Mohammad Ibn Saud Islamic University, Riyadh
DEFAULT_LAT = 24.8129
DEFAULT_LNG = 46.7014


class MapsAdapter:
    """Provides distance calculations and map coordinates for charging stations."""

    @staticmethod
    def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        r = 6371.0
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        dphi = math.radians(lat2 - lat1)
        dlambda = math.radians(lng2 - lng1)
        a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
        c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
        return round(r * c, 2)

    @staticmethod
    def estimate_drive_minutes(distance_km: float) -> int:
        # Average urban speed ~42 km/h in Riyadh
        return max(1, int(round((distance_km / 42.0) * 60.0)))

    @staticmethod
    def normalize_coords(lat: float = None, lng: float = None) -> Tuple[float, float]:
        if lat is None or lng is None:
            return DEFAULT_LAT, DEFAULT_LNG
        return float(lat), float(lng)

    @staticmethod
    def build_map_bounds(stations: List[Dict]) -> Dict[str, float]:
        if not stations:
            return {
                "minLat": DEFAULT_LAT - 0.05,
                "maxLat": DEFAULT_LAT + 0.05,
                "minLng": DEFAULT_LNG - 0.05,
                "maxLng": DEFAULT_LNG + 0.05,
            }
        lats = [s["latitude"] for s in stations]
        lngs = [s["longitude"] for s in stations]
        return {
            "minLat": min(lats) - 0.015,
            "maxLat": max(lats) + 0.015,
            "minLng": min(lngs) - 0.015,
            "maxLng": max(lngs) + 0.015,
        }
