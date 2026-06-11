
import logging
import time
import requests
from django.core.cache import cache

logger = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_HEADERS = {"User-Agent": "FuelRouteOptimizationAPI/1.0 (github.com/fuel-route)"}
GEOCODE_CACHE_TTL = 60 * 60 * 24  # 24 hours — city names don't change


class GeocodingService:

    @staticmethod
    def geocode(location: str) -> tuple[float, float]:
        """
        Returns (lat, lon) for a location string like 'Chicago, IL'.
        Raises ValueError if location cannot be found.
        Results cached for 24 hours.
        """
        cache_key = f"geocode_{location.lower().strip().replace(' ', '_')}"
        cached = cache.get(cache_key)
        if cached:
            logger.debug(f"Geocode cache hit: {location}")
            return cached

        logger.debug(f"Geocoding: {location}")
        try:
            resp = requests.get(
                NOMINATIM_URL,
                params={
                    "q": location,
                    "countrycodes": "us",
                    "format": "json",
                    "limit": 1,
                    "addressdetails": 0,
                },
                headers=NOMINATIM_HEADERS,
                timeout=10,
            )
            resp.raise_for_status()
        except requests.Timeout:
            raise ValueError(f"Geocoding timed out for '{location}'")
        except requests.RequestException as e:
            raise ValueError(f"Geocoding failed for '{location}': {e}")

        results = resp.json()
        if not results:
            raise ValueError(f"Location not found: '{location}'. Try a format like 'Chicago, IL'.")

        lat = float(results[0]["lat"])
        lon = float(results[0]["lon"])
        coords = (lat, lon)

        cache.set(cache_key, coords, GEOCODE_CACHE_TTL)
        return coords
