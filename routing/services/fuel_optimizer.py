
import heapq
import logging
import math
from typing import Optional

import numpy as np

from django.conf import settings
from routing.services.fuel_loader import FuelLoader

logger = logging.getLogger(__name__)

VEHICLE_RANGE_MILES = getattr(settings, "VEHICLE_RANGE_MILES", 500)
MPG = getattr(settings, "MPG", 10)
TANK_GALLONS = VEHICLE_RANGE_MILES / MPG          # 50 gallons
CORRIDOR_MILES = getattr(settings, "ROUTE_CORRIDOR_MILES", 30)
INITIAL_FUEL_FRACTION = 1.0                        # Start with full tank
MIN_GALLONS_TO_STOP = getattr(settings, "MIN_GALLONS_TO_STOP", 10.0)  # Avoid micro-refueling (10 gal = 100 miles)
MIN_STOP_DISTANCE = getattr(settings, "MIN_STOP_DISTANCE", 100)  # Min miles between stops (encourages realistic spacing)

DEG_PER_MILE = 1.0 / 69.0


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in miles."""
    R = 3958.8
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * R * math.asin(math.sqrt(max(0.0, a)))


class FuelOptimizer:

    @staticmethod
    def optimize(waypoints: list[tuple], total_miles: float) -> dict:
        if not waypoints:
            raise ValueError("No route waypoints provided.")

        stations = FuelLoader.get_stations()
        if not stations:
            raise ValueError("Fuel station dataset is empty.")

        kdtree, coords_array = FuelLoader.get_kdtree()

        route_stations = FuelOptimizer._filter_near_route_kdtree(
            stations, kdtree, waypoints
        )
        logger.debug(f"Stations near route corridor: {len(route_stations)}")

        if not route_stations:
            logger.warning("No fuel stations found near route. Returning zero stops.")
            return {
                "fuel_stops": [],
                "total_fuel_cost_usd": 0.0,
                "optimization_summary": {
                    "stations_evaluated": 0,
                    "stations_selected": 0,
                    "max_range_miles": VEHICLE_RANGE_MILES,
                    "strategy": "No stations in corridor",
                },
            }

        FuelOptimizer._assign_route_miles(route_stations, waypoints, total_miles)
        route_stations.sort(key=lambda s: s["_route_miles"])

        stops = FuelOptimizer._dp_dijkstra(route_stations, total_miles, waypoints)
        
        stop_names = ", ".join([s.get('name', '?') for s in stops])
        logger.debug(f"Dijkstra returned {len(stops)} stops: {stop_names}")

        try:
            stops = FuelOptimizer._merge_nearby_stops(stops)
            logger.debug(f"After merge: {len(stops)} stops")
        except Exception as e:
            logger.error(f"Error in merge_nearby_stops: {type(e).__name__}: {e}", exc_info=True)
            pass

        total_cost = round(sum(s["cost_usd"] for s in stops), 2)
        logger.info(f"Fuel optimization (DP + merge): {len(stops)} stops, total cost ${total_cost}")

        optimization_summary = {
            "stations_evaluated": len(route_stations),
            "stations_selected": len(stops),
            "max_range_miles": VEHICLE_RANGE_MILES,
            "strategy": "Dijkstra DAG with cost minimization and practical constraints",
        }

        return {
            "fuel_stops": stops,
            "total_fuel_cost_usd": total_cost,
            "optimization_summary": optimization_summary,
        }



    @staticmethod
    def _dp_dijkstra(
        route_stations: list[dict],
        total_miles: float,
        waypoints: list[tuple],
    ) -> list[dict]:

        N = len(route_stations)
        END = N  # virtual end node

        start_lat, start_lon = waypoints[0]
        end_lat, end_lon = waypoints[-1]

        def station_pos(i: int) -> tuple[float, float, float]:
            """Returns (route_miles, lat, lon)."""
            if i < 0:
                return 0.0, start_lat, start_lon
            if i == END:
                return total_miles, end_lat, end_lon
            s = route_stations[i]
            return s["_route_miles"], s["lat"], s["lon"]

        FUEL_BUCKET = 10.0
        best: dict[tuple, float] = {}

        initial_fuel = VEHICLE_RANGE_MILES * INITIAL_FUEL_FRACTION
        counter = 0
        heap = [(0.0, counter, -1, initial_fuel, [])]  # start node
        counter += 1

        while heap:
            cost, _, node, fuel, path = heapq.heappop(heap)

            state_key = (node, round(fuel / FUEL_BUCKET))
            if best.get(state_key, float("inf")) < cost - 1e-6:
                continue
            best[state_key] = cost

            if node == END:
                return path  # Optimal solution found

            node_miles, node_lat, node_lon = station_pos(node)

            candidates = FuelOptimizer._reachable_nodes(
                node_idx=node,
                node_miles=node_miles,
                fuel_remaining=fuel,
                route_stations=route_stations,
                total_miles=total_miles,
                END=END,
            )

            for next_idx in candidates:
                next_miles, next_lat, next_lon = station_pos(next_idx)
                dist = next_miles - node_miles

                fuel_after_travel = fuel - dist
                if fuel_after_travel < 0:
                    continue  # Can't reach

                if next_idx == END:
                    new_cost = cost
                    new_fuel = fuel_after_travel
                    stop_list = path
                else:
                    s = route_stations[next_idx]
                    gallons_in_tank = fuel_after_travel / MPG
                    gallons_to_fill = max(0.0, TANK_GALLONS - gallons_in_tank)
                    
                    if gallons_to_fill < MIN_GALLONS_TO_STOP:
                        can_skip_to_end = (fuel_after_travel >= total_miles - next_miles)
                        if can_skip_to_end:
                            continue
                    
                    purchase_cost = round(gallons_to_fill * s["price"], 2)
                    new_cost = cost + purchase_cost
                    new_fuel = VEHICLE_RANGE_MILES

                    if gallons_to_fill >= TANK_GALLONS - 1:
                        reason = "Filled up tank (best price opportunity)"
                    elif gallons_to_fill >= 20:
                        reason = "Purchased significant fuel (price competitive within reachable corridor)"
                    elif gallons_to_fill >= MIN_GALLONS_TO_STOP:
                        reason = "Purchased minimum fuel to reach cheaper station ahead (cost optimization)"
                    else:
                        reason = "Minimum mandatory purchase to reach destination"

                    stop_entry = {
                        "name": s["name"],
                        "city": s["city"],
                        "state": s["state"],
                        "lat": s["lat"],
                        "lon": s["lon"],
                        "price_per_gallon": s["price"],
                        "gallons": round(gallons_to_fill, 2),
                        "cost_usd": purchase_cost,
                        "miles_from_start": round(s["_route_miles"], 1),
                        "reason": reason,
                    }
                    stop_list = path + [stop_entry]

                next_state_key = (next_idx, round(new_fuel / FUEL_BUCKET))
                if new_cost < best.get(next_state_key, float("inf")) + 1e-6:
                    best[next_state_key] = new_cost
                    heapq.heappush(heap, (new_cost, counter, next_idx, new_fuel, stop_list))
                    counter += 1

        logger.warning("Dijkstra: could not reach destination — falling back to greedy.")
        return FuelOptimizer._greedy_fallback(route_stations, total_miles)

    @staticmethod
    def _merge_nearby_stops(stops: list[dict]) -> list[dict]:
        """
        Post-process to merge stops that are too close together.
        Groups stops within MIN_STOP_DISTANCE, keeps cheapest, merges fuel.
        This eliminates unrealistic clustering.
        """
        if not stops or MIN_STOP_DISTANCE <= 0:
            return stops

        merged = []
        i = 0
        
        while i < len(stops):
            cluster = [stops[i]]
            cluster_start_mile = stops[i]["miles_from_start"]
            
            j = i + 1
            while j < len(stops) and stops[j]["miles_from_start"] - cluster_start_mile < MIN_STOP_DISTANCE:
                cluster.append(stops[j])
                j += 1
            
            if len(cluster) == 1:
                merged.append(cluster[0])
            else:
                cheapest = min(cluster, key=lambda s: s["price_per_gallon"])
                
                total_gallons = sum(s["gallons"] for s in cluster)
                total_cost = round(sum(s["cost_usd"] for s in cluster), 2)
                
                merged_stop = {
                    "name": cheapest["name"],
                    "city": cheapest["city"],
                    "state": cheapest["state"],
                    "lat": cheapest["lat"],
                    "lon": cheapest["lon"],
                    "price_per_gallon": cheapest["price_per_gallon"],
                    "gallons": round(total_gallons, 2),
                    "cost_usd": total_cost,
                    "miles_from_start": cheapest["miles_from_start"],
                }
                merged.append(merged_stop)
                logger.debug(
                    f"Merged {len(cluster)} nearby stops ({cluster_start_mile}–{cluster[-1]['miles_from_start']}mi): "
                    f"chose {cheapest['name']} @ {cheapest['price_per_gallon']:.3f}/gal, "
                    f"total {total_gallons:.2f}gal"
                )
            
            i = j
        
        return merged

    @staticmethod
    def _reachable_nodes(
        node_idx: int,
        node_miles: float,
        fuel_remaining: float,
        route_stations: list[dict],
        total_miles: float,
        END: int,
    ) -> list[int]:
        """
        Return indices of stations reachable from current node given fuel.
        Also includes END if destination is within range.
        """
        max_reach = node_miles + fuel_remaining
        reachable = []

        for i, s in enumerate(route_stations):
            if s["_route_miles"] <= node_miles:
                continue
            if s["_route_miles"] > max_reach:
                break  # sorted by miles, so we can stop early
            reachable.append(i)

        if total_miles <= max_reach:
            reachable.append(END)

        return reachable



    @staticmethod
    def _greedy_fallback(route_stations: list[dict], total_miles: float) -> list[dict]:
        """Cheapest-reachable greedy — kept as safety net."""
        LOOKAHEAD = 0.88
        stops, position_miles = [], 0.0
        fuel_remaining_miles = VEHICLE_RANGE_MILES * INITIAL_FUEL_FRACTION
        max_iter = len(route_stations) + 10

        for _ in range(max_iter):
            if fuel_remaining_miles >= total_miles - position_miles:
                break
            lookahead_limit = position_miles + fuel_remaining_miles * LOOKAHEAD
            candidates = [
                s for s in route_stations
                if position_miles < s["_route_miles"] <= lookahead_limit
            ]
            if not candidates:
                ahead = [s for s in route_stations if s["_route_miles"] > position_miles]
                if not ahead:
                    break
                candidates = [min(ahead, key=lambda s: s["_route_miles"])]

            best = min(candidates, key=lambda s: s["price"])
            dist = best["_route_miles"] - position_miles
            gallons_in_tank = (fuel_remaining_miles - dist) / MPG
            gallons_to_fill = max(0.0, min(TANK_GALLONS - gallons_in_tank, TANK_GALLONS))
            cost = round(gallons_to_fill * best["price"], 2)

            stops.append({
                "name": best["name"], "city": best["city"], "state": best["state"],
                "lat": best["lat"], "lon": best["lon"],
                "price_per_gallon": best["price"],
                "gallons": round(gallons_to_fill, 2),
                "cost_usd": cost,
                "miles_from_start": round(best["_route_miles"], 1),
            })
            fuel_remaining_miles = VEHICLE_RANGE_MILES
            position_miles = best["_route_miles"]

        return stops



    @staticmethod
    def _filter_near_route_kdtree(
        stations: list[dict],
        kdtree,
        waypoints: list[tuple],
    ) -> list[dict]:
        step = max(1, len(waypoints) // 100)
        sampled = waypoints[::step]
        if waypoints[-1] not in sampled:
            sampled = list(sampled) + [waypoints[-1]]

        radius_deg = CORRIDOR_MILES * DEG_PER_MILE
        matched_indices: set[int] = set()
        for lat, lon in sampled:
            indices = kdtree.query_ball_point([lat, lon], r=radius_deg)
            matched_indices.update(indices)

        return [stations[i].copy() for i in matched_indices]

    @staticmethod
    def _assign_route_miles(
        route_stations: list[dict],
        waypoints: list[tuple],
        total_miles: float,
    ) -> None:
        wp_array = np.array(waypoints)
        for s in route_stations:
            dlat = wp_array[:, 0] - s["lat"]
            dlon = wp_array[:, 1] - s["lon"]
            best_idx = int(np.argmin(dlat ** 2 + dlon ** 2))
            s["_route_miles"] = (best_idx / max(len(waypoints) - 1, 1)) * total_miles
