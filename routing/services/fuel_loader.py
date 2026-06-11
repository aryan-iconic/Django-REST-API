"""
FuelLoader: reads fuel_prices.csv + city_coords.json ONCE at Django startup.
All subsequent requests read from the in-memory list — zero I/O per request.

CSV columns: OPIS Truckstop ID, Truckstop Name, Address, City, State, Rack ID, Retail Price
Duplicate rows (same station, multiple price entries) are deduplicated by keeping
the lowest price per station location.
"""
import csv
import json
import logging
from collections import defaultdict
from pathlib import Path
from threading import Lock

import numpy as np
from scipy.spatial import KDTree

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


FOREIGN_STATES = {'AB', 'ON', 'SK', 'BC', 'MB', 'QC', 'NS', 'NB', 'PE', 'YT', 'NT', 'NL'}


class FuelLoader:
    _stations: list[dict] = []
    _kdtree: KDTree | None = None
    _coords_array: np.ndarray | None = None
    _lock = Lock()
    _loaded = False

    @classmethod
    def load(cls) -> None:
        """Load CSV + coords JSON, build KDTree. Idempotent — safe to call multiple times."""
        with cls._lock:
            if cls._loaded:
                return

            csv_path = DATA_DIR / "fuel_prices.csv"
            coords_path = DATA_DIR / "city_coords.json"

            if not csv_path.exists():
                raise FileNotFoundError(f"Fuel CSV not found: {csv_path}")
            if not coords_path.exists():
                raise FileNotFoundError(f"City coordinates not found: {coords_path}")

            with open(coords_path) as f:
                city_coords = json.load(f)

            location_best: dict[str, dict] = {}

            with open(csv_path, newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    city = row.get("City", "").strip()
                    state = row.get("State", "").strip()

                    if state in FOREIGN_STATES:
                        continue

                    price_raw = row.get("Retail Price", "").strip()
                    try:
                        price = float(price_raw)
                    except (ValueError, TypeError):
                        continue

                    key = f"{city}_{state}"
                    coords = city_coords.get(key)
                    if not coords:
                        continue

                    if key not in location_best or price < location_best[key]["price"]:
                        location_best[key] = {
                            "name": row.get("Truckstop Name", "").strip() or f"{city}, {state}",
                            "city": city,
                            "state": state,
                            "price": price,
                            "lat": coords["lat"],
                            "lon": coords["lon"],
                        }

            stations = list(location_best.values())

            if not stations:
                raise ValueError("No valid fuel stations loaded from CSV.")

            cls._stations = stations
            cls._loaded = True

            lats = np.array([s["lat"] for s in stations])
            lons = np.array([s["lon"] for s in stations])
            cls._coords_array = np.column_stack([lats, lons])
            cls._kdtree = KDTree(cls._coords_array)

            logger.info(
                f"FuelLoader: {len(stations)} unique station locations loaded "
                f"(from ~8000 CSV rows). KDTree built."
            )

    @classmethod
    def get_stations(cls) -> list[dict]:
        if not cls._loaded:
            cls.load()
        return cls._stations

    @classmethod
    def get_kdtree(cls) -> tuple[KDTree, np.ndarray]:
        if not cls._loaded:
            cls.load()
        return cls._kdtree, cls._coords_array

    @classmethod
    def reset(cls) -> None:
        """For testing only."""
        with cls._lock:
            cls._stations = []
            cls._kdtree = None
            cls._coords_array = None
            cls._loaded = False
