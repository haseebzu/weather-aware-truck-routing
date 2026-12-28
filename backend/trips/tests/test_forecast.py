from datetime import UTC, datetime

import pytest

from trips.domain.models import HourlyForecast

START = datetime(2026, 12, 30, 14, tzinfo=UTC)


def forecast(**overrides) -> HourlyForecast:
    """Three hours, 14:00 to 16:00, with a different value in every slot."""
    values = {
        "wind_mph": (20.0, 30.0, 10.0),
        "gust_mph": (25.0, 45.0, 15.0),
        "rain_in": (0.1, 0.2, 0.3),
        "showers_in": (0.0, 0.0, 0.0),
        "snow_in": (1.0, 2.0, 3.0),
    }
    return HourlyForecast(start=START, **(values | overrides))


def at(minute: int, hour: int = 14) -> datetime:
    return datetime(2026, 12, 30, hour, minute, tzinfo=UTC)


def test_between_hours_uses_higher_wind_and_the_next_hours_totals():
    weather = forecast().weather_at(at(20))

    assert weather.wind_mph == 30  # higher of 14:00 and 15:00
    assert weather.gust_mph == 45
    assert weather.rain_in_hr == 0.2  # 15:00 covers 14:00 to 15:00
    assert weather.snow_in_hr == 2


def test_exactly_on_the_hour_uses_that_hours_wind_and_the_next_hours_totals():
    weather = forecast().weather_at(at(0))

    assert weather.wind_mph == 20
    assert weather.rain_in_hr == 0.2
    assert weather.snow_in_hr == 2


def test_wind_uses_the_earlier_hour_when_it_is_higher():
    assert forecast().weather_at(at(59, hour=15)).wind_mph == 30


def test_rain_adds_showers_without_floating_point_drift():
    weather = forecast(rain_in=(0, 0.1, 0), showers_in=(0, 0.2, 0)).weather_at(at(20))

    assert weather.rain_in_hr == 0.3  # 0.1 + 0.2 is 0.30000000000000004


@pytest.mark.parametrize(
    ("field", "result"),
    [
        ("wind_mph", "wind_mph"),
        ("rain_in", "rain_in_hr"),
        ("showers_in", "rain_in_hr"),
        ("snow_in", "snow_in_hr"),
    ],
)
def test_missing_values_stay_missing(field, result):
    weather = forecast(**{field: (0.0, None, 0.0)}).weather_at(at(20))

    assert getattr(weather, result) is None


@pytest.mark.parametrize("time", [at(59, hour=12), at(0, hour=16), at(0, hour=20)])
def test_times_outside_the_forecast_are_missing_not_wrapped(time):
    weather = forecast().weather_at(time)

    assert weather.rain_in_hr is None
    assert weather.snow_in_hr is None


def test_just_before_the_forecast_has_rain_but_no_wind():
    # The 14:00 total covers 13:59, but there is no 13:00 wind to compare with.
    weather = forecast().weather_at(at(59, hour=13))

    assert weather.wind_mph is None
    assert weather.rain_in_hr == 0.1
