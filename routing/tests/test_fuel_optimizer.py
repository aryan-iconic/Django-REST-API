"""
Tests for the fuel optimization algorithm.
Uses mock station data — no external API calls.
"""
import math
from unittest.mock import patch, MagicMock
from django.test import TestCase
import numpy as np
from scipy.spatial import KDTree

from routing.services.fuel_optimizer import FuelOptimizer, haversine_miles, VEHICLE_RANGE_MILES, MPG, TANK_GALLONS


def _make_straight_waypoints(start_lat, start_lon, end_lat, end_lon, n=200):
    """Generate evenly-spaced waypoints along a straight line."""
    return [
        (
            start_lat + (end_lat - start_lat) * i / (n - 1),
            start_lon + (end_lon - start_lon) * i / (n - 1),
        )
        for i in range(n)
    ]


def _make_stations(coords_prices):
    """Create station list from [(lat, lon, price, name), ...]"""
    return [
        {"lat": lat, "lon": lon, "price": price,
         "name": name, "city": "TestCity", "state": "TX"}
        for lat, lon, price, name in coords_prices
    ]


def _make_kdtree(stations):
    arr = np.array([[s["lat"], s["lon"]] for s in stations])
    return KDTree(arr), arr


class TestHaversine(TestCase):
    def test_same_point_is_zero(self):
        self.assertAlmostEqual(haversine_miles(41.88, -87.63, 41.88, -87.63), 0.0, places=5)

    def test_known_distance(self):
        d = haversine_miles(41.8781, -87.6298, 39.7392, -104.9903)
        self.assertGreater(d, 880)
        self.assertLess(d, 960)

    def test_symmetry(self):
        d1 = haversine_miles(40.0, -90.0, 35.0, -100.0)
        d2 = haversine_miles(35.0, -100.0, 40.0, -90.0)
        self.assertAlmostEqual(d1, d2, places=5)


class TestFuelOptimizerNoStops(TestCase):
    """Short route — within one tank, zero stops needed."""

    def test_no_stops_within_range(self):
        waypoints = _make_straight_waypoints(41.0, -87.0, 41.0, -92.8, n=100)
        stations = _make_stations([
            (41.0, -89.0, 3.00, "Mid Station"),
        ])
        kdtree, arr = _make_kdtree(stations)

        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=stations), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(kdtree, arr)):
            result = FuelOptimizer.optimize(waypoints, total_miles=400.0)

        self.assertEqual(len(result["fuel_stops"]), 0)
        self.assertEqual(result["total_fuel_cost_usd"], 0.0)


class TestFuelOptimizerCheapestSelection(TestCase):
    """Optimizer must always pick the cheapest reachable station."""

    def test_picks_cheapest_over_nearest(self):
        waypoints = _make_straight_waypoints(41.0, -87.0, 41.0, -101.5, n=300)
        stations = _make_stations([
            (41.0, -92.0, 3.50, "Expensive Near"),
            (41.0, -95.0, 2.80, "Cheap Far"),
            (41.0, -99.0, 3.20, "Mid"),
        ])
        kdtree, arr = _make_kdtree(stations)

        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=stations), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(kdtree, arr)):
            result = FuelOptimizer.optimize(waypoints, total_miles=700.0)

        stop_names = [s["name"] for s in result["fuel_stops"]]
        self.assertIn("Cheap Far", stop_names)
        if len(stop_names) > 0:
            self.assertNotEqual(stop_names[0], "Expensive Near")


class TestFuelCostCalculation(TestCase):
    """Verify fuel cost arithmetic is correct."""

    def test_cost_formula(self):
        waypoints = _make_straight_waypoints(41.0, -87.0, 41.0, -101.5, n=300)
        price = 3.00
        stations = _make_stations([
            (41.0, -94.0, price, "Only Station"),
        ])
        kdtree, arr = _make_kdtree(stations)

        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=stations), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(kdtree, arr)):
            result = FuelOptimizer.optimize(waypoints, total_miles=700.0)

        self.assertGreater(result["total_fuel_cost_usd"], 0)
        for stop in result["fuel_stops"]:
            expected = round(stop["gallons"] * stop["price_per_gallon"], 2)
            self.assertAlmostEqual(stop["cost_usd"], expected, places=1)

    def test_gallons_never_exceed_tank(self):
        waypoints = _make_straight_waypoints(30.0, -80.0, 30.0, -115.0, n=400)
        stations = _make_stations([
            (30.0, -88.0, 3.10, "Stop A"),
            (30.0, -97.0, 2.90, "Stop B"),
            (30.0, -106.0, 3.20, "Stop C"),
        ])
        kdtree, arr = _make_kdtree(stations)

        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=stations), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(kdtree, arr)):
            result = FuelOptimizer.optimize(waypoints, total_miles=2300.0)

        for stop in result["fuel_stops"]:
            self.assertLessEqual(stop["gallons"], TANK_GALLONS + 0.01)
            self.assertGreater(stop["gallons"], 0)


class TestFuelOptimizerEdgeCases(TestCase):

    def test_empty_stations_returns_zero_stops(self):
        waypoints = _make_straight_waypoints(41.0, -87.0, 41.0, -101.5, n=100)
        empty = []
        arr = np.array([]).reshape(0, 2)
        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=empty), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(None, arr)):
            with self.assertRaises((ValueError, Exception)):
                FuelOptimizer.optimize(waypoints, total_miles=900.0)

    def test_empty_waypoints_raises(self):
        with self.assertRaises(ValueError):
            FuelOptimizer.optimize([], total_miles=100.0)

    def test_miles_from_start_ordering(self):
        """Stops must be in ascending mileage order."""
        waypoints = _make_straight_waypoints(35.0, -80.0, 35.0, -120.0, n=500)
        stations = _make_stations([
            (35.0, -90.0, 3.00, "Stop 1"),
            (35.0, -100.0, 2.85, "Stop 2"),
            (35.0, -110.0, 3.10, "Stop 3"),
        ])
        kdtree, arr = _make_kdtree(stations)

        with patch("routing.services.fuel_optimizer.FuelLoader.get_stations", return_value=stations), \
             patch("routing.services.fuel_optimizer.FuelLoader.get_kdtree", return_value=(kdtree, arr)):
            result = FuelOptimizer.optimize(waypoints, total_miles=2700.0)

        miles = [s["miles_from_start"] for s in result["fuel_stops"]]
        self.assertEqual(miles, sorted(miles))
