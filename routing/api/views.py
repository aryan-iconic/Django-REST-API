import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from drf_spectacular.utils import extend_schema, OpenApiExample

from routing.api.serializers import RouteRequestSerializer, RouteResponseSerializer
from routing.services.route_service import RouteService

logger = logging.getLogger(__name__)


class RouteView(APIView):


    @extend_schema(
        request=RouteRequestSerializer,
        responses={200: RouteResponseSerializer},
        examples=[
            OpenApiExample(
                "Chicago to Denver",
                value={"start": "Chicago, IL", "destination": "Denver, CO"},
                request_only=True,
            ),
            OpenApiExample(
                "New York to Los Angeles",
                value={"start": "New York, NY", "destination": "Los Angeles, CA"},
                request_only=True,
            ),
        ],
        summary="Calculate optimal fuel stops for a US driving route",
        description=(
            "Accepts a start and destination within the USA. "
            "Calculates the driving route using OSRM (one API call), "
            "identifies cost-effective fuel stops from the provided price dataset "
            "(KDTree spatial indexing), and returns total fuel cost assuming "
            "500-mile vehicle range and 10 MPG economy."
        ),
    )
    def post(self, request):
        try:
            serializer = RouteRequestSerializer(data=request.data)
            if not serializer.is_valid():
                logger.warning(f"Serializer validation failed: {serializer.errors}")
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

            start = serializer.validated_data["start"]
            destination = serializer.validated_data["destination"]

            logger.debug(f"Processing route: {start} → {destination}")
            result = RouteService.get_route(start, destination)
            
            logger.debug(f"Route result type: {type(result)}, keys: {result.keys() if result else 'None'}")
            
            if result is None:
                logger.error("RouteService.get_route() returned None")
                return Response(
                    {"error": "Route calculation failed: no result returned"},
                    status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                )
            
            return Response(result, status=status.HTTP_200_OK)

        except ValueError as e:
            logger.warning(f"Route request error (ValueError): {e}")
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        except Exception as e:
            logger.exception(f"Unexpected error for {start if 'start' in locals() else '?'} → {destination if 'destination' in locals() else '?'}: {type(e).__name__}: {e}")
            return Response(
                {"error": "An unexpected error occurred. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class MapView(APIView):

    def get(self, request):
        from django.shortcuts import render
        return render(request, "map.html")


class CacheStatsView(APIView):


    def get(self, request):
        from routing.services.cache_service import CacheService
        return Response(CacheService.stats(), status=status.HTTP_200_OK)
