"""The weather grid shared by checkpoints and the heatmap."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise
from math import floor

from trips.domain.models import HOUR, HourlyForecast, RiskLevel
from trips.domain.risk import classify

CELL_SIZES_DEG = (0.1, 0.15, 0.25, 0.35)
GROWTH_AFTER_LARGEST = 1.5
MAX_CELLS = 500
HEATMAP_HOURS = 48

Cell = tuple[int, int]
Position = tuple[float, float]  # lat, lon


@dataclass(frozen=True)
class Grid:
    cell_size_deg: float
    cells: frozenset[Cell]

    def cell_at(self, lat: float, lon: float) -> Cell:
        return _cell_at(lat, lon, self.cell_size_deg)

    def center(self, cell: Cell) -> Position:
        row, column = cell
        return round(row * self.cell_size_deg, 6), round(column * self.cell_size_deg, 6)


def build_grid(
    paths: Sequence[Sequence[Position]],
    points: Iterable[Position] = (),
    limit: int = MAX_CELLS,
) -> Grid:
    """Return the smallest cells that cover every path and point within the limit."""
    points = list(points)
    sizes = list(CELL_SIZES_DEG)
    while True:
        size = sizes.pop(0)
        cells = {_cell_at(lat, lon, size) for lat, lon in points}
        for path in paths:
            cells |= cells_crossed(path, size)
        if len(cells) <= limit:
            return Grid(size, frozenset(cells))
        if not sizes:
            sizes.append(round(size * GROWTH_AFTER_LARGEST, 6))


def _cell_at(lat: float, lon: float, size: float) -> Cell:
    """Snap to the nearest multiple of the cell size, which is the cell's centre."""
    return floor(lat / size + 0.5), floor(lon / size + 0.5)


def cells_crossed(path: Sequence[Position], size: float) -> set[Cell]:
    # Work in grid units, where cell edges are whole numbers and floor() gives the cell.
    scaled = [(lat / size + 0.5, lon / size + 0.5) for lat, lon in path]
    cells = {(floor(y), floor(x)) for y, x in scaled}
    for (y0, x0), (y1, x1) in pairwise(scaled):
        if floor(y0) == floor(y1) and floor(x0) == floor(x1):
            continue
        # Cut the segment at each cell edge. The middle of each piece is inside one cell.
        cuts = sorted([0.0, *_edge_crossings(y0, y1), *_edge_crossings(x0, x1), 1.0])
        for start, end in pairwise(cuts):
            middle = (start + end) / 2
            cells.add((floor(y0 + middle * (y1 - y0)), floor(x0 + middle * (x1 - x0))))
    return cells


def _edge_crossings(start: float, end: float) -> list[float]:
    """Return how far along the segment (0 to 1) it crosses each whole number."""
    first, last = sorted((floor(start), floor(end)))
    return [(edge - start) / (end - start) for edge in range(first + 1, last + 1)]


def worst_level(levels: Sequence[RiskLevel | None]) -> RiskLevel | None:
    """Return the highest level, or None (unknown) if a missing one could be higher."""
    worst = max((level for level in levels if level is not None), default=None)
    return worst if None not in levels or worst == RiskLevel.NO_TRAVEL else None


def hourly_levels(
    forecast: HourlyForecast, departure_utc: datetime, load_lb: float
) -> list[RiskLevel | None]:
    """Return a cell's risk at departure and each of the next 48 hours."""
    return [
        classify(forecast.weather_at(departure_utc + hour * HOUR), load_lb).level
        for hour in range(HEATMAP_HOURS + 1)
    ]
