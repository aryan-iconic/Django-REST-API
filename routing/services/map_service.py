"""
MapService: Assembles the GeoJSON FeatureCollection from route + fuel stops.
Includes the full route polyline (LineString) — not just stop markers.
"""
import logging

logger = logging.getLogger(__name__)


class MapService:

    @staticmethod
    def build_geojson(
        waypoints: list[tuple],
        start_coords: tuple,
        end_coords: tuple,
        fuel_stops: list[dict],
        start_name: str,
        end_name: str,
    ) -> dict:
        """
        Returns a GeoJSON FeatureCollection with:
        - Route LineString (full polyline from OSRM)
        - Start marker
        - End marker
        - Fuel stop markers
        """
        features = []

        line_coords = MapService._sample_waypoints(waypoints, max_points=500)
        features.append({
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": [[lon, lat] for lat, lon in line_coords],
            },
            "properties": {
                "type": "route",
                "color": "#2563eb",
                "weight": 4,
            },
        })

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [start_coords[1], start_coords[0]],
            },
            "properties": {
                "type": "start",
                "name": start_name,
                "marker_color": "#16a34a",
            },
        })

        features.append({
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [end_coords[1], end_coords[0]],
            },
            "properties": {
                "type": "end",
                "name": end_name,
                "marker_color": "#dc2626",
            },
        })

        for i, stop in enumerate(fuel_stops):
            features.append({
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [stop["lon"], stop["lat"]],
                },
                "properties": {
                    "type": "fuel_stop",
                    "stop_number": i + 1,
                    "name": stop["name"],
                    "city": stop["city"],
                    "state": stop["state"],
                    "price_per_gallon": stop["price_per_gallon"],
                    "gallons": stop["gallons"],
                    "cost_usd": stop["cost_usd"],
                    "miles_from_start": stop["miles_from_start"],
                    "marker_color": "#f59e0b",
                },
            })

        return {
            "type": "FeatureCollection",
            "features": features,
        }

    @staticmethod
    def _sample_waypoints(waypoints: list[tuple], max_points: int) -> list[tuple]:
        """Evenly sample waypoints to limit GeoJSON payload size."""
        if len(waypoints) <= max_points:
            return waypoints
        step = len(waypoints) // max_points
        sampled = waypoints[::step]
        if waypoints[-1] != sampled[-1]:
            sampled = list(sampled) + [waypoints[-1]]
        return sampled
