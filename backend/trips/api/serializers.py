"""Validate requests and build responses."""

from datetime import datetime
from math import isfinite

from rest_framework import serializers

from trips.domain.models import RiskLevel
from trips.providers import polyline
from trips.providers.open_meteo import request_params
from trips.services.planner import AssessedCheckpoint, AssessedRoute, TripAnalysis, TripPlan
from trips.services.routing import distance_miles

# The contiguous United States. Places just across the border can also fall inside this box.
US_LAT, US_LON = (24.3, 49.5), (-125.0, -66.8)
OUTSIDE_US = "Must be in the contiguous United States."
MIN_TRIP_MILES = 1


class FiniteFloatField(serializers.FloatField):
    """A number that is not NaN, which would otherwise pass every range check."""

    def to_internal_value(self, data) -> float:
        value = super().to_internal_value(data)
        if not isfinite(value):
            self.fail("invalid")
        return value


class LocalDateTimeField(serializers.DateTimeField):
    """A clock time without a zone. The base class would label it as UTC."""

    def enforce_timezone(self, value: datetime) -> datetime:
        return value


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    lat = FiniteFloatField()
    lon = FiniteFloatField()

    def validate(self, place: dict) -> dict:
        in_lat = US_LAT[0] <= place["lat"] <= US_LAT[1]
        in_lon = US_LON[0] <= place["lon"] <= US_LON[1]
        if not (in_lat and in_lon):
            raise serializers.ValidationError(OUTSIDE_US)
        return place


class TripRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    # Local to the origin, so a value with a UTC offset is rejected.
    departure_local = LocalDateTimeField(input_formats=["%Y-%m-%dT%H:%M"])
    load_lb = FiniteFloatField(min_value=0, max_value=80_000)
    interval_miles = serializers.ChoiceField(choices=[10, 25, 50])

    def validate_departure_local(self, value: datetime) -> datetime:
        # Python dates end with the year 9999, so adding hours to such a date would crash.
        if value.year >= 9999:
            raise serializers.ValidationError("Enter a valid date.")
        return value

    def validate(self, trip: dict) -> dict:
        origin, destination = trip["origin"], trip["destination"]
        gap = distance_miles(
            (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"])
        )
        if gap < MIN_TRIP_MILES:
            raise serializers.ValidationError(
                {"destination": "Must be at least 1 mile from the origin."}
            )
        return trip


class GeocodeQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=100)


def plan_response(plan: TripPlan) -> dict:
    return {
        "weather": {
            "cells": [{"lat": lat, "lon": lon} for lat, lon in plan.centers.values()],
            "params": request_params(plan.first_hour, plan.last_hour),
        }
    }


def trip_response(analysis: TripAnalysis) -> dict:
    ids = [f"r{number}" for number in range(1, len(analysis.routes) + 1)]
    result = analysis.recommendation
    ranks = {index: rank for rank, index in enumerate(result.ranking, start=1)}
    return {
        "recommendation": {
            "status": result.status,
            "route_id": _id_at(ids, result.recommended),
            "least_risky_route_id": _id_at(ids, result.least_risky),
            "reason": result.reason,
        },
        "routes": [
            _route(route_id, ranks.get(index), route)
            for index, (route_id, route) in enumerate(zip(ids, analysis.routes, strict=True))
        ],
        "heatmap": {
            "start_utc": _iso(analysis.departure_utc),
            "cell_size_deg": analysis.cell_size_deg,
            "cells": [
                {"lat": cell.center[0], "lon": cell.center[1], "levels": cell.levels}
                for cell in analysis.cells
            ],
            "worst_levels": analysis.worst_levels,
        },
        "warnings": analysis.warnings,
    }


def _id_at(ids: list[str], index: int | None) -> str | None:
    return None if index is None else ids[index]


def _route(route_id: str, rank: int | None, route: AssessedRoute) -> dict:
    road, summary = route.option.route, route.summary
    return {
        "id": route_id,
        "name": route.option.name,
        "rank": rank,
        "distance_miles": round(road.distance_miles, 1),
        "duration_s": round(road.duration_s),
        "geometry": polyline.encode([(point.lat, point.lon) for point in road.points]),
        "hourly_positions": [_rounded(position) for position in route.hourly_positions],
        "summary": {
            "average_risk": None
            if summary.average_risk is None
            else round(summary.average_risk, 2),
            "miles_by_level": {
                _level_name(level): _rounded_miles(miles)
                for level, miles in summary.miles_by_level.items()
            },
        },
        "checkpoints": [_checkpoint(assessed) for assessed in route.checkpoints],
    }


def _checkpoint(assessed: AssessedCheckpoint) -> dict:
    checkpoint, weather = assessed.checkpoint, assessed.weather
    lat, lon = _rounded((checkpoint.lat, checkpoint.lon))
    return {
        "mile": round(checkpoint.mile, 1),
        "represented_miles": round(checkpoint.represented_miles, 1),
        "lat": lat,
        "lon": lon,
        "eta_utc": _iso(checkpoint.eta_utc),
        "timezone": assessed.timezone,
        "weather": {
            "wind_mph": weather.wind_mph,
            "gust_mph": weather.gust_mph,
            "rain_in_hr": weather.rain_in_hr,
            "snow_in_hr": weather.snow_in_hr,
        },
        "risk": {
            "level": _level_name(assessed.risk.level),
            "cause": assessed.risk.cause,
            "cause_text": assessed.cause_text,
        },
    }


def _level_name(level: RiskLevel | None) -> str:
    return "UNKNOWN" if level is None else level.name


def _rounded_miles(miles: float) -> float:
    """Never round a real distance to zero, or a No Travel stretch could disappear."""
    return max(round(miles, 1), 0.1) if miles > 0 else 0.0


def _rounded(position: tuple[float, float]) -> list[float]:
    return [round(position[0], 5), round(position[1], 5)]


def _iso(time: datetime) -> str:
    return f"{time:%Y-%m-%dT%H:%M:%SZ}"
