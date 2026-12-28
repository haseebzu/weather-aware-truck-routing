"""Car routing from the public OSRM server. Used only when truck routing is unavailable."""

from trips.domain.checkpoints import build_route
from trips.domain.models import Route, Step
from trips.providers import polyline
from trips.providers.http import MALFORMED_RESPONSE, NoRouteError, ProviderError, request
from trips.providers.ors import METERS_PER_MILE

URL = "https://router.project-osrm.org/route/v1/driving"


def fetch_routes(
    origin: tuple[float, float], destination: tuple[float, float], alternatives: int
) -> list[Route]:
    """Return car routes between two (lat, lon) places, best first, in a single request."""
    places = ";".join(f"{lon},{lat}" for lat, lon in (origin, destination))
    response = request(
        "OSRM",
        "GET",
        f"{URL}/{places}",
        params={
            "alternatives": alternatives,
            "steps": "true",
            "overview": "false",
            "geometries": "polyline",
        },
    )
    try:
        data = response.json()
        if data["code"] in ("NoRoute", "NoSegment"):
            raise NoRouteError(f"OSRM error {data['code']}")
        if data["code"] != "Ok":
            raise ProviderError(f"OSRM returned {response.status_code}, code {data['code']}")
        return [_parse_route(route) for route in data["routes"]]
    except MALFORMED_RESPONSE as error:
        raise ProviderError("OSRM returned an unexpected response") from error


def _parse_route(data: dict) -> Route:
    """Join the steps. Unlike openrouteservice, OSRM gives each step its own geometry."""
    coords: list[tuple[float, float]] = []
    steps = []
    for leg in data["legs"]:
        for step in leg["steps"]:
            points = polyline.decode(step["geometry"])
            # A step starts where the previous one ended, so skip the repeated point.
            coords.extend(points[1:] if coords else points)
            last = len(coords) - 1
            steps.append(
                Step(
                    first=last - (len(points) - 1),
                    last=last,
                    miles=step["distance"] / METERS_PER_MILE,
                    duration_s=step["duration"],
                    road=step.get("ref") or step["name"],
                )
            )
    return build_route(coords, steps)
