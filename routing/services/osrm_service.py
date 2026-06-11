
import logging
import math
import requests
import polyline as polyline_lib

logger = logging.getLogger(__name__)

OSRM_BASE = "http://router.project-osrm.org/route/v1/driving"
OSRM_TIMEOUT = 20  # seconds


class OSRMService:

    @staticmethod
    def get_route(
        start_lat: float,
        start_lon: float,
        end_lat: float,
        end_lon: float,
    ) -> dict:

        url = f"{OSRM_BASE}/{start_lon},{start_lat};{end_lon},{end_lat}"
        params = {
            "overview": "full",        # Full-resolution geometry
            "geometries": "polyline",  # Compact encoded polyline
            "steps": "false",
            "annotations": "false",
        }

        logger.info(
            f"OSRM request: ({start_lat:.4f},{start_lon:.4f}) → "
            f"({end_lat:.4f},{end_lon:.4f})"
        )

        try:
            resp = requests.get(url, params=params, timeout=OSRM_TIMEOUT)
            resp.raise_for_status()
        except requests.Timeout:
            raise ValueError("Routing service timed out. Please try again.")
        except requests.RequestException as e:
            raise ValueError(f"Routing service unavailable: {e}")

        data = resp.json()

        if data.get("code") != "Ok":
            msg = data.get("message", data.get("code", "Unknown error"))
            raise ValueError(f"No route found: {msg}")

        route = data["routes"][0]
        encoded = route["geometry"]
        waypoints = polyline_lib.decode(encoded)  # [(lat, lon), ...]

        distance_miles = route["distance"] * 0.000621371
        duration_hours = route["duration"] / 3600

        logger.info(
            f"OSRM response: {distance_miles:.1f} miles, "
            f"{duration_hours:.1f} hours, {len(waypoints)} waypoints"
        )

        return {
            "distance_miles": distance_miles,
            "duration_hours": duration_hours,
            "waypoints": waypoints,
        }
