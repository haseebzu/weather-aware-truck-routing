"""Hourly forecasts from Open-Meteo."""

import logging
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from itertools import batched

from django.conf import settings
from django.core.cache import cache

from trips.domain.models import HOUR, HourlyForecast
from trips.providers.http import MALFORMED_RESPONSE, ProviderError, describe_failure, request

logger = logging.getLogger(__name__)

FREE_URL = "https://api.open-meteo.com/v1/forecast"
CUSTOMER_URL = "https://customer-api.open-meteo.com/v1/forecast"  # needs a key
CACHE_S = 30 * 60
FORECAST_DAYS = 16  # including today, in UTC
BATCH_SIZE = 100
PARALLEL_REQUESTS = 5

EXPECTED_UNITS = {
    "time": "iso8601",
    "wind_speed_10m": "mp/h",
    "wind_gusts_10m": "mp/h",
    "rain": "inch",
    "showers": "inch",
    "snowfall": "inch",
}
VARIABLES = [name for name in EXPECTED_UNITS if name != "time"]
TIME_FORMAT = "%Y-%m-%dT%H:%M"

Position = tuple[float, float]  # lat, lon


def fetch_forecasts(
    positions: Iterable[Position], start: datetime, end: datetime
) -> dict[Position, HourlyForecast]:
    """Return forecasts for whole UTC hours from start to end, inclusive.

    Positions that could not be fetched are left out, so the caller treats them as unknown.
    """
    keys = {_cache_key(position, start, end): position for position in positions}
    cached = cache.get_many(keys)
    forecasts = {keys[key]: forecast for key, forecast in cached.items()}

    missing = [position for key, position in keys.items() if key not in cached]
    if missing:
        fetched: dict[Position, HourlyForecast] = {}
        with ThreadPoolExecutor(PARALLEL_REQUESTS) as pool:
            batches = batched(missing, BATCH_SIZE, strict=False)
            for result in pool.map(lambda batch: _fetch_batch(batch, start, end), batches):
                fetched |= result
        cache.set_many(
            {_cache_key(position, start, end): f for position, f in fetched.items()}, CACHE_S
        )
        forecasts |= fetched
    return forecasts


def _cache_key(position: Position, start: datetime, end: datetime) -> str:
    return f"weather:{position[0]}:{position[1]}:{start:%Y%m%d%H}:{end:%Y%m%d%H}"


def _fetch_batch(
    positions: Sequence[Position], start: datetime, end: datetime
) -> dict[Position, HourlyForecast]:
    key = settings.OPEN_METEO_API_KEY
    try:
        response = request(
            "Open-Meteo",
            "GET",
            CUSTOMER_URL if key else FREE_URL,
            params={
                "latitude": ",".join(str(lat) for lat, _ in positions),
                "longitude": ",".join(str(lon) for _, lon in positions),
                "hourly": ",".join(VARIABLES),
                "wind_speed_unit": "mph",
                "precipitation_unit": "inch",
                "timezone": "UTC",
                "start_hour": start.strftime(TIME_FORMAT),
                "end_hour": end.strftime(TIME_FORMAT),
                **({"apikey": key} if key else {}),
            },
        )
        return _parse_batch(response, positions, start, end)
    except ProviderError as error:
        logger.error("No weather for %d cells: %s", len(positions), error)
        return {}


def _parse_batch(
    response, positions: Sequence[Position], start: datetime, end: datetime
) -> dict[Position, HourlyForecast]:
    if response.status_code != 200:
        raise ProviderError(describe_failure("Open-Meteo", response))
    try:
        data = response.json()
        locations = data if isinstance(data, list) else [data]  # one location is not a list
        # Locations come back in request order, but with slightly different coordinates.
        return {
            position: _parse_location(location, start, end)
            for position, location in zip(positions, locations, strict=True)
        }
    except MALFORMED_RESPONSE as error:
        raise ProviderError("Open-Meteo returned an unexpected response") from error


def _parse_location(location: dict, start: datetime, end: datetime) -> HourlyForecast:
    if location["hourly_units"] != EXPECTED_UNITS:
        raise ProviderError(f"Open-Meteo returned unexpected units: {location['hourly_units']}")

    hourly = location["hourly"]
    hours = (end - start) // HOUR + 1
    lengths = {len(values) for values in hourly.values()}
    if hourly["time"][0] != start.strftime(TIME_FORMAT) or lengths != {hours}:
        raise ProviderError("Open-Meteo returned different hours from those requested")

    return HourlyForecast(
        start=start,
        wind_mph=tuple(hourly["wind_speed_10m"]),
        gust_mph=tuple(hourly["wind_gusts_10m"]),
        rain_in=tuple(hourly["rain"]),
        showers_in=tuple(hourly["showers"]),
        snow_in=tuple(hourly["snowfall"]),
    )
