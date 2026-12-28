"""Truck routing from openrouteservice."""

from collections.abc import Sequence

from django.conf import settings

from trips.domain.checkpoints import build_route
from trips.domain.models import Route, Step
from trips.providers import polyline
from trips.providers.http import MALFORMED_RESPONSE, NoRouteError, ProviderError, request

URL = "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/json"
METERS_PER_MILE = 1609.344

MAX_ALTERNATIVES = 3
MAX_ALTERNATIVES_MILES = 100_000 / METERS_PER_MILE

# 2004: longer than the service allows. 2009: no connection. 2010: no road near a place.
NO_ROUTE_CODES = {2004, 2009, 2010}


def fetch_routes(
    places: Sequence[tuple[float, float]], gross_tons: float, alternatives: int = 1
) -> list[Route]:
    """Return truck routes through the (lat, lon) places, best first."""
    body = {
        "coordinates": [[lon, lat] for lat, lon in places],
        "options": {
            "vehicle_type": "hgv",  # without this, the restrictions are ignored
            "profile_params": {"restrictions": {"weight": gross_tons}},
        },
    }
    if alternatives > 1:
        # Match the overlap and duration limits used when selecting routes.
        body["alternative_routes"] = {
            "target_count": alternatives,
            "share_factor": 0.8,
            "weight_factor": 1.5,
        }

    response = request(
        "openrouteservice",
        "POST",
        URL,
        json=body,
        headers={"Authorization": settings.HEIGIT_API_KEY},
    )
    if response.status_code != 200:
        code = _error_code(response)
        if code in NO_ROUTE_CODES:
            raise NoRouteError(f"openrouteservice error {code}")
        raise ProviderError(f"openrouteservice returned {response.status_code}, code {code}")

    try:
        return [_parse_route(route) for route in response.json()["routes"]]
    except MALFORMED_RESPONSE as error:
        raise ProviderError("openrouteservice returned an unexpected response") from error


def _parse_route(data: dict) -> Route:
    steps = [
        Step(
            first=step["way_points"][0],
            last=step["way_points"][1],
            miles=step["distance"] / METERS_PER_MILE,
            duration_s=step["duration"],
            road=step["name"],
        )
        for segment in data["segments"]
        for step in segment["steps"]
    ]
    return build_route(polyline.decode(data["geometry"]), steps)


def _error_code(response) -> int | None:
    try:
        return response.json()["error"]["code"]
    except (KeyError, TypeError, ValueError):  # key errors use a plain string here
        return None
