import pytest

from trips.domain.models import RiskLevel
from trips.domain.recommend import RouteSummary, Status, rank_key, recommend, summarise

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel


def summary(
    hours=10.0, no_travel=0.0, severe=0.0, high=0.0, average=0.0, unknown=0.0
) -> RouteSummary:
    miles = {LOW: 500, MODERATE: 0, HIGH: high, SEVERE: severe, NO_TRAVEL: no_travel, None: unknown}
    return RouteSummary(miles_by_level=miles, average_risk=average, duration_s=hours * 3600)


def best(*summaries) -> int:
    return recommend(list(summaries)).recommended


def test_summary_adds_miles_by_level_and_weights_the_average():
    result = summarise([(30, LOW), (10, HIGH), (10, HIGH), (50, MODERATE)], duration_s=3600)

    assert result.miles_by_level[LOW] == 30
    assert result.miles_by_level[HIGH] == 20
    assert result.miles_by_level[SEVERE] == 0
    assert result.average_risk == pytest.approx((20 * 2 + 50 * 1) / 100)


def test_unknown_miles_are_reported_and_left_out_of_the_average():
    result = summarise([(10, HIGH), (90, None)], duration_s=3600)

    assert result.miles_by_level[None] == 90
    assert result.miles_by_level[LOW] == 0
    assert result.average_risk == 2


def test_route_with_no_known_weather_has_no_average():
    assert summarise([(10, None)], duration_s=3600).average_risk is None


def test_architecture_example_ranks_c_then_b_then_a():
    a = summary(severe=40, high=10, average=0.6, hours=10)
    b = summary(high=25, average=0.4, hours=11 + 10 / 60)
    c = summary(average=0.4, hours=11 + 40 / 60)

    assert recommend([a, b, c]).ranking == (2, 1, 0)


@pytest.mark.parametrize(
    ("winner", "loser"),
    [
        pytest.param(
            summary(severe=300, high=300, average=3, hours=20),
            summary(no_travel=5),
            id="no travel loses to severe",
        ),
        pytest.param(summary(high=300, hours=20), summary(severe=5), id="fewer severe miles"),
        pytest.param(summary(average=0.9, hours=20), summary(high=5), id="fewer high miles"),
        pytest.param(summary(average=0.3, hours=20), summary(average=0.5), id="lower average"),
        pytest.param(summary(hours=9), summary(hours=10), id="shorter time"),
    ],
)
def test_each_tie_break(winner, loser):
    assert best(winner, loser) == 0
    assert best(loser, winner) == 1


def test_small_differences_are_rounded_away_so_time_decides():
    slower = summary(severe=2.1, high=7.1, average=0.41, hours=12)
    faster = summary(severe=2.4, high=7.4, average=0.44, hours=10)

    assert rank_key(slower)[:-1] == rank_key(faster)[:-1]
    assert best(slower, faster) == 1


def test_any_no_travel_distance_loses_to_none_even_when_it_rounds_to_zero():
    assert best(summary(no_travel=0.4, hours=8), summary(severe=100, hours=20)) == 1


def test_no_safe_route_is_not_recommended_but_names_the_least_risky():
    result = recommend([summary(no_travel=50), summary(no_travel=12), summary(no_travel=30)])

    assert result.status == Status.NO_SAFE_ROUTE
    assert result.recommended is None
    assert result.least_risky == 1
    assert "delay" in result.reason.lower()


def test_tiny_no_travel_distance_on_every_route_is_still_unsafe():
    assert recommend([summary(no_travel=0.2)]).status == Status.NO_SAFE_ROUTE


def test_missing_weather_on_any_route_prevents_a_recommendation():
    result = recommend([summary(), summary(unknown=3)])

    assert result.status == Status.INCOMPLETE
    assert result.recommended is None
    assert result.ranking == ()


def test_no_safe_route_takes_priority_over_missing_weather():
    result = recommend([summary(no_travel=20), summary(no_travel=10, unknown=100)])

    assert result.status == Status.NO_SAFE_ROUTE


@pytest.mark.parametrize(
    ("summaries", "expected"),
    [
        (
            [summary(high=20, hours=10), summary(hours=10 + 25 / 60)],
            "No Severe or High miles; 25 min longer than the fastest route, "
            "which has 20 High miles.",
        ),
        ([summary(hours=9), summary(hours=10)], "No Severe or High miles; the fastest route."),
        (
            [summary(severe=40, hours=9), summary(severe=12, high=0.4, hours=10 + 10 / 60)],
            "12 Severe miles and under 1 High mile; 1 h 10 min longer than the fastest route, "
            "which has 40 Severe miles.",
        ),
    ],
)
def test_reason_explains_weather_and_time(summaries, expected):
    assert recommend(summaries).reason == expected


@pytest.mark.parametrize(
    ("fastest", "best", "drawback"),
    [
        (summary(no_travel=0.4), summary(severe=9, hours=11), "under 1 No Travel mile."),
        (summary(severe=5, high=50), summary(high=80, hours=11), "5 Severe miles."),
        (
            summary(average=0.5),
            summary(average=0.3, hours=11),
            "a higher average risk (0.5, not 0.3).",
        ),
    ],
)
def test_reason_says_why_the_fastest_route_lost(fastest, best, drawback):
    reason = recommend([fastest, best]).reason
    assert reason.endswith(f"1 h longer than the fastest route, which has {drawback}")
