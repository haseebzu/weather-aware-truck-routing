import pytest

from trips.domain.models import RiskLevel, Weather
from trips.domain.risk import cause_text, classify

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = RiskLevel
LIGHT_LOAD = 10_000


def weather(wind=0.0, rain=0.0, snow=0.0) -> Weather:
    return Weather(wind_mph=wind, gust_mph=None, rain_in_hr=rain, snow_in_hr=snow)


@pytest.mark.parametrize(
    ("wind", "expected"),
    [
        (0, LOW),
        (24.9, LOW),
        (25, MODERATE),
        (34.5, MODERATE),
        (35, HIGH),
        (44.9, HIGH),
        (45, SEVERE),
        (54.9, SEVERE),
        (55, NO_TRAVEL),
        (80, NO_TRAVEL),
    ],
)
def test_wind_boundaries(wind, expected):
    assert classify(weather(wind=wind), LIGHT_LOAD).level == expected


@pytest.mark.parametrize(
    ("rain", "expected"),
    [
        (0, LOW),
        (0.099, LOW),
        (0.10, MODERATE),
        (0.249, MODERATE),
        (0.25, HIGH),
        (0.499, HIGH),
        (0.50, SEVERE),
        (1.00, SEVERE),
        (1.001, NO_TRAVEL),
    ],
)
def test_rain_boundaries(rain, expected):
    assert classify(weather(rain=rain), LIGHT_LOAD).level == expected


@pytest.mark.parametrize(
    ("snow", "expected"),
    [
        (0, LOW),
        (0.499, LOW),
        (0.5, MODERATE),
        (0.999, MODERATE),
        (1.0, HIGH),
        (1.999, HIGH),
        (2.0, SEVERE),
        (3.0, SEVERE),
        (3.001, NO_TRAVEL),
    ],
)
def test_snow_boundaries(snow, expected):
    assert classify(weather(snow=snow), LIGHT_LOAD).level == expected


@pytest.mark.parametrize(
    ("wind", "load", "expected"),
    [
        # 35 to < 45 mph: Severe above 40,000 lb
        (34.9, 40_001, MODERATE),
        (35, 40_000, HIGH),
        (35, 40_001, SEVERE),
        (44.9, 40_000, HIGH),
        (44.9, 40_001, SEVERE),
        # 45 to < 55 mph: No Travel above 30,000 lb
        (44.9, 30_001, HIGH),
        (45, 30_000, SEVERE),
        (45, 30_001, NO_TRAVEL),
        (54.9, 30_000, SEVERE),
        (54.9, 30_001, NO_TRAVEL),
        # 55 mph and above: No Travel for any load
        (55, 0, NO_TRAVEL),
    ],
)
def test_load_rules(wind, load, expected):
    assert classify(weather(wind=wind), load).level == expected


def test_load_does_not_change_rain_or_snow_risk():
    assert classify(weather(rain=0.3), 80_000).level == HIGH
    assert classify(weather(snow=1.5), 80_000).level == HIGH


def test_risk_is_the_highest_of_the_three_and_names_its_cause():
    risk = classify(weather(wind=30, rain=0.3, snow=2.5), LIGHT_LOAD)

    assert (risk.level, risk.cause) == (SEVERE, "snow")


def test_load_adjusted_wind_can_outrank_snow():
    risk = classify(weather(wind=46, snow=2.5), 42_000)

    assert (risk.level, risk.cause) == (NO_TRAVEL, "wind")


@pytest.mark.parametrize("missing", ["wind", "rain", "snow"])
def test_any_missing_value_makes_the_risk_unknown(missing):
    risk = classify(weather(**{missing: None}), LIGHT_LOAD)

    assert (risk.level, risk.cause) == (None, None)


def test_all_values_missing_is_unknown():
    assert classify(weather(wind=None, rain=None, snow=None), LIGHT_LOAD).level is None


def test_known_no_travel_counts_even_when_another_value_is_missing():
    risk = classify(weather(wind=60, snow=None), LIGHT_LOAD)

    assert (risk.level, risk.cause) == (NO_TRAVEL, "wind")


@pytest.mark.parametrize(
    ("conditions", "load", "expected"),
    [
        (weather(wind=38), 42_000, "Wind 38 mph with 42,000 lb load"),
        (weather(wind=38), 20_000, "Wind 38 mph"),
        (weather(wind=54.7), 20_000, "Wind 54.7 mph"),  # not "55 mph", which is No Travel
        (weather(rain=0.249), 42_000, "Rain 0.249 in/hr"),
        (weather(rain=0.3), 42_000, "Rain 0.3 in/hr"),
        (weather(snow=2), 42_000, "Snow 2 in/hr"),
        (weather(wind=None), 42_000, "Weather data missing"),
    ],
)
def test_cause_text_mentions_load_only_when_it_raised_the_risk(conditions, load, expected):
    assert cause_text(classify(conditions, load), conditions, load) == expected
