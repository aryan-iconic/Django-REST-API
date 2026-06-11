"""
API endpoint tests using Django test client.
External calls (OSRM, Nominatim) are mocked.
"""
import json
from unittest.mock import patch, MagicMock
from django.test import TestCase, Client
from django.urls import reverse


MOCK_ROUTE_RESULT = {
    "start": "Chicago, IL",
    "destination": "Denver, CO",
    "distance_miles": 1004.4,
    "duration_hours": 14.7,
    "total_fuel_cost_usd": 286.04,
    "fuel_stops": [
        {
            "name": "Test Station",
            "city": "Omaha",
            "state": "NE",
            "lat": 41.26,
            "lon": -95.93,
            "price_per_gallon": 3.10,
            "gallons": 45.0,
            "cost_usd": 139.50,
            "miles_from_start": 470.2,
        }
    ],
    "route_geojson": {"type": "FeatureCollection", "features": []},
    "_cached": False,
    "_response_time_seconds": 2.1,
}


class TestRouteEndpoint(TestCase):

    def setUp(self):
        self.client = Client()

    def test_valid_request_returns_200(self):
        with patch("routing.api.views.RouteService.get_route", return_value=MOCK_ROUTE_RESULT):
            resp = self.client.post(
                "/api/v1/route/",
                data=json.dumps({"start": "Chicago, IL", "destination": "Denver, CO"}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("fuel_stops", data)
        self.assertIn("total_fuel_cost_usd", data)
        self.assertIn("route_geojson", data)

    def test_missing_start_returns_400(self):
        resp = self.client.post(
            "/api/v1/route/",
            data=json.dumps({"destination": "Denver, CO"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_missing_destination_returns_400(self):
        resp = self.client.post(
            "/api/v1/route/",
            data=json.dumps({"start": "Chicago, IL"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_same_start_destination_returns_400(self):
        resp = self.client.post(
            "/api/v1/route/",
            data=json.dumps({"start": "Chicago, IL", "destination": "Chicago, IL"}),
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_invalid_location_returns_400(self):
        with patch(
            "routing.api.views.RouteService.get_route",
            side_effect=ValueError("Location not found: 'XYZXYZ123'"),
        ):
            resp = self.client.post(
                "/api/v1/route/",
                data=json.dumps({"start": "XYZXYZ123", "destination": "Denver, CO"}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("error", resp.json())

    def test_service_error_returns_500(self):
        with patch(
            "routing.api.views.RouteService.get_route",
            side_effect=RuntimeError("Unexpected"),
        ):
            resp = self.client.post(
                "/api/v1/route/",
                data=json.dumps({"start": "Chicago, IL", "destination": "Denver, CO"}),
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 500)

    def test_response_has_required_fields(self):
        with patch("routing.api.views.RouteService.get_route", return_value=MOCK_ROUTE_RESULT):
            resp = self.client.post(
                "/api/v1/route/",
                data=json.dumps({"start": "Chicago, IL", "destination": "Denver, CO"}),
                content_type="application/json",
            )
        data = resp.json()
        for field in ["distance_miles", "duration_hours", "total_fuel_cost_usd",
                       "fuel_stops", "route_geojson"]:
            self.assertIn(field, data, f"Missing field: {field}")

    def test_empty_body_returns_400(self):
        resp = self.client.post("/api/v1/route/", data="{}", content_type="application/json")
        self.assertEqual(resp.status_code, 400)

    def test_get_method_not_allowed(self):
        resp = self.client.get("/api/v1/route/")
        self.assertEqual(resp.status_code, 405)
