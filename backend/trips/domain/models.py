"""Plain data types shared by the domain modules."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import IntEnum

HOUR = timedelta(hours=1)


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4


@dataclass(frozen=True)
class Weather:
    """Conditions at one place and time. None means the value is missing."""

    wind_mph: float | None
    gust_mph: float | None
    rain_in_hr: float | None
    snow_in_hr: float | None


@dataclass(frozen=True)
class Risk:
    """A level of None means unknown. It is not a RiskLevel, so it can never pass for Low."""

    level: RiskLevel | None
    cause: str | None


@dataclass(frozen=True)
class HourlyForecast:
    """Hourly values for one grid cell. Index 0 is `start`, a whole hour in UTC."""

    start: datetime
    wind_mph: tuple[float | None, ...]
    gust_mph: tuple[float | None, ...]
    rain_in: tuple[float | None, ...]
    showers_in: tuple[float | None, ...]
    snow_in: tuple[float | None, ...]

    def weather_at(self, time: datetime) -> Weather:
        """Match hourly values to a moment.

        Wind is instantaneous, so use the higher of the hours on either side. Rain and snow are
        totals for the preceding hour, so the next hour's value covers the moment.
        """
        hour, remainder = divmod(time - self.start, HOUR)
        following = hour + 1
        wind_hours = (hour, following) if remainder else (hour,)

        rain = _value(self.rain_in, following)
        showers = _value(self.showers_in, following)
        return Weather(
            wind_mph=_highest(self.wind_mph, wind_hours),
            gust_mph=_highest(self.gust_mph, wind_hours),
            # Rounding stops floating-point error from moving a sum across a risk boundary.
            rain_in_hr=None if rain is None or showers is None else round(rain + showers, 3),
            snow_in_hr=_value(self.snow_in, following),
        )


def _value(values: tuple[float | None, ...], index: int) -> float | None:
    return values[index] if 0 <= index < len(values) else None


def _highest(values: tuple[float | None, ...], indexes: tuple[int, ...]) -> float | None:
    found = [_value(values, index) for index in indexes]
    return None if None in found else max(found)


@dataclass(frozen=True)
class Step:
    """One routing instruction, covering the points from `first` to `last`."""

    first: int
    last: int
    miles: float
    duration_s: float
    road: str = ""


@dataclass(frozen=True)
class RoutePoint:
    lat: float
    lon: float
    mile: float
    """Distance from the origin."""
    seconds: float
    """Driving time from the origin."""


@dataclass(frozen=True)
class Route:
    points: tuple[RoutePoint, ...]
    main_road: str = ""
    """The road used for most of the distance, or empty if none stands out."""

    @property
    def distance_miles(self) -> float:
        return self.points[-1].mile

    @property
    def duration_s(self) -> float:
        return self.points[-1].seconds


@dataclass(frozen=True)
class Checkpoint:
    mile: float
    lat: float
    lon: float
    eta_utc: datetime
    represented_miles: float
