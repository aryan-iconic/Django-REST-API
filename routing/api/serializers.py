from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        max_length=200,
        help_text="Starting location within the USA (e.g. 'Chicago, IL')",
    )
    destination = serializers.CharField(
        max_length=200,
        help_text="Destination within the USA (e.g. 'Denver, CO')",
    )

    def validate_start(self, value):
        if not value.strip():
            raise serializers.ValidationError("Start location cannot be empty.")
        return value.strip()

    def validate_destination(self, value):
        if not value.strip():
            raise serializers.ValidationError("Destination cannot be empty.")
        return value.strip()

    def validate(self, data):
        if data.get("start", "").lower() == data.get("destination", "").lower():
            raise serializers.ValidationError(
                "Start and destination must be different locations."
            )
        return data


class FuelStopSerializer(serializers.Serializer):
    name = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    lat = serializers.FloatField()
    lon = serializers.FloatField()
    price_per_gallon = serializers.FloatField()
    gallons = serializers.FloatField()
    cost_usd = serializers.FloatField()
    miles_from_start = serializers.FloatField()
    reason = serializers.CharField(required=False, allow_blank=True)


class TimingsSerializer(serializers.Serializer):
    geocoding_seconds = serializers.FloatField(required=False)
    osrm_routing_seconds = serializers.FloatField(required=False)
    fuel_optimization_seconds = serializers.FloatField(required=False)
    total_seconds = serializers.FloatField(required=False)
    cache_hit = serializers.BooleanField(required=False)


class OptimizationSummarySerializer(serializers.Serializer):
    stations_evaluated = serializers.IntegerField()
    stations_selected = serializers.IntegerField()
    max_range_miles = serializers.IntegerField()
    strategy = serializers.CharField()


class RouteResponseSerializer(serializers.Serializer):
    start = serializers.CharField()
    destination = serializers.CharField()
    distance_miles = serializers.FloatField()
    duration_hours = serializers.FloatField()
    total_fuel_cost_usd = serializers.FloatField()
    fuel_stops = FuelStopSerializer(many=True)
    optimization_summary = OptimizationSummarySerializer(required=False)
    _timings = TimingsSerializer(required=False)
    _cached = serializers.BooleanField(required=False)
