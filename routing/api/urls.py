from django.urls import path
from routing.api.views import RouteView, CacheStatsView

urlpatterns = [
    path("route/", RouteView.as_view(), name="route"),
    path("cache-stats/", CacheStatsView.as_view(), name="cache-stats"),
]
