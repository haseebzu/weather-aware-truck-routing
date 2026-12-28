"""Route summaries, ranking and the final recommendation."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from trips.domain.models import RiskLevel


class Status(StrEnum):
    RECOMMENDED = "RECOMMENDED"
    NO_SAFE_ROUTE = "NO_SAFE_ROUTE"
    INCOMPLETE = "INCOMPLETE"


@dataclass(frozen=True)
class RouteSummary:
    miles_by_level: dict[RiskLevel | None, float]
    """Miles at each level. The key None holds miles with unknown weather."""
    average_risk: float | None
    """Average over known miles, or None if no weather is known."""
    duration_s: float

    @property
    def no_travel_miles(self) -> float:
        return self.miles_by_level[RiskLevel.NO_TRAVEL]

    @property
    def severe_miles(self) -> float:
        return self.miles_by_level[RiskLevel.SEVERE]

    @property
    def high_miles(self) -> float:
        return self.miles_by_level[RiskLevel.HIGH]

    @property
    def unknown_miles(self) -> float:
        return self.miles_by_level[None]


@dataclass(frozen=True)
class Recommendation:
    """Routes are referred to by their index in the list that was compared."""

    status: Status
    reason: str
    recommended: int | None = None
    least_risky: int | None = None
    ranking: tuple[int, ...] = ()
    """Route indexes, best first. Empty when weather is incomplete."""


def summarise(
    miles_and_levels: Iterable[tuple[float, RiskLevel | None]], duration_s: float
) -> RouteSummary:
    miles_by_level: dict[RiskLevel | None, float] = dict.fromkeys([*RiskLevel, None], 0.0)
    for miles, level in miles_and_levels:
        miles_by_level[level] += miles

    known_miles = sum(miles_by_level[level] for level in RiskLevel)
    weighted = sum(level * miles_by_level[level] for level in RiskLevel)
    average = weighted / known_miles if known_miles else None
    return RouteSummary(miles_by_level, average, duration_s)


def rank_key(s: RouteSummary) -> tuple:
    """Lower is better. Rounding stops trivial differences from outweighing hours of driving."""
    return (
        s.no_travel_miles > 0,  # unrounded: any No Travel ranks below none
        round(s.no_travel_miles),
        round(s.severe_miles),
        round(s.high_miles),
        round(s.average_risk, 1),
        s.duration_s,
    )


def recommend(summaries: Sequence[RouteSummary]) -> Recommendation:
    # Checked first: missing weather cannot make a No Travel route safe.
    if all(s.no_travel_miles > 0 for s in summaries):
        ranking = _rank(summaries)
        least_risky = summaries[ranking[0]]
        return Recommendation(
            status=Status.NO_SAFE_ROUTE,
            reason=(
                "Every route has No Travel conditions, so delay departure. The least risky route "
                f"still has {_describe_miles(least_risky.no_travel_miles, 'No Travel')}."
            ),
            least_risky=ranking[0],
            ranking=ranking,
        )

    if any(s.unknown_miles > 0 for s in summaries):
        return Recommendation(
            status=Status.INCOMPLETE,
            reason="Some weather data is missing, so the routes cannot be compared safely.",
        )

    ranking = _rank(summaries)
    best = summaries[ranking[0]]
    fastest = min(summaries, key=lambda s: s.duration_s)
    return Recommendation(
        status=Status.RECOMMENDED,
        reason=f"{_describe_weather(best)}; {_describe_time(best, fastest)}.",
        recommended=ranking[0],
        ranking=ranking,
    )


def _rank(summaries: Sequence[RouteSummary]) -> tuple[int, ...]:
    return tuple(sorted(range(len(summaries)), key=lambda index: rank_key(summaries[index])))


def _describe_weather(s: RouteSummary) -> str:
    parts = [
        _describe_miles(miles, name)
        for miles, name in ((s.severe_miles, "Severe"), (s.high_miles, "High"))
        if miles > 0
    ]
    return " and ".join(parts) if parts else "No Severe or High miles"


def _describe_miles(miles: float, name: str) -> str:
    if miles < 1:
        return f"under 1 {name} mile"
    count = round(miles)
    return f"{count} {name} mile{'' if count == 1 else 's'}"


def _describe_time(best: RouteSummary, fastest: RouteSummary) -> str:
    extra_s = best.duration_s - fastest.duration_s
    if extra_s == 0:
        return "the fastest route"
    drawback = _describe_drawback(best, fastest)
    minutes = round(extra_s / 60)
    if minutes == 0:
        return f"about as fast as the fastest route, which has {drawback}"
    hours, minutes = divmod(minutes, 60)
    parts = [f"{hours} h" if hours else "", f"{minutes} min" if minutes else ""]
    return f"{' '.join(filter(None, parts))} longer than the fastest route, which has {drawback}"


def _describe_drawback(best: RouteSummary, fastest: RouteSummary) -> str:
    """Name the first ranking rule that the fastest route loses on."""
    if fastest.no_travel_miles > 0:
        return _describe_miles(fastest.no_travel_miles, "No Travel")
    if round(fastest.severe_miles) > round(best.severe_miles):
        return _describe_miles(fastest.severe_miles, "Severe")
    if round(fastest.high_miles) > round(best.high_miles):
        return _describe_miles(fastest.high_miles, "High")
    return f"a higher average risk ({fastest.average_risk:.1f}, not {best.average_risk:.1f})"
