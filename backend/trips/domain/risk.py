"""Weather thresholds and load rules."""

from trips.domain.models import Risk, RiskLevel, Weather


def wind_level(mph: float, load_lb: float) -> RiskLevel:
    if mph >= 55:
        return RiskLevel.NO_TRAVEL
    if mph >= 45:
        return RiskLevel.NO_TRAVEL if load_lb > 30_000 else RiskLevel.SEVERE
    if mph >= 35:
        return RiskLevel.SEVERE if load_lb > 40_000 else RiskLevel.HIGH
    if mph >= 25:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def rain_level(inches_per_hour: float) -> RiskLevel:
    if inches_per_hour > 1.00:  # exactly 1.00 is still Severe
        return RiskLevel.NO_TRAVEL
    if inches_per_hour >= 0.50:
        return RiskLevel.SEVERE
    if inches_per_hour >= 0.25:
        return RiskLevel.HIGH
    if inches_per_hour >= 0.10:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def snow_level(inches_per_hour: float) -> RiskLevel:
    if inches_per_hour > 3.0:  # exactly 3.0 is still Severe
        return RiskLevel.NO_TRAVEL
    if inches_per_hour >= 2.0:
        return RiskLevel.SEVERE
    if inches_per_hour >= 1.0:
        return RiskLevel.HIGH
    if inches_per_hour >= 0.5:
        return RiskLevel.MODERATE
    return RiskLevel.LOW


def classify(weather: Weather, load_lb: float) -> Risk:
    """Return the highest of load-adjusted wind, rain and snow risk."""
    levels: dict[str, RiskLevel] = {}
    if weather.wind_mph is not None:
        levels["wind"] = wind_level(weather.wind_mph, load_lb)
    if weather.rain_in_hr is not None:
        levels["rain"] = rain_level(weather.rain_in_hr)
    if weather.snow_in_hr is not None:
        levels["snow"] = snow_level(weather.snow_in_hr)

    # A missing value could hide a higher risk, unless the highest level is already reached.
    has_missing = len(levels) < 3
    if has_missing and RiskLevel.NO_TRAVEL not in levels.values():
        return Risk(level=None, cause=None)

    cause = max(levels, key=levels.get)
    return Risk(level=levels[cause], cause=cause)


def cause_text(risk: Risk, weather: Weather, load_lb: float) -> str:
    """Describe the cause for the driver, such as "Wind 38.4 mph with 42,000 lb load".

    Values are not rounded: "Wind 55 mph" for 54.7 mph would seem to contradict its level.
    """
    if risk.cause == "rain":
        return f"Rain {weather.rain_in_hr:g} in/hr"
    if risk.cause == "snow":
        return f"Snow {weather.snow_in_hr:g} in/hr"
    if risk.cause == "wind":
        text = f"Wind {weather.wind_mph:g} mph"
        load_raised_risk = risk.level > wind_level(weather.wind_mph, load_lb=0)
        return f"{text} with {load_lb:,.0f} lb load" if load_raised_risk else text
    return "Weather data missing"
