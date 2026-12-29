"""Open-Meteo's hourly forecast format: what to ask for, and strict checks on what comes back.

The browser makes the requests, because the free limit is per IP address and a host's address is
shared with other apps. Nothing here uses the network.
"""

from collections.abc import Collection
from datetime import datetime

from trips.domain.models import HOUR, HourlyForecast

FORECAST_DAYS = 16  # including today, in UTC
TIME_FORMAT = "%Y-%m-%dT%H:%M"

EXPECTED_UNITS = {
    "time": "iso8601",
    "wind_speed_10m": "mp/h",
    "wind_gusts_10m": "mp/h",
    "rain": "inch",
    "showers": "inch",
    "snowfall": "inch",
}
VARIABLES = [name for name in EXPECTED_UNITS if name != "time"]

MAX_VALUE = 1_000  # far above any real wind speed or hourly rainfall

Position = tuple[float, float]  # lat, lon


class InvalidForecastError(Exception):
    """The browser sent forecasts that do not fit the trip or the expected format."""


def request_params(start: datetime, end: datetime) -> dict:
    """Return the query for whole UTC hours from start to end, inclusive, without the places."""
    return {
        "hourly": VARIABLES,
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "UTC",
        "start_hour": start.strftime(TIME_FORMAT),
        "end_hour": end.strftime(TIME_FORMAT),
    }


def parse_forecasts(
    raw: object, positions: Collection[Position], start: datetime, end: datetime
) -> dict[Position, HourlyForecast]:
    """Check each forecast and return it by position.

    Positions without a forecast are left out, so the caller treats them as unknown.
    """
    if not isinstance(raw, list):
        raise InvalidForecastError("forecasts is not a list")
    known = set(positions)
    times = [(start + i * HOUR).strftime(TIME_FORMAT) for i in range((end - start) // HOUR + 1)]

    forecasts: dict[Position, HourlyForecast] = {}
    for number, item in enumerate(raw):
        try:
            position = (item["lat"], item["lon"])
            if position not in known or position in forecasts:
                raise InvalidForecastError(f"forecast {number}: unknown or repeated cell")
            forecasts[position] = _parse_forecast(item, start, times)
        except (KeyError, TypeError) as error:
            raise InvalidForecastError(f"forecast {number}: unexpected structure") from error
        except ValueError as error:
            raise InvalidForecastError(f"forecast {number}: {error}") from error
    return forecasts


def _parse_forecast(item: dict, start: datetime, times: list[str]) -> HourlyForecast:
    hourly = item["hourly"]
    if item["hourly_units"] != EXPECTED_UNITS:
        raise ValueError("unexpected units")
    if not isinstance(hourly, dict) or hourly.keys() != EXPECTED_UNITS.keys():
        raise ValueError("unexpected variables")
    if hourly["time"] != times:
        raise ValueError("different hours from those requested")
    wind, gust, rain, showers, snow = (
        _checked_values(hourly[name], len(times)) for name in VARIABLES
    )
    return HourlyForecast(start, wind, gust, rain, showers, snow)


def _checked_values(values: object, length: int) -> tuple[float | None, ...]:
    """Accept only numbers from 0 to MAX_VALUE, or None. NaN and infinity fail the comparison."""
    if not isinstance(values, list) or len(values) != length:
        raise ValueError("wrong number of values")
    for value in values:
        if value is None:
            continue
        # type() rather than isinstance(), because True counts as an int.
        if type(value) not in (int, float) or not 0 <= value <= MAX_VALUE:
            raise ValueError("a value is not a sensible number")
    return tuple(values)
