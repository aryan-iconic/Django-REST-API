import logging
from django.apps import AppConfig

logger = logging.getLogger(__name__)


class RoutingConfig(AppConfig):
    name = "routing"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        """Load fuel data into memory once at startup. Never runs per-request."""
        try:
            from routing.services.fuel_loader import FuelLoader
            FuelLoader.load()
        except Exception as e:
            logger.error(f"Failed to load fuel data at startup: {e}")
