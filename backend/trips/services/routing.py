"""Find up to three genuinely different routes between two places."""

import json
import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from math import asin, atan2, cos, degrees, radians, sin, sqrt
from pathlib import Path

from django.core.cache import caches

from trips.domain.checkpoints import sample_points
from trips.domain.corridor import cells_crossed
from trips.domain.models import Route
from trips.providers import ors, osrm
from trips.providers.http import NoRouteError, ProviderError

logger = logging.getLogger(__name__)

Position = tuple[float, float]  # lat, lon

EMPTY_TRUCK_LB = 35_000
USUAL_GROSS_LIMIT_LB = 80_000
TONS_PER_LB = 0.00045359237
CACHE_S = 6 * 60 * 60
INCOMPLETE_CACHE_S = 2 * 60

ROUTES_WANTED = 3
MAX_DURATION_RATIO = 1.5
OVERLAP_LIMITS = (0.8, 0.9)  # the second is tried only if the first leaves fewer than three

# Roads are compared by the small grid cells they cross, about 0.7 miles wide.
OVERLAP_CELL_DEG = 0.01
MAX_RETRACED_MILES = 5

MAX_HUBS = 4
MAX_HUBS_PER_SIDE = 2
# Fractions of the straight-line trip length.
MIN_HUB_OFFSET = 0.08  # from the base route, or the detour would mostly repeat it
MIN_HUB_SPACING = 0.15  # from the trip ends and from other chosen hubs
MAX_HUB_DETOUR = 1.4


@dataclass(frozen=True)
class Hub:
    """A place on an interstate, with one point for each direction of travel."""

    name: str
    interstate: str
    points: tuple[tuple[Position, float], ...]
    """Each position with the direction traffic moves there, in degrees from north."""

    @property
    def position(self) -> Position:
        return self.points[0][0]

    def position_towards(self, bearing: float) -> Position:
        """Pick the carriageway that best matches a direction, to avoid turning around."""
        return min(self.points, key=lambda point: _angle_between(point[1], bearing))[0]


@dataclass(frozen=True)
class RouteOption:
    name: str
    route: Route


@dataclass(frozen=True)
class RoutePlan:
    options: list[RouteOption]
    warnings: list[str]


def _load_hubs() -> list[Hub]:
    path = Path(__file__).resolve().parent.parent / "data" / "hubs.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        Hub(
            row["name"],
            row["interstate"],
            tuple(((p["lat"], p["lon"]), p["bearing"]) for p in row["points"]),
        )
        for row in rows
    ]


HUBS = _load_hubs()


def find_routes(origin: Position, destination: Position, load_lb: float) -> RoutePlan:
    """Return one to three distinct routes. The first is always the most direct one.

    Raises NoRouteError if the places are not connected, or ProviderError if both routing
    services fail.
    """
    gross_lb = load_lb + EMPTY_TRUCK_LB
    gross_tons = round(gross_lb * TONS_PER_LB, 1)
    key = ":".join(f"{number:.4f}" for number in (*origin, *destination, gross_tons))
    plan = caches["routes"].get(key)
    if plan is None:
        plan, is_complete = _plan_routes(origin, destination, gross_tons)
        # If a temporary failure made the plan worse, keep it only while the browser downloads
        # the weather, so that planning and analysis use the same routes.
        caches["routes"].set(key, plan, CACHE_S if is_complete else INCOMPLETE_CACHE_S)

    if gross_lb > USUAL_GROSS_LIMIT_LB:
        warning = (
            f"Estimated gross weight is {gross_lb:,.0f} lb, above the usual US limit of "
            f"{USUAL_GROSS_LIMIT_LB:,} lb. Permits may be required."
        )
        return RoutePlan(plan.options, [*plan.warnings, warning])
    return plan


