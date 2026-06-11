"""
CacheService: Redis-backed route cache with hit/miss telemetry.

Key   = MD5 of normalised (start, destination) pair  →  stable, collision-free.
TTL   = 6 hours (configurable via ROUTE_CACHE_TTL env var).
Store = django_redis (configured in settings.py).
       Falls back to LocMemCache automatically if Redis is unavailable
       (IGNORE_EXCEPTIONS=True in OPTIONS).

Telemetry counters are stored in Redis so they survive restarts and
are shared across all Gunicorn workers.  They reset only when Redis
is flushed. stats() returns hit_rate as a percentage.
"""
import hashlib
import logging
from django.core.cache import cache
from django.conf import settings

logger = logging.getLogger(__name__)

CACHE_TTL = getattr(settings, "ROUTE_CACHE_TTL", 60 * 60 * 6)

_HITS_KEY = "fuelroute:meta:cache_hits"
_MISSES_KEY = "fuelroute:meta:cache_misses"


class CacheService:

    @staticmethod
    def _key(start: str, destination: str) -> str:
        raw = f"{start.lower().strip()}|||{destination.lower().strip()}"
        return "route_v2_" + hashlib.md5(raw.encode()).hexdigest()



    @staticmethod
    def get(start: str, destination: str):
        key = CacheService._key(start, destination)
        result = cache.get(key)
        if result is not None:
            logger.info(f"Cache HIT: {start} → {destination}")
            CacheService._increment(_HITS_KEY)
        else:
            logger.debug(f"Cache MISS: {start} → {destination}")
            CacheService._increment(_MISSES_KEY)
        return result

    @staticmethod
    def set(start: str, destination: str, data: dict) -> None:
        key = CacheService._key(start, destination)
        cache.set(key, data, CACHE_TTL)
        logger.debug(f"Cached route: {start} → {destination} (TTL {CACHE_TTL}s)")

    @staticmethod
    def invalidate(start: str, destination: str) -> None:
        key = CacheService._key(start, destination)
        cache.delete(key)
        logger.info(f"Invalidated cache: {start} → {destination}")



    @staticmethod
    def stats() -> dict:
        """
        Returns cache performance stats.
        Example:
            {
                "hits": 1842,
                "misses": 87,
                "total": 1929,
                "hit_rate_pct": 95.49
            }
        """
        hits = int(cache.get(_HITS_KEY) or 0)
        misses = int(cache.get(_MISSES_KEY) or 0)
        total = hits + misses
        hit_rate = round((hits / total * 100), 2) if total else 0.0
        return {
            "hits": hits,
            "misses": misses,
            "total": total,
            "hit_rate_pct": hit_rate,
        }

    @staticmethod
    def reset_stats() -> None:
        """Reset counters (useful in tests)."""
        cache.delete(_HITS_KEY)
        cache.delete(_MISSES_KEY)



    @staticmethod
    def _increment(key: str) -> None:
        """Atomic increment; initialises to 1 if key missing."""
        try:
            cache.incr(key)
        except ValueError:
            cache.set(key, 1, timeout=None)
        except Exception:
            pass
