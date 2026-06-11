"""
Unit tests for individual services (geocoding, OSRM, cache, map).
"""
import json
import hashlib
from unittest.mock import patch, MagicMock, Mock
from django.test import TestCase
from django.core.cache import cache


class TestGeocodingService(TestCase):

    def setUp(self):
        cache.clear()

    def test_returns_lat_lon_tuple(self):
        mock_resp = Mock()
        mock_resp.json.return_value = [{"lat": "41.8781", "lon": "-87.6298"}]
        mock_resp.raise_for_status = Mock()

        with patch("routing.services.geocoding_service.requests.get", return_value=mock_resp):
            from routing.services.geocoding_service import GeocodingService
            lat, lon = GeocodingService.geocode("Chicago, IL")

        self.assertAlmostEqual(lat, 41.8781, places=3)
        self.assertAlmostEqual(lon, -87.6298, places=3)

    def test_empty_result_raises_value_error(self):
        mock_resp = Mock()
        mock_resp.json.return_value = []
        mock_resp.raise_for_status = Mock()

        with patch("routing.services.geocoding_service.requests.get", return_value=mock_resp):
            from routing.services.geocoding_service import GeocodingService
            with self.assertRaises(ValueError):
                GeocodingService.geocode("NOWHERE123456")

    def test_result_is_cached(self):
        mock_resp = Mock()
        mock_resp.json.return_value = [{"lat": "39.7392", "lon": "-104.9903"}]
        mock_resp.raise_for_status = Mock()

        with patch("routing.services.geocoding_service.requests.get", return_value=mock_resp) as mock_get:
            from routing.services.geocoding_service import GeocodingService
            GeocodingService.geocode("Denver, CO")
            GeocodingService.geocode("Denver, CO")  # Second call
            self.assertEqual(mock_get.call_count, 1)


class TestCacheService(TestCase):

    def setUp(self):
        cache.clear()

    def test_set_and_get(self):
        from routing.services.cache_service import CacheService
        data = {"distance_miles": 1004.4, "fuel_stops": []}
        CacheService.set("Chicago, IL", "Denver, CO", data)
        result = CacheService.get("Chicago, IL", "Denver, CO")
        self.assertEqual(result["distance_miles"], 1004.4)

    def test_case_insensitive_keys(self):
        from routing.services.cache_service import CacheService
        data = {"test": True}
        CacheService.set("chicago, il", "denver, co", data)
        result = CacheService.get("Chicago, IL", "Denver, CO")
        self.assertIsNotNone(result)

    def test_cache_miss_returns_none(self):
        from routing.services.cache_service import CacheService
        result = CacheService.get("Nowhere", "Nowhere Else")
        self.assertIsNone(result)

    def test_invalidate(self):
        from routing.services.cache_service import CacheService
        data = {"test": True}
        CacheService.set("A", "B", data)
        CacheService.invalidate("A", "B")
        self.assertIsNone(CacheService.get("A", "B"))


class TestMapService(TestCase):

    def test_geojson_has_correct_structure(self):
        from routing.services.map_service import MapService
        waypoints = [(41.0 + i * 0.01, -87.0 - i * 0.01) for i in range(50)]
        stops = [{
            "name": "Test Stop", "city": "Omaha", "state": "NE",
            "lat": 41.26, "lon": -95.93,
            "price_per_gallon": 3.10, "gallons": 45.0,
            "cost_usd": 139.50, "miles_from_start": 470.2,
        }]
        geojson = MapService.build_geojson(
            waypoints=waypoints,
            start_coords=(41.8781, -87.6298),
            end_coords=(39.7392, -104.9903),
            fuel_stops=stops,
            start_name="Chicago, IL",
            end_name="Denver, CO",
        )
        self.assertEqual(geojson["type"], "FeatureCollection")
        self.assertIn("features", geojson)

        types = [f["properties"]["type"] for f in geojson["features"]]
        self.assertIn("route", types)
        self.assertIn("start", types)
        self.assertIn("end", types)
        self.assertIn("fuel_stop", types)

    def test_route_is_linestring(self):
        from routing.services.map_service import MapService
        waypoints = [(40.0 + i * 0.1, -80.0 - i * 0.1) for i in range(30)]
        geojson = MapService.build_geojson(waypoints, (40.0, -80.0), (43.0, -83.0), [], "A", "B")
        route_feature = next(f for f in geojson["features"] if f["properties"]["type"] == "route")
        self.assertEqual(route_feature["geometry"]["type"], "LineString")
        self.assertGreater(len(route_feature["geometry"]["coordinates"]), 0)


class TestOSRMService(TestCase):

    def test_successful_response_parsed(self):
        mock_resp = Mock()
        mock_resp.raise_for_status = Mock()
        mock_resp.json.return_value = {
            "code": "Ok",
            "routes": [{
                "distance": 1614274,  # ~1003 miles in meters
                "duration": 52920,    # ~14.7 hours
                "geometry": "_p~iF~ps|U_ulLnnqC_mqNvxq`@",  # encoded polyline
            }]
        }

        with patch("routing.services.osrm_service.requests.get", return_value=mock_resp):
            from routing.services.osrm_service import OSRMService
            result = OSRMService.get_route(41.88, -87.63, 39.74, -104.99)

        self.assertIn("distance_miles", result)
        self.assertIn("duration_hours", result)
        self.assertIn("waypoints", result)
        self.assertGreater(result["distance_miles"], 0)
        self.assertGreater(len(result["waypoints"]), 0)

    def test_osrm_error_raises_value_error(self):
        mock_resp = Mock()
        mock_resp.raise_for_status = Mock()
        mock_resp.json.return_value = {"code": "NoRoute", "message": "No route found"}

        with patch("routing.services.osrm_service.requests.get", return_value=mock_resp):
            from routing.services.osrm_service import OSRMService
            with self.assertRaises(ValueError):
                OSRMService.get_route(0, 0, 0, 0)
