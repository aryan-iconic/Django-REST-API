from django.urls import path, include
from routing.api.views import MapView

urlpatterns = [
    path("map/", MapView.as_view(), name="map"),
    path("api/v1/", include("routing.api.urls")),
]
