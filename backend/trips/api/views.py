from dataclasses import asdict

from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from trips.api.serializers import GeocodeQuerySerializer, TripRequestSerializer, trip_response
from trips.providers import geocoder
from trips.services.planner import analyze_trip


class HealthView(APIView):
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class AnalyzeTripView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "analyze"

    def post(self, request: Request) -> Response:
        serializer = TripRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        trip = serializer.validated_data
        analysis = analyze_trip(
            origin=(trip["origin"]["lat"], trip["origin"]["lon"]),
            destination=(trip["destination"]["lat"], trip["destination"]["lon"]),
            departure_local=trip["departure_local"],
            load_lb=trip["load_lb"],
            interval_miles=trip["interval_miles"],
        )
        return Response(trip_response(analysis))


class GeocodeView(APIView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "geocode"

    def get(self, request: Request) -> Response:
        serializer = GeocodeQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        places = geocoder.search(serializer.validated_data["q"])
        return Response({"results": [asdict(place) for place in places]})
