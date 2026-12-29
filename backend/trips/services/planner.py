"""Plan a trip, then analyse it with the forecasts the browser downloaded for that plan."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from tzfpy import get_tz

from trips.domain.checkpoints import build_checkpoints, departure_to_utc, positions_every_hour
from trips.domain.corridor import HEATMAP_HOURS, Cell, Grid, build_grid, hourly_levels, worst_level
from trips.domain.models import HOUR, Checkpoint, HourlyForecast, Risk, RiskLevel, Weather
from trips.domain.recommend import Recommendation, RouteSummary, recommend, summarise
from trips.domain.risk import cause_text, classify
from trips.providers.open_meteo import FORECAST_DAYS, parse_forecasts
from trips.services.routing import Position, RouteOption, find_routes

# Allows for the time taken to fill in the form.
DEPARTURE_GRACE = timedelta(minutes=5)
NO_WEATHER = Weather(wind_mph=None, gust_mph=None, rain_in_hr=None, snow_in_hr=None)


class InvalidDepartureError(Exception):
    """The departure is in the past or does not exist in the origin's time zone."""


class OutsideForecastError(Exception):
    """The trip needs weather from beyond the end of the forecast."""


@dataclass(frozen=True)
class TripPlan:
    """Everything known about a trip before its weather."""

    departure_utc: datetime
    options: list[RouteOption]
    checkpoints: list[list[Checkpoint]]
    """One list for each route, in the same order as `options`."""
    grid: Grid
    centers: dict[Cell, Position]
    """Where weather is needed."""
    first_hour: datetime
    last_hour: datetime
    warnings: list[str]


@dataclass(frozen=True)
class AssessedCheckpoint:
    checkpoint: Checkpoint
    timezone: str
    weather: Weather
    risk: Risk
    cause_text: str


@dataclass(frozen=True)
class AssessedRoute:
    option: RouteOption
    checkpoints: list[AssessedCheckpoint]
    summary: RouteSummary
    hourly_positions: list[Position]


@dataclass(frozen=True)
class HeatmapCell:
    center: Position
    levels: list[RiskLevel | None]


@dataclass(frozen=True)
class TripAnalysis:
    departure_utc: datetime
    routes: list[AssessedRoute]
    recommendation: Recommendation
    """Refers to routes by their index in `routes`."""
    cell_size_deg: float
    cells: list[HeatmapCell]
    worst_levels: list[RiskLevel | None]
    """The highest level among all cells at each heatmap hour."""
    warnings: list[str]


def plan_trip(
    origin: Position,
    destination: Position,
    departure_local: datetime,
    load_lb: float,
    interval_miles: int,
) -> TripPlan:
    """Find the routes and work out which forecasts they need.

    Planning the same trip again gives the same result, because the routes are cached.
    """
    now = _now()
    departure = _departure_utc(departure_local, _timezone_at(origin), now)
    # Checked before routing, so an impossible date does not use up API quota.
    _check_forecast_covers(_last_hour_needed(departure, []), now)

    found = find_routes(origin, destination, load_lb)
    checkpoints = [
        build_checkpoints(option.route, interval_miles, departure) for option in found.options
    ]
    last_hour = _last_hour_needed(departure, checkpoints)
    _check_forecast_covers(last_hour, now)

    grid = build_grid(
        paths=[[(p.lat, p.lon) for p in option.route.points] for option in found.options],
        points=[(c.lat, c.lon) for route in checkpoints for c in route],
    )
    return TripPlan(
        departure_utc=departure,
        options=found.options,
        checkpoints=checkpoints,
        grid=grid,
        centers={cell: grid.center(cell) for cell in sorted(grid.cells)},
        first_hour=_floor_hour(departure),
        last_hour=last_hour,
        warnings=found.warnings,
    )


def analyze_trip(plan: TripPlan, load_lb: float, raw_forecasts: object) -> TripAnalysis:
    """Score and rank the planned routes. Raises InvalidForecastError for unusable forecasts."""
    centers, departure = plan.centers, plan.departure_utc
    forecasts = parse_forecasts(raw_forecasts, centers.values(), plan.first_hour, plan.last_hour)

    def assess(checkpoint: Checkpoint) -> AssessedCheckpoint:
        cell = plan.grid.cell_at(checkpoint.lat, checkpoint.lon)
        weather = _weather_at(forecasts.get(centers[cell]), checkpoint.eta_utc)
        risk = classify(weather, load_lb)
        return AssessedCheckpoint(
            checkpoint=checkpoint,
            timezone=_timezone_at((checkpoint.lat, checkpoint.lon)),
            weather=weather,
            risk=risk,
            cause_text=cause_text(risk, weather, load_lb),
        )

    routes = []
    for option, route_checkpoints in zip(plan.options, plan.checkpoints, strict=True):
        assessed = [assess(checkpoint) for checkpoint in route_checkpoints]
        summary = summarise(
            ((a.checkpoint.represented_miles, a.risk.level) for a in assessed),
            option.route.duration_s,
        )
        positions = positions_every_hour(option.route, HEATMAP_HOURS)
        routes.append(AssessedRoute(option, assessed, summary, positions))

    cells = [
        HeatmapCell(center, _levels(forecasts.get(center), departure, load_lb))
        for center in centers.values()
    ]
    return TripAnalysis(
        departure_utc=departure,
        routes=routes,
        recommendation=recommend([route.summary for route in routes]),
        cell_size_deg=plan.grid.cell_size_deg,
        cells=cells,
        worst_levels=[worst_level(hour) for hour in zip(*(c.levels for c in cells), strict=True)],
        warnings=plan.warnings,
    )


def _now() -> datetime:
    return datetime.now(UTC)


def _timezone_at(position: Position) -> str:
    lat, lon = position
    return get_tz(lon, lat)


def _departure_utc(local: datetime, timezone: str, now: datetime) -> datetime:
    try:
        departure = departure_to_utc(local, timezone)
    except ValueError as error:
        raise InvalidDepartureError(str(error)) from error
    if departure < now - DEPARTURE_GRACE:
        raise InvalidDepartureError(f"Departure is in the past in the origin's time ({timezone}).")
    return departure


def _last_hour_needed(departure: datetime, routes: Sequence[Sequence[Checkpoint]]) -> datetime:
    """Return the hour after the later of the final ETA and the end of the slider."""
    ends = [departure + timedelta(hours=HEATMAP_HOURS), *(route[-1].eta_utc for route in routes)]
    return _floor_hour(max(ends)) + HOUR


def _check_forecast_covers(last_hour: datetime, now: datetime) -> None:
    forecast_end = _floor_hour(now).replace(hour=23) + timedelta(days=FORECAST_DAYS - 1)
    if last_hour > forecast_end:
        raise OutsideForecastError(
            f"Weather is only forecast until {forecast_end:%d %B %Y}, and this trip needs it for "
            "48 hours after departure or until arrival. Choose an earlier departure."
        )


def _floor_hour(time: datetime) -> datetime:
    return time.replace(minute=0, second=0, microsecond=0)


def _weather_at(forecast: HourlyForecast | None, time: datetime) -> Weather:
    return forecast.weather_at(time) if forecast else NO_WEATHER


def _levels(
    forecast: HourlyForecast | None, departure: datetime, load_lb: float
) -> list[RiskLevel | None]:
    if forecast is None:
        return [None] * (HEATMAP_HOURS + 1)
    return hourly_levels(forecast, departure, load_lb)
