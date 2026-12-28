from datetime import UTC, datetime

import pytest

from trips.domain.corridor import build_grid, hourly_levels, worst_level
from trips.domain.models import HourlyForecast, RiskLevel

DEPARTURE = datetime(2026, 12, 30, 15, 20, tzinfo=UTC)


def test_grid_contains_every_cell_a_long_segment_crosses():
    grid = build_grid([[(40.0, -100.0), (40.0, -99.5)]])

    assert grid.cell_size_deg == 0.1
    centers = sorted(grid.center(cell) for cell in grid.cells)
    assert centers == [(40, -100), (40, -99.9), (40, -99.8), (40, -99.7), (40, -99.6), (40, -99.5)]


def test_diagonal_segment_cells_form_a_connected_chain():
    grid = build_grid([[(40.0, -100.0), (41.3, -97.8)]])

    cells = sorted(grid.cells, key=lambda cell: (cell[1], cell[0]))
    steps = [abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(cells, cells[1:], strict=False)]
    assert set(steps) == {1}


def test_every_point_on_a_route_is_in_the_grid():
    (lat_a, lon_a), (lat_b, lon_b) = path = [(39.74, -104.99), (41.88, -87.63)]
    grid = build_grid([path])

    for i in range(1001):
        t = i / 1000
        point = (lat_a + t * (lat_b - lat_a), lon_a + t * (lon_b - lon_a))
        assert grid.cell_at(*point) in grid.cells


def test_shared_road_is_counted_once():
    path = [(40.0, -100.0), (40.0, -99.0)]

    assert build_grid([path, path]).cells == build_grid([path]).cells


def test_checkpoints_are_always_in_the_grid():
    grid = build_grid([[(40.0, -100.0), (40.0, -99.0)]], points=[(45.0, -90.0)])

    assert grid.cell_at(45.0, -90.0) in grid.cells


@pytest.mark.parametrize(
    ("limit", "expected_size"),
    [(41, 0.1), (40, 0.15), (27, 0.25), (15, 0.35), (10, 0.525)],
)
def test_cells_grow_until_the_limit_is_met(limit, expected_size):
    grid = build_grid([[(40.0, -100.0), (40.0, -96.0)]], limit=limit)

    assert grid.cell_size_deg == expected_size
    assert len(grid.cells) <= limit


def constant_forecast(hours: int, wind: float | None) -> HourlyForecast:
    calm = (0.0,) * hours
    start = datetime(2026, 12, 30, 15, tzinfo=UTC)
    return HourlyForecast(start, (wind,) * hours, calm, calm, calm, calm)


def test_heatmap_has_49_levels_starting_at_departure():
    levels = hourly_levels(constant_forecast(50, wind=30), DEPARTURE, load_lb=0)

    assert levels == [RiskLevel.MODERATE] * 49


def test_heatmap_applies_the_load_rules():
    levels = hourly_levels(constant_forecast(50, wind=46), DEPARTURE, load_lb=42_000)

    assert set(levels) == {RiskLevel.NO_TRAVEL}


def test_heatmap_hours_without_a_forecast_are_unknown():
    levels = hourly_levels(constant_forecast(10, wind=30), DEPARTURE, load_lb=0)

    assert levels[:9] == [RiskLevel.MODERATE] * 9
    assert levels[9:] == [None] * 40


@pytest.mark.parametrize(
    ("levels", "expected"),
    [
        ([RiskLevel.LOW, RiskLevel.HIGH, RiskLevel.MODERATE], RiskLevel.HIGH),
        ([RiskLevel.SEVERE, None], None),  # the missing cell could be worse
        ([RiskLevel.NO_TRAVEL, None], RiskLevel.NO_TRAVEL),  # nothing is worse
        ([None, None], None),
    ],
)
def test_worst_level_never_hides_missing_weather(levels, expected):
    assert worst_level(levels) == expected
