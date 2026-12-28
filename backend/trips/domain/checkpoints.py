"""Route timing, checkpoint sampling, ETAs and represented miles."""

import re
from bisect import bisect_left
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from math import cos, hypot, radians
from zoneinfo import ZoneInfo

from trips.domain.models import Checkpoint, Route, RoutePoint, Step

ROAD_NUMBER = re.compile(r"\b[A-Z]{1,2} \d+")

# A final sample this close to the destination is the destination.
MIN_GAP_MILES = 0.05


def departure_to_utc(local: datetime, timezone: str) -> datetime:
    """Convert a local departure to UTC. A time repeated by daylight saving means the first one."""
    zone = ZoneInfo(timezone)
    utc = local.replace(tzinfo=zone).astimezone(UTC)
    if utc.astimezone(zone).replace(tzinfo=None) != local:
        raise ValueError(f"{local:%Y-%m-%d %H:%M} does not exist in {timezone} (clocks go forward)")
    return utc


def build_route(coords: Sequence[tuple[float, float]], steps: Sequence[Step]) -> Route:
    """Give every (lat, lon) point its distance and driving time from the origin.

    The routing API reports distance and time per step. Within a step, both are shared out by the
    length of each segment, so speed is constant within a step but differs between steps.
    """
    points = [RoutePoint(*coords[0], mile=0.0, seconds=0.0)]
    for step in steps:
        segments = list(pairwise(coords[step.first : step.last + 1]))
        lengths = [_relative_length(a, b) for a, b in segments]
        total = sum(lengths)
        start = points[-1]
        covered = 0.0
        for index, (_, end) in enumerate(segments, start=1):
            covered += lengths[index - 1]
            share = covered / total if total else index / len(segments)
            points.append(
                RoutePoint(
                    *end,
                    mile=start.mile + step.miles * share,
                    seconds=start.seconds + step.duration_s * share,
                )
            )
    return Route(tuple(points), main_road=_main_road(steps))


def _main_road(steps: Sequence[Step]) -> str:
    """Return the numbered road, such as "I 80", that covers at least a quarter of the route."""
    miles_by_road: dict[str, float] = {}
    for step in steps:
        if match := ROAD_NUMBER.search(step.road):
            miles_by_road[match[0]] = miles_by_road.get(match[0], 0) + step.miles
    if not miles_by_road:
        return ""
    road = max(miles_by_road, key=miles_by_road.get)
    return road if miles_by_road[road] >= sum(step.miles for step in steps) / 4 else ""


def _relative_length(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Flat-earth length in degrees. Only used to compare short segments within one step."""
    return hypot(b[0] - a[0], (b[1] - a[1]) * cos(radians(a[0])))


def build_checkpoints(
    route: Route, interval_miles: float, departure_utc: datetime
) -> list[Checkpoint]:
    """Sample the start, every interval, and the destination.

    Each checkpoint represents the road halfway to its neighbours, so the represented miles add
    up to the route distance.
    """
    points = sample_points(route, interval_miles)
    middles = [(a.mile + b.mile) / 2 for a, b in pairwise(points)]
    edges = [0.0, *middles, route.distance_miles]
    return [
        Checkpoint(
            mile=point.mile,
            lat=point.lat,
            lon=point.lon,
            eta_utc=departure_utc + timedelta(seconds=point.seconds),
            represented_miles=end - start,
        )
        for point, (start, end) in zip(points, pairwise(edges), strict=True)
    ]


def sample_points(route: Route, interval_miles: float) -> list[RoutePoint]:
    """Return the start, a point every interval, and the destination."""
    point_miles = [point.mile for point in route.points]
    return [
        _point_at(route, point_miles, mile)
        for mile in _sample_miles(route.distance_miles, interval_miles)
    ]


def positions_every_hour(route: Route, hours: int) -> list[tuple[float, float]]:
    """Return where the truck is at departure and each hour after, staying put on arrival."""
    point_seconds = [point.seconds for point in route.points]
    positions = []
    for hour in range(hours + 1):
        seconds = min(hour * 3600, route.duration_s)
        index = bisect_left(point_seconds, seconds)
        if index == 0:
            positions.append((route.points[0].lat, route.points[0].lon))
            continue
        a, b = route.points[index - 1], route.points[index]
        share = (seconds - a.seconds) / (b.seconds - a.seconds)
        positions.append((a.lat + share * (b.lat - a.lat), a.lon + share * (b.lon - a.lon)))
    return positions


def _sample_miles(distance: float, interval: float) -> list[float]:
    miles = [0.0]
    while (following := len(miles) * interval) < distance - MIN_GAP_MILES:
        miles.append(following)
    return [*miles, distance]


def _point_at(route: Route, point_miles: list[float], mile: float) -> RoutePoint:
    """Interpolate position and time at a distance along the route."""
    index = bisect_left(point_miles, mile)
    if index == 0:
        return route.points[0]
    a, b = route.points[index - 1], route.points[index]
    share = (mile - a.mile) / (b.mile - a.mile)
    return RoutePoint(
        lat=a.lat + share * (b.lat - a.lat),
        lon=a.lon + share * (b.lon - a.lon),
        mile=mile,
        seconds=a.seconds + share * (b.seconds - a.seconds),
    )
