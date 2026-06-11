"""
RouteService: Orchestrates all sub-services for a single route calculation.
This is the only class views should call.

Flow:
  1. Check cache
  2. Geocode start + destination in parallel
  3. ONE OSRM call → geometry + distance
  4. KDTree-based fuel stop optimization
  5. Build GeoJSON
  6. Store in cache
  7. Return result
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from routing.services.cache_service import CacheService
from routing.services.geocoding_service import GeocodingService
from routing.services.osrm_service import OSRMService
from routing.services.fuel_optimizer import FuelOptimizer

logger = logging.getLogger(__name__)


class RouteService:

    @staticmethod
    def get_route(start: str, destination: str) -> dict:
        """
        Main entry point for route calculation.
        Returns fully assembled response dict ready for JSON serialization.
        """
        t0 = time.monotonic()
        timings = {}

        cached = CacheService.get(start, destination)
        if cached is not None:
            cached["_cached"] = True
            cached["_timings"] = {"cache_hit": True}
            return cached

        t_geo = time.monotonic()
        start_coords, end_coords = RouteService._geocode_parallel(start, destination)
        timings["geocoding_seconds"] = round(time.monotonic() - t_geo, 3)

        t_osrm = time.monotonic()
        osrm_data = OSRMService.get_route(
            start_coords[0], start_coords[1],
            end_coords[0], end_coords[1],
        )
        timings["osrm_routing_seconds"] = round(time.monotonic() - t_osrm, 3)

        t_opt = time.monotonic()
        fuel_result = FuelOptimizer.optimize(
            waypoints=osrm_data["waypoints"],
            total_miles=osrm_data["distance_miles"],
        )
        timings["fuel_optimization_seconds"] = round(time.monotonic() - t_opt, 3)

        result = {
            "start": start,
            "destination": destination,
            "distance_miles": round(osrm_data["distance_miles"], 1),
            "duration_hours": round(osrm_data["duration_hours"], 1),
            "total_fuel_cost_usd": fuel_result["total_fuel_cost_usd"],
            "fuel_stops": fuel_result["fuel_stops"],
            "optimization_summary": fuel_result.get("optimization_summary", {}),
        }

        elapsed = round(time.monotonic() - t0, 3)
        timings["total_seconds"] = elapsed
        result["_timings"] = timings
        result["_cached"] = False
        
        logger.info(
            f"Route computed in {elapsed}s: {start} → {destination}, "
            f"{result['distance_miles']} mi, "
            f"{len(result['fuel_stops'])} stops, "
            f"${result['total_fuel_cost_usd']} "
            f"[geo:{timings['geocoding_seconds']}s osrm:{timings['osrm_routing_seconds']}s opt:{timings['fuel_optimization_seconds']}s]"
        )

        CacheService.set(start, destination, result)

        return result

    @staticmethod
    def _geocode_parallel(start: str, destination: str) -> tuple:
        """Geocode both endpoints concurrently — saves ~0.5s on cold requests."""
        results = {}
        errors = {}

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(GeocodingService.geocode, start): "start",
                executor.submit(GeocodingService.geocode, destination): "destination",
            }
            for future in as_completed(futures):
                label = futures[future]
                try:
                    results[label] = future.result()
                except Exception as e:
                    errors[label] = str(e)

        if errors:
            msg = "; ".join(f"{k}: {v}" for k, v in errors.items())
            raise ValueError(f"Geocoding failed — {msg}")

        return results["start"], results["destination"]