def _plan_routes(
    origin: Position, destination: Position, gross_tons: float
) -> tuple[RoutePlan, bool]:
    warnings = []
    try:
        options, is_complete = _truck_options(origin, destination, gross_tons)
    except ProviderError as error:
        logger.error("Truck routing unavailable, using OSRM: %s", error)
        options, is_complete = _car_options(origin, destination), False
        warnings.append(
            "Truck routing is unavailable. These routes are not truck-specific: they may use "
            "roads closed to trucks, and arrival times may be too early."
        )
    if len(options) < ROUTES_WANTED:
        found = "Only one route was" if len(options) == 1 else "Only two distinct routes were"
        warnings.append(f"{found} found for this trip.")
    return RoutePlan(options, warnings), is_complete


def _truck_options(
    origin: Position, destination: Position, gross_tons: float
) -> tuple[list[RouteOption], bool]:
    """Return the selected routes and whether every request succeeded."""
    ends = [origin, destination]
    base = RouteOption("Direct route", ors.fetch_routes(ends, gross_tons)[0])
    candidates: list[RouteOption] = []
    is_complete = True

    is_short = base.route.distance_miles <= ors.MAX_ALTERNATIVES_MILES
    if is_short:
        try:
            routes = ors.fetch_routes(ends, gross_tons, ors.MAX_ALTERNATIVES)
            candidates = _name_alternatives(routes)
        except (NoRouteError, ProviderError) as error:
            logger.warning("No native alternatives: %s", error)
            is_complete = not isinstance(error, ProviderError)
        selected = select_routes(base, candidates, OVERLAP_LIMITS[0])
        if len(selected) == ROUTES_WANTED:
            return selected, is_complete

    hubs = choose_hubs(base.route, HUBS)
    bearing = _bearing(origin, destination)

    def fetch_detour(hub: Hub) -> RouteOption | ProviderError | None:
        try:
            places = [origin, hub.position_towards(bearing), destination]
            route = ors.fetch_routes(places, gross_tons)[0]
            # On a short trip the hub's city may be the destination itself.
            return RouteOption(f"via {hub.interstate if is_short else hub.name}", route)
        except NoRouteError:
            return None
        except ProviderError as error:
            logger.warning("Detour via %s failed: %s", hub.name, error)
            return error

    with ThreadPoolExecutor(MAX_HUBS) as pool:
        for result in pool.map(fetch_detour, hubs):
            if isinstance(result, RouteOption):
                candidates.append(result)
            elif result is not None:
                is_complete = False
    return _select_with_relaxed_limit(base, candidates), is_complete


def _car_options(origin: Position, destination: Position) -> list[RouteOption]:
    """Use one request only: the public OSRM server asks clients to keep usage light."""
    base, *others = osrm.fetch_routes(origin, destination, ROUTES_WANTED)
    return _select_with_relaxed_limit(RouteOption("Direct route", base), _name_alternatives(others))


def _name_alternatives(routes: Iterable[Route]) -> list[RouteOption]:
    options: list[RouteOption] = []
    for route in routes:
        name = f"via {route.main_road}"
        if not route.main_road or name in {option.name for option in options}:
            name = f"Alternative {len(options) + 1}"
        options.append(RouteOption(name, route))
    return options


def _select_with_relaxed_limit(
    base: RouteOption, candidates: Sequence[RouteOption]
) -> list[RouteOption]:
    selected: list[RouteOption] = []
    for limit in OVERLAP_LIMITS:
        selected = select_routes(base, candidates, limit)
        if len(selected) == ROUTES_WANTED:
            break
    return selected


def select_routes(
    base: RouteOption, candidates: Sequence[RouteOption], overlap_limit: float
) -> list[RouteOption]:
    """Return the base route and the fastest two candidates that are reasonable and distinct."""
    fastest_s = min(option.route.duration_s for option in (base, *candidates))
    selected = [base]
    selected_cells = [_cells(base.route)]

    for option in sorted(candidates, key=lambda option: option.route.duration_s):
        if len(selected) == ROUTES_WANTED:
            break
        if option.route.duration_s > MAX_DURATION_RATIO * fastest_s:
            continue
        if retraced_miles(option.route) > MAX_RETRACED_MILES:
            continue
        cells = _cells(option.route)
        if any(_overlap(cells, other) > overlap_limit for other in selected_cells):
            continue
        selected.append(option)
        selected_cells.append(cells)
    return selected


