

import argparse
import json
import statistics
import sys
import time
from dataclasses import dataclass, field

import requests

ROUTES = [
    ("Chicago, IL",   "Denver, CO"),
    ("New York, NY",  "Los Angeles, CA"),
    ("Seattle, WA",   "Miami, FL"),
    ("Dallas, TX",    "Boston, MA"),
]


@dataclass
class RouteResult:
    label: str
    cold_times: list[float] = field(default_factory=list)
    warm_times: list[float] = field(default_factory=list)

    @property
    def cold_ms(self) -> float:
        return statistics.median(self.cold_times) * 1000

    @property
    def warm_ms(self) -> float:
        return statistics.median(self.warm_times) * 1000


def call_route(url: str, start: str, destination: str) -> tuple[float, bool]:
    """POST /api/v1/route/ and return (elapsed_seconds, cached)."""
    t0 = time.monotonic()
    resp = requests.post(
        f"{url}/api/v1/route/",
        json={"start": start, "destination": destination},
        timeout=30,
    )
    elapsed = time.monotonic() - t0
    resp.raise_for_status()
    data = resp.json()
    return elapsed, data.get("_cached", False)


def invalidate_cache(url: str, start: str, destination: str) -> None:
    """DELETE /api/v1/route/cache/ if endpoint is available (best-effort)."""
    try:
        requests.delete(
            f"{url}/api/v1/route/cache/",
            json={"start": start, "destination": destination},
            timeout=5,
        )
    except Exception:
        pass  # Endpoint optional; cold time just measured on first hit


def run_benchmarks(url: str, runs: int) -> list[RouteResult]:
    results = []

    for start, dest in ROUTES:
        label = f"{start.split(',')[0]} → {dest.split(',')[0]}"
        print(f"\n{'─' * 50}")
        print(f"  {label}")
        print(f"{'─' * 50}")
        r = RouteResult(label=label)

        for run in range(runs):
            invalidate_cache(url, start, dest)
            time.sleep(0.3)  # let invalidation settle
            cold, _ = call_route(url, start, dest)
            r.cold_times.append(cold)
            print(f"  Run {run + 1}  cold: {cold * 1000:7.1f} ms", end="")

            warm, cached = call_route(url, start, dest)
            r.warm_times.append(warm)
            hit_marker = "✓" if cached else "?"
            print(f"   warm: {warm * 1000:6.1f} ms  [{hit_marker}]")

        print(
            f"\n  MEDIAN  cold: {r.cold_ms:7.1f} ms   "
            f"warm: {r.warm_ms:6.1f} ms   "
            f"speedup: {r.cold_ms / max(r.warm_ms, 1):.0f}×"
        )
        results.append(r)

    return results

def fetch_cache_stats(url: str) -> dict | None:
    try:
        resp = requests.get(f"{url}/api/v1/cache-stats/", timeout=5)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        pass
    return None


def render_chart(results: list[RouteResult], out_path: str = "benchmark_results.png") -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.patches as mpatches
        import numpy as np
    except ImportError:
        print("\n[chart] matplotlib not installed — skipping chart. pip install matplotlib")
        return

    labels = [r.label for r in results]
    cold_ms = [r.cold_ms for r in results]
    warm_ms = [r.warm_ms for r in results]

    x = np.arange(len(labels))
    width = 0.35

    fig, ax = plt.subplots(figsize=(10, 6))
    fig.patch.set_facecolor("#0f1117")
    ax.set_facecolor("#1a1d27")

    cold_bars = ax.bar(x - width / 2, cold_ms, width, label="Cold (cache miss)",
                       color="#e05c5c", zorder=3)
    warm_bars = ax.bar(x + width / 2, warm_ms, width, label="Warm (cache hit)",
                       color="#4caf88", zorder=3)

    for bar in cold_bars:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 30,
                f"{h:.0f}ms", ha="center", va="bottom",
                fontsize=9, color="#e05c5c", fontweight="bold")

    for bar in warm_bars:
        h = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, h + 30,
                f"{h:.0f}ms", ha="center", va="bottom",
                fontsize=9, color="#4caf88", fontweight="bold")

    ax.set_xlabel("Route", color="#cccccc", fontsize=11)
    ax.set_ylabel("Response time (ms)", color="#cccccc", fontsize=11)
    ax.set_title("Fuel Route API — Cold vs Warm Response Times",
                 color="#ffffff", fontsize=14, fontweight="bold", pad=16)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, color="#cccccc", fontsize=10)
    ax.tick_params(axis="y", colors="#cccccc")
    ax.yaxis.grid(True, linestyle="--", alpha=0.3, color="#555555", zorder=0)
    ax.spines[:].set_color("#333344")

    ax.legend(handles=[
        mpatches.Patch(color="#e05c5c", label="Cold (cache miss)"),
        mpatches.Patch(color="#4caf88", label="Warm (cache hit)"),
    ], facecolor="#1a1d27", edgecolor="#555555", labelcolor="#cccccc", fontsize=10)

    plt.tight_layout()
    plt.savefig(out_path, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close()
    print(f"\n[chart] Saved → {out_path}")


def print_summary(results: list[RouteResult], cache_stats: dict | None) -> None:
    print(f"\n{'═' * 62}")
    print(f"  {'ROUTE':<28} {'COLD (ms)':>10} {'WARM (ms)':>10} {'SPEEDUP':>8}")
    print(f"{'─' * 62}")
    for r in results:
        speedup = r.cold_ms / max(r.warm_ms, 1)
        print(f"  {r.label:<28} {r.cold_ms:>10.1f} {r.warm_ms:>10.1f} {speedup:>7.0f}×")
    print(f"{'═' * 62}")

    if cache_stats:
        print(f"\n  Redis cache stats:")
        print(f"    Hits:      {cache_stats.get('hits', 'n/a')}")
        print(f"    Misses:    {cache_stats.get('misses', 'n/a')}")
        print(f"    Hit rate:  {cache_stats.get('hit_rate_pct', 'n/a')}%")
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Fuel Route API benchmark")
    parser.add_argument("--url", default="http://localhost:8000",
                        help="Base URL of the running API (default: http://localhost:8000)")
    parser.add_argument("--runs", type=int, default=3,
                        help="Number of cold+warm pairs per route (default: 3)")
    parser.add_argument("--chart", default="benchmark_results.png",
                        help="Output path for the chart PNG")
    args = parser.parse_args()

    print(f"\nFuel Route API Benchmark")
    print(f"Target: {args.url}   Runs per route: {args.runs}")

    try:
        requests.get(args.url, timeout=5)
    except Exception as e:
        print(f"\n[ERROR] Cannot reach {args.url}: {e}")
        print("Make sure the API is running (docker-compose up or ./manage.py runserver)")
        sys.exit(1)

    results = run_benchmarks(args.url, args.runs)
    cache_stats = fetch_cache_stats(args.url)
    print_summary(results, cache_stats)
    render_chart(results, args.chart)


if __name__ == "__main__":
    main()
