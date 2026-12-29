from dataclasses import asdict

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from trips.api.serializers import (
    GeocodeQuerySerializer,
    TripRequestSerializer,
    plan_response,
    trip_response,
)
from trips.providers import geocoder
from trips.services.planner import TripPlan, analyze_trip, plan_trip


class HealthView(APIView):
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class PlanTripView(APIView):
    """Step 1: find the routes and tell the browser which forecasts to download."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "plan"

    def post(self, request: Request) -> Response:
        plan, _ = _plan(request)
        return Response(plan_response(plan))


class AnalyzeTripView(APIView):
    """Step 2: score the same trip with the forecasts the browser downloaded."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analyze"

    def post(self, request: Request) -> Response:
        plan, load_lb = _plan(request)
        return Response(trip_response(analyze_trip(plan, load_lb, request.data.get("forecasts"))))


class GeocodeView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "geocode"

    def get(self, request: Request) -> Response:
        serializer = GeocodeQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        places = geocoder.search(serializer.validated_data["q"])
        return Response({"results": [asdict(place) for place in places]})


def _plan(request: Request) -> tuple[TripPlan, float]:
    serializer = TripRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    trip = serializer.validated_data
    plan = plan_trip(
        origin=(trip["origin"]["lat"], trip["origin"]["lon"]),
        destination=(trip["destination"]["lat"], trip["destination"]["lon"]),
        departure_local=trip["departure_local"],
        load_lb=trip["load_lb"],
        interval_miles=trip["interval_miles"],
    )
    return plan, trip["load_lb"]