def _cells(route: Route) -> set[tuple[int, int]]:
    return cells_crossed([(p.lat, p.lon) for p in route.points], OVERLAP_CELL_DEG)


def _overlap(cells: set[tuple[int, int]], other: set[tuple[int, int]]) -> float:
    """Return the share of a route that runs along another one.

    Neighbouring cells count, so opposite carriageways of one road are treated as the same road.
    """
    nearby = {
        (row + dy, column + dx) for row, column in other for dy in (-1, 0, 1) for dx in (-1, 0, 1)
    }
    return len(cells & nearby) / len(cells)


def retraced_miles(route: Route) -> float:
    """Return how many miles pass through a place the route already visited earlier."""
    interval = 0.25
    first_visit: dict[tuple[int, int], float] = {}
    retraced = 0.0
    for point in sample_points(route, interval):
        cell = (round(point.lat / OVERLAP_CELL_DEG), round(point.lon / OVERLAP_CELL_DEG))
        # A winding road can stay in one cell for a while, so ignore very recent visits.
        if point.mile - first_visit.setdefault(cell, point.mile) > 3:
            retraced += interval
    return retraced


def choose_hubs(base: Route, hubs: Iterable[Hub]) -> list[Hub]:
    """Pick up to four hubs, on both sides of the base route, that add the least distance."""
    origin, *_, destination = samples = [
        (p.lat, p.lon) for p in sample_points(base, max(base.distance_miles / 100, 0.1))
    ]
    trip = distance_miles(origin, destination)
    if trip == 0:
        return []

    suitable = []
    for hub in hubs:
        from_origin = distance_miles(origin, hub.position)
        to_destination = distance_miles(hub.position, destination)
        detour = (from_origin + to_destination) / trip
        nearest = min(range(len(samples)), key=lambda i: distance_miles(samples[i], hub.position))
        if (
            detour <= MAX_HUB_DETOUR
            and min(from_origin, to_destination) >= MIN_HUB_SPACING * trip
            and distance_miles(samples[nearest], hub.position) >= MIN_HUB_OFFSET * trip
        ):
            before = samples[max(nearest - 1, 0)]
            after = samples[min(nearest + 1, len(samples) - 1)]
            suitable.append((detour, _is_left_of(before, after, hub.position), hub))
    suitable.sort(key=lambda item: item[0])

    chosen: list[Hub] = []
    per_side = {True: 0, False: 0}
    # First balance the two sides, then fill any remaining places from either side.
    for side_limit in (MAX_HUBS_PER_SIDE, MAX_HUBS):
        for _, side, hub in suitable:
            is_spaced = all(
                distance_miles(hub.position, other.position) >= MIN_HUB_SPACING * trip
                for other in chosen
            )
            if len(chosen) < MAX_HUBS and per_side[side] < side_limit and is_spaced:
                chosen.append(hub)
                per_side[side] += 1
    return chosen


def _is_left_of(start: Position, end: Position, point: Position) -> bool:
    """Tell which side of the line from start to end a point is on."""
    north, east = end[0] - start[0], end[1] - start[1]
    return east * (point[0] - start[0]) - north * (point[1] - start[1]) > 0


def _bearing(start: Position, end: Position) -> float:
    """Return the approximate direction in degrees from north."""
    north = end[0] - start[0]
    east = (end[1] - start[1]) * cos(radians((start[0] + end[0]) / 2))
    return degrees(atan2(east, north))


def _angle_between(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def distance_miles(a: Position, b: Position) -> float:
    lat_a, lon_a, lat_b, lon_b = map(radians, (*a, *b))
    h = sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
    return 3958.8 * 2 * asin(sqrt(h))
