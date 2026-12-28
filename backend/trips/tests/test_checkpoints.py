from datetime import UTC, datetime, timedelta

import pytest

from trips.domain.checkpoints import (
    build_checkpoints,
    build_route,
    departure_to_utc,
    positions_every_hour,
)
from trips.domain.models import Route, RoutePoint, Step

DEPARTURE = datetime(2026, 12, 30, 15, tzinfo=UTC)


def straight_route(miles: float, hours: float = 1) -> Route:
    return Route((RoutePoint(40, -100, 0, 0), RoutePoint(40, -90, miles, hours * 3600)))


def test_architecture_example_of_60_miles_every_25():
    checkpoints = build_checkpoints(straight_route(60), 25, DEPARTURE)

    assert [c.mile for c in checkpoints] == [0, 25, 50, 60]
    assert [c.represented_miles for c in checkpoints] == [12.5, 25, 17.5, 5]


@pytest.mark.parametrize("interval", [10, 25, 50])
@pytest.mark.parametrize("miles", [0.4, 9.99, 10, 32.03, 50, 1003.7, 2789.456])
def test_represented_miles_add_up_to_the_route_distance(miles, interval):
    checkpoints = build_checkpoints(straight_route(miles), interval, DEPARTURE)

    assert sum(c.represented_miles for c in checkpoints) == pytest.approx(miles, abs=1e-6)


@pytest.mark.parametrize("miles", [50, 50.0001, 49.9999])
def test_destination_is_included_once(miles):
    checkpoints = build_checkpoints(straight_route(miles), 25, DEPARTURE)

    assert [c.mile for c in checkpoints] == [0, 25, miles]


def test_route_shorter_than_the_interval_has_start_and_destination():
    assert [c.mile for c in build_checkpoints(straight_route(6), 50, DEPARTURE)] == [0, 6]


def test_etas_follow_uneven_step_speeds():
    # 10 slow miles in 30 minutes, then 60 fast miles in 60 minutes.
    route = Route(
        (
            RoutePoint(40, -100, 0, 0),
            RoutePoint(40, -99, 10, 1800),
            RoutePoint(40, -98, 70, 5400),
        )
    )

    checkpoints = build_checkpoints(route, 10, DEPARTURE)

    minutes = [(c.eta_utc - DEPARTURE) / timedelta(minutes=1) for c in checkpoints]
    assert minutes == pytest.approx([0, 30, 40, 50, 60, 70, 80, 90])


def test_checkpoint_position_is_interpolated():
    checkpoint = build_checkpoints(straight_route(100), 25, DEPARTURE)[1]

    assert (checkpoint.lat, checkpoint.lon) == pytest.approx((40, -97.5))


def test_eta_crosses_midnight_into_the_next_day():
    late = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)

    destination = build_checkpoints(straight_route(60), 50, late)[-1]

    assert destination.eta_utc == datetime(2027, 1, 1, 0, 30, tzinfo=UTC)


def test_departure_is_converted_from_the_origin_time_zone():
    local = datetime(2026, 12, 30, 8)

    assert departure_to_utc(local, "America/Denver") == datetime(2026, 12, 30, 15, tzinfo=UTC)
    assert departure_to_utc(local, "America/Chicago") == datetime(2026, 12, 30, 14, tzinfo=UTC)


def test_departure_uses_the_offset_in_force_on_that_date():
    # Clocks go forward on 14 March 2027 in the US.
    before = departure_to_utc(datetime(2027, 3, 14, 1), "America/Denver")
    after = departure_to_utc(datetime(2027, 3, 14, 3), "America/Denver")

    assert after - before == timedelta(hours=1)


def test_departure_time_skipped_by_daylight_saving_is_rejected():
    with pytest.raises(ValueError, match="does not exist"):
        departure_to_utc(datetime(2027, 3, 14, 2, 30), "America/Denver")


def test_repeated_departure_time_uses_the_first_occurrence():
    # 01:30 happens twice on 7 November 2027. The first is daylight time, UTC-6.
    result = departure_to_utc(datetime(2027, 11, 7, 1, 30), "America/Denver")

    assert result == datetime(2027, 11, 7, 7, 30, tzinfo=UTC)


def test_build_route_spreads_each_step_over_its_points():
    # The middle point is halfway along the first step.
    coords = [(40, -100), (40, -99.5), (40, -99), (40, -98)]
    steps = [Step(0, 2, 20, 1200), Step(2, 3, 60, 3600), Step(3, 3, 0, 0)]

    route = build_route(coords, steps)

    assert [p.mile for p in route.points] == pytest.approx([0, 10, 20, 80])
    assert [p.seconds for p in route.points] == pytest.approx([0, 600, 1200, 4800])
    assert (route.distance_miles, route.duration_s) == pytest.approx((80, 4800))


def test_build_route_handles_a_step_whose_points_coincide():
    route = build_route([(40, -100), (40, -100)], [Step(0, 1, 0.1, 30)])

    assert (route.distance_miles, route.duration_s) == pytest.approx((0.1, 30))


@pytest.mark.parametrize(
    ("roads", "expected"),
    [
        (["Main Street", "Lincoln Highway, I 80", "I 80"], "I 80"),
        (["John W Carpenter Freeway, TX 183", "", ""], "TX 183"),
        (["Main Street", "-", ""], ""),
    ],
)
def test_main_road_is_the_numbered_road_used_most(roads, expected):
    coords = [(40, -100 + i) for i in range(4)]
    steps = [Step(i, i + 1, 10, 600, road) for i, road in enumerate(roads)]

    assert build_route(coords, steps).main_road == expected


def test_main_road_ignores_a_road_used_only_briefly():
    steps = [Step(0, 1, 95, 5000, "-"), Step(1, 2, 5, 300, "US 287")]

    assert build_route([(40, -100), (40, -99), (40, -98)], steps).main_road == ""


def test_hourly_positions_follow_the_truck_then_stay_at_the_destination():
    positions = positions_every_hour(straight_route(120, hours=2.5), hours=4)

    assert [lon for _, lon in positions] == pytest.approx([-100, -96, -92, -90, -90])


def test_hourly_positions_allow_repeated_first_points():
    start = RoutePoint(40, -100, 0, 0)
    route = Route((start, start, RoutePoint(40, -90, 60, 3600)))

    assert positions_every_hour(route, hours=1) == [(40, -100), (40, -90)]
