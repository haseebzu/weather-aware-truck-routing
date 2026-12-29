"""Route selection. Roads here are simple made-up lines, so the expected overlap is clear."""

import time

import httpx
import pytest

from trips.domain.models import Route, RoutePoint
from trips.providers import ors
from trips.providers.http import NoRouteError, ProviderError
from trips.services import routing
from trips.services.routing import RouteOption, choose_hubs, distance_miles, select_routes
from trips.tests.conftest import recorded

ORIGIN, DESTINATION = (40.0, -100.0), (40.0, -90.0)
DALLAS, FORT_WORTH = (32.7767, -96.797), (32.7555, -97.3308)


def hub(name, position) -> routing.Hub:
    return routing.Hub(name, "I 1", ((position, 90),))


def road(*places, hours=10.0) -> Route:
    """A route of straight lines between (lat, lon) places."""
    miles = [0.0]
    for a, b in zip(places, places[1:], strict=False):
        miles.append(miles[-1] + distance_miles(a, b))
    return Route(
        tuple(
            RoutePoint(lat, lon, mile, hours * 3600 * mile / miles[-1])
            for (lat, lon), mile in zip(places, miles, strict=True)
        )
    )


def option(name, *middle, hours=10.0) -> RouteOption:
    return RouteOption(name, road(ORIGIN, *middle, DESTINATION, hours=hours))


BASE = option("base")
NORTH = option("north", (42, -95), hours=11)
SOUTH = option("south", (38, -95), hours=12)
FAR_NORTH = option("far north", (44, -95), hours=13)


def names(options) -> list[str]:
    return [option.name for option in options]


def test_keeps_the_base_and_the_two_fastest_others():
    assert names(select_routes(BASE, [FAR_NORTH, SOUTH, NORTH], 0.8)) == ["base", "north", "south"]


def test_base_is_kept_even_if_it_is_not_the_fastest():
    slow_base = option("base", hours=11.5)

    assert names(select_routes(slow_base, [SOUTH, NORTH], 0.8)) == ["base", "north", "south"]


def test_rejects_routes_over_one_and_a_half_times_the_fastest():
    limit = option("limit", (42, -95), hours=15)
    slow = option("slow", (38, -95), hours=15.1)

    assert names(select_routes(BASE, [limit, slow], 0.8)) == ["base", "limit"]


def test_rejects_duplicates_including_the_opposite_carriageway():
    same = option("same", hours=10.1)
    carriageway = RouteOption("parallel", road((40.001, -100), (40.001, -90), hours=10.2))

    assert names(select_routes(BASE, [same, carriageway, NORTH], 0.8)) == ["base", "north"]


def test_rejects_a_duplicate_of_another_candidate():
    copy = option("copy of north", (42, -95), hours=11.5)

    assert names(select_routes(BASE, [NORTH, copy], 0.8)) == ["base", "north"]


def test_overlap_limit_is_applied_to_the_shared_share():
    # Leaves the base road for about 15% of its length.
    mostly_shared = option("mostly shared", (40, -95.7), (40.2, -95), (40, -94.3), hours=10.5)

    assert names(select_routes(BASE, [mostly_shared], 0.8)) == ["base"]
    assert names(select_routes(BASE, [mostly_shared], 0.9)) == ["base", "mostly shared"]


def test_rejects_backtracking_around_a_waypoint():
    # Drives 40 miles north to the waypoint and back down the same road.
    spur = option("spur", (41, -96), (41, -95), (41.6, -95), (41, -95), (41, -94), hours=11)

    assert routing.retraced_miles(spur.route) > 30
    assert names(select_routes(BASE, [spur], 0.9)) == ["base"]


def test_a_normal_route_has_no_retraced_miles():
    assert routing.retraced_miles(NORTH.route) == 0


# Choosing hubs


def test_hubs_are_chosen_on_both_sides_and_the_smallest_detours_win():
    hubs = [
        hub("north near", (41.5, -95)),
        hub("north west", (41.5, -97.5)),
        hub("north east", (41.5, -92.5)),
        hub("north far", (43, -95)),
        hub("south near", (38.5, -96)),
        hub("south far", (37, -94)),
    ]

    chosen = {h.name for h in choose_hubs(BASE.route, hubs)}

    assert len(chosen) == 4
    assert sum(name.startswith("south") for name in chosen) == 2
    assert "north far" not in chosen


@pytest.mark.parametrize(
    ("name", "position"),
    [
        ("on the base route", (40.05, -95)),
        ("next to the origin", (40.8, -99.8)),
        ("huge detour", (50, -95)),
        ("behind the origin", (40, -106)),
    ],
)
def test_unsuitable_hubs_are_ignored(name, position):
    assert choose_hubs(BASE.route, [hub(name, position)]) == []


def test_one_sided_hubs_can_fill_all_places():
    hubs = [hub(str(lon), (42, lon)) for lon in (-98, -96, -94, -92)]

    assert len(choose_hubs(BASE.route, hubs)) == 4


@pytest.mark.parametrize(
    ("direction", "expected"), [(80, "east"), (-100, "west"), (170, "east"), (350, "west")]
)
def test_hub_uses_the_carriageway_that_matches_the_trip(direction, expected):
    positions = {"east": (39.0, -94.0), "west": (39.001, -94.0)}
    both = routing.Hub("Kansas City", "I 70", ((positions["east"], 95), (positions["west"], 275)))

    assert both.position_towards(direction) == positions[expected]


# The full search, with a fake routing API


