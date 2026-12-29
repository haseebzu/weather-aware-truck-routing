"""Checking the forecasts that the browser downloads."""

import json
from datetime import UTC, datetime

import pytest

from trips.providers.open_meteo import InvalidForecastError, parse_forecasts, request_params
from trips.tests.conftest import recorded

START, END = datetime(2026, 12, 30, 15, tzinfo=UTC), datetime(2026, 12, 30, 20, tzinfo=UTC)
CELLS = [(39.7, -105.0), (41.9, -87.6)]


@pytest.fixture
def raw() -> list[dict]:
    """A real response, in the form the browser sends it."""
    locations = recorded("open_meteo_two_locations.json")
    return [
        {"lat": lat, "lon": lon, "hourly_units": data["hourly_units"], "hourly": data["hourly"]}
        for (lat, lon), data in zip(CELLS, locations, strict=True)
    ]


def parse(raw):
    return parse_forecasts(raw, CELLS, START, END)


def test_the_request_names_exact_hours_and_units():
    assert request_params(START, END) == {
        "hourly": ["wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall"],
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "UTC",
        "start_hour": "2026-12-30T15:00",
        "end_hour": "2026-12-30T20:00",
    }


def test_a_real_response_is_matched_to_its_cells_in_any_order(raw):
    forecasts = parse(raw[::-1])

    chicago = forecasts[CELLS[1]]
    assert set(forecasts) == set(CELLS)
    assert chicago.start == START
    assert chicago.wind_mph == tuple(raw[1]["hourly"]["wind_speed_10m"])
    assert chicago.snow_in == tuple(raw[1]["hourly"]["snowfall"])


def test_missing_cells_and_values_stay_missing(raw):
    raw[0]["hourly"]["rain"][2] = None

    forecasts = parse(raw[:1])

    assert list(forecasts) == CELLS[:1]
    assert forecasts[CELLS[0]].rain_in[2] is None
    assert parse([]) == {}


def replace(path: str, value):
    """Return a change that sets one item of the first forecast, such as "hourly.rain"."""

    def change(raw):
        *parents, last = path.split(".")
        target = raw[0]
        for name in parents:
            target = target[name]
        target[last] = value

    return change


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(replace("lat", 39.8), id="unknown cell"),
        pytest.param(replace("lat", [39.7]), id="cell is not a number"),
        pytest.param(lambda raw: raw.append(raw[0]), id="repeated cell"),
        pytest.param(lambda raw: raw[0].pop("lat"), id="no cell"),
        pytest.param(lambda raw: raw[0].pop("hourly"), id="no values"),
        pytest.param(lambda raw: raw.append("text"), id="not an object"),
        pytest.param(replace("hourly", None), id="values are not an object"),
        pytest.param(replace("hourly_units.wind_speed_10m", "km/h"), id="wrong unit"),
        pytest.param(replace("hourly_units", None), id="no units"),
        pytest.param(replace("hourly.time", ["2026-12-30T00:00"] * 6), id="wrong hours"),
        pytest.param(lambda raw: raw[0]["hourly"]["time"].pop(), id="too few hours"),
        pytest.param(lambda raw: raw[0]["hourly"]["rain"].pop(), id="too few values"),
        pytest.param(lambda raw: raw[0]["hourly"]["rain"].append(0), id="too many values"),
        pytest.param(lambda raw: raw[0]["hourly"].pop("snowfall"), id="missing variable"),
        pytest.param(replace("hourly.visibility", [0] * 6), id="extra variable"),
        pytest.param(replace("hourly.rain", "000000"), id="values are not a list"),
    ],
)
def test_unexpected_forecasts_are_rejected(raw, damage):
    damage(raw)

    with pytest.raises(InvalidForecastError):
        parse(raw)


@pytest.mark.parametrize("raw", [None, {}, "text", 5])
def test_forecasts_must_be_a_list(raw):
    with pytest.raises(InvalidForecastError):
        parse(raw)


@pytest.mark.parametrize("value", ["-0.1", "1e999", "NaN", "Infinity", "1001", '"5"', "true", "[]"])
def test_impossible_values_are_rejected(raw, value):
    raw[0]["hourly"]["wind_speed_10m"][3] = json.loads(value)

    with pytest.raises(InvalidForecastError, match="sensible number"):
        parse(raw)
