#!/usr/bin/env python3
"""
One-time script to build city_coords.json from a public US cities dataset.
Run once during project setup: python scripts/build_coords.py

This avoids runtime geocoding — all coordinate lookups are pre-computed.
Runtime: ~5 seconds (no Nominatim calls needed; uses free public dataset).
"""
import csv
import json
import urllib.request
import io
import sys
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CITIES_URL = "https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv"
FOREIGN_STATES = {'AB', 'ON', 'SK', 'BC', 'MB', 'QC', 'NS', 'NB', 'PE', 'YT', 'NT', 'NL'}

OVERRIDES = {
    "MC DERMITT_NV": {"lat": 42.0, "lon": -117.72},
    "McComb_MS": {"lat": 31.2435, "lon": -90.4529},
    "New Castle                              _DE": {"lat": 39.6595, "lon": -75.5660},
    "Crawfordville                           _GA": {"lat": 33.5646, "lon": -82.8949},
    "Effingham                               _IL": {"lat": 39.1203, "lon": -88.5434},
    "Fort Wayne                              _IN": {"lat": 41.1306, "lon": -85.1289},
    "Lake Station                            _IN": {"lat": 41.5739, "lon": -87.2520},
    "Moorcroft                               _WY": {"lat": 44.2647, "lon": -104.9422},
    "Stuart                                  _IA": {"lat": 41.5025, "lon": -94.3177},
    "Great Falls                             _MT": {"lat": 47.5002, "lon": -111.3008},
    "Gansevoort                              _NY": {"lat": 43.2151, "lon": -73.6943},
    "Monroe                                  _MI": {"lat": 41.9161, "lon": -83.3974},
    "Denham Springs                          _LA": {"lat": 30.4877, "lon": -90.9579},
    "Sardinia                                _OH": {"lat": 39.0112, "lon": -83.8077},
    "Laredo                                  _TX": {"lat": 27.5306, "lon": -99.4803},
    "Nacogdoches                             _TX": {"lat": 31.6035, "lon": -94.6552},
    "Woodburn                                _IN": {"lat": 41.1270, "lon": -84.8564},
    "Port Allen_LA": {"lat": 30.4502, "lon": -91.2062},
    "West Memphis_AR": {"lat": 35.1465, "lon": -90.1848},
    "Ocean Springs_MS": {"lat": 30.4113, "lon": -88.8275},
    "Pembina                                 _ND": {"lat": 48.9639, "lon": -97.2428},
    "Latimer_IA": {"lat": 42.7608, "lon": -93.3688},
    "Ellenton_FL": {"lat": 27.5253, "lon": -82.5337},
    "Dumont_CO": {"lat": 39.7325, "lon": -105.6269},
    "Taylor                                  _MI": {"lat": 42.2406, "lon": -83.2697},
    "Hampton                                 _GA": {"lat": 33.3865, "lon": -84.2819},
    "Rock Port_MO": {"lat": 40.4114, "lon": -95.5144},
    "Corrigan                                _TX": {"lat": 30.9985, "lon": -94.8255},
    "Pampa                                   _TX": {"lat": 35.5362, "lon": -100.9601},
    "Texarkana                               _TX": {"lat": 33.4418, "lon": -94.0477},
    "Dublin                                  _GA": {"lat": 32.5402, "lon": -82.9035},
    "Toomsuba_MS": {"lat": 32.5, "lon": -88.47},
    "Port Wentworth_GA": {"lat": 32.1488, "lon": -81.1648},
    "Elizabethport_NJ": {"lat": 40.6640, "lon": -74.2107},
    "Brookpark_OH": {"lat": 41.3995, "lon": -81.8010},
    "Evergreen_AL": {"lat": 31.4321, "lon": -86.9511},
    "Carlisle_IN": {"lat": 38.9606, "lon": -87.3981},
    "Shorter_AL": {"lat": 32.3946, "lon": -85.9177},
    "Ruther Glen_VA": {"lat": 38.0, "lon": -77.47},
}


def main():
    print("Building city coordinates lookup...")

    print(f"Downloading: {CITIES_URL}")
    try:
        with urllib.request.urlopen(CITIES_URL, timeout=20) as resp:
            content = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        print(f"ERROR: Could not download cities dataset: {e}", file=sys.stderr)
        sys.exit(1)

    city_lookup = {}
    reader = csv.DictReader(io.StringIO(content))
    for row in reader:
        city = row["CITY"].strip()
        state = row["STATE_CODE"].strip()
        key = f"{city}_{state}"
        if key not in city_lookup:
            try:
                city_lookup[key] = {
                    "lat": float(row["LATITUDE"]),
                    "lon": float(row["LONGITUDE"]),
                }
            except (ValueError, KeyError):
                pass

    city_lookup.update(OVERRIDES)
    output_path = DATA_DIR / "city_coords.json"
    with open(output_path, "w") as f:
        json.dump(city_lookup, f)
    print(f"Saved: {output_path}")

    csv_path = DATA_DIR / "fuel_prices.csv"
    if csv_path.exists():
        with open(csv_path) as f:
            fuel_rows = list(csv.DictReader(f))
        us_rows = [r for r in fuel_rows if r["State"].strip() not in FOREIGN_STATES]
        matched = sum(1 for r in us_rows if f"{r['City'].strip()}_{r['State'].strip()}" in city_lookup)
        pct = matched / len(us_rows) * 100 if us_rows else 0
        print(f"CSV coverage: {matched}/{len(us_rows)} US stations ({pct:.1f}%)")


if __name__ == "__main__":
    main()