@pytest.fixture
def fake_ors(monkeypatch):
    """Route requests through a dict of hub position -> Route or exception."""
    monkeypatch.setattr(
        routing, "HUBS", [hub("Northville", (42, -95)), hub("Southville", (38, -95))]
    )
    answers = {
        None: BASE.route,
        (42, -95): NORTH.route,
        (38, -95): SOUTH.route,
    }
    calls = []

    def fetch_routes(places, gross_tons, alternatives=1):
        calls.append((places, gross_tons, alternatives))
        answer = answers[places[1] if len(places) == 3 else None]
        if isinstance(answer, Exception):
            raise answer
        return [answer]

    monkeypatch.setattr(ors, "fetch_routes", fetch_routes)
    fetch_routes.answers, fetch_routes.calls = answers, calls
    return fetch_routes


def test_long_trip_uses_detours_through_hubs(fake_ors):
    plan = routing.find_routes(ORIGIN, DESTINATION, load_lb=42_000)

    assert names(plan.options) == ["Direct route", "via Northville", "via Southville"]
    assert plan.warnings == []
    # 42,000 lb load + 35,000 lb truck = 34.9 metric tons; no native alternatives over 100 km.
    assert {(tons, count) for _, tons, count in fake_ors.calls} == {(34.9, 1)}


def test_fewer_than_three_routes_gives_a_warning(fake_ors):
    fake_ors.answers[(38, -95)] = BASE.route  # a duplicate

    plan = routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000)

    assert names(plan.options) == ["Direct route", "via Northville"]
    assert plan.warnings == ["Only two distinct routes were found for this trip."]


def test_plan_is_cached(fake_ors):
    first = routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000)
    calls = len(fake_ors.calls)

    assert routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000) == first
    assert len(fake_ors.calls) == calls


def test_failed_detour_is_skipped_and_the_plan_is_cached_only_briefly(fake_ors, monkeypatch):
    fake_ors.answers[(38, -95)] = ProviderError("temporary")
    first = routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000)
    assert len(first.options) == 2

    # Planning and analysing a trip a moment apart must use the same routes.
    fake_ors.answers[(38, -95)] = SOUTH.route
    assert routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000) == first

    later = time.time() + routing.INCOMPLETE_CACHE_S + 1
    monkeypatch.setattr("django.core.cache.backends.locmem.time.time", lambda: later)
    assert len(routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000).options) == 3


def test_gross_weight_above_the_usual_limit_gives_a_warning(fake_ors):
    assert routing.find_routes(ORIGIN, DESTINATION, load_lb=45_000).warnings == []

    warning = routing.find_routes(ORIGIN, DESTINATION, load_lb=50_000).warnings[0]
    assert "85,000 lb" in warning


def test_no_connection_is_not_hidden_by_the_car_fallback(fake_ors, api):
    fake_ors.answers[None] = NoRouteError("2009")

    with pytest.raises(NoRouteError):
        routing.find_routes(ORIGIN, DESTINATION, load_lb=20_000)
    assert api.requests == []


def test_short_trip_names_a_detour_after_its_interstate(api, monkeypatch):
    # An interstate hub north of the direct road; the reply for it is a made-up distinct route.
    monkeypatch.setattr(
        routing, "HUBS", [routing.Hub("Fort Worth", "I 820", (((32.9, -97.1), 270),))]
    )
    native = recorded("ors_dallas_fort_worth.json")
    native["routes"] = native["routes"][:1]
    detour = road(DALLAS, (32.9, -97.1), FORT_WORTH, hours=0.8)
    real_fetch = ors.fetch_routes

    def fetch_routes(places, gross_tons, alternatives=1):
        return [detour] if len(places) == 3 else real_fetch(places, gross_tons, alternatives)

    monkeypatch.setattr(ors, "fetch_routes", fetch_routes)
    api.respond = lambda _: httpx.Response(200, json=native)

    plan = routing.find_routes(DALLAS, FORT_WORTH, load_lb=42_000)

    assert names(plan.options) == ["Direct route", "via I 820"]


def test_short_trip_uses_native_alternatives(api, monkeypatch):
    monkeypatch.setattr(routing, "HUBS", [])
    api.respond = lambda _: httpx.Response(200, json=recorded("ors_dallas_fort_worth.json"))

    plan = routing.find_routes(DALLAS, FORT_WORTH, load_lb=42_000)

    # The recorded reply has three routes, but one uses express lanes beside the same highway.
    assert names(plan.options) == ["Direct route", "via TX 183"]


def test_car_routes_are_used_with_a_warning_when_truck_routing_fails(api):
    def respond(request):
        if "osrm" in request.url.host:
            return httpx.Response(200, json=recorded("osrm_dallas_fort_worth.json"))
        return httpx.Response(503)

    api.respond = respond

    plan = routing.find_routes(DALLAS, FORT_WORTH, load_lb=42_000)

    assert plan.options[0].name == "Direct route"
    assert "not truck-specific" in plan.warnings[0]


def test_error_is_raised_when_both_routing_services_fail(api):
    api.respond = lambda _: httpx.Response(503)

    with pytest.raises(ProviderError, match="OSRM"):
        routing.find_routes(DALLAS, FORT_WORTH, load_lb=42_000)


def test_every_hub_is_on_an_interstate_in_the_contiguous_us():
    assert len(routing.HUBS) > 50
    for each in routing.HUBS:
        lat, lon = each.position
        assert 24 < lat < 50 and -125 < lon < -66, each.name


def test_every_hub_has_a_point_for_each_direction():
    for each in routing.HUBS:
        (first, bearing), (second, opposite) = each.points
        assert routing._angle_between(bearing, opposite) > 150, each.name
        assert 0 < distance_miles(first, second) < 0.2, each.name
