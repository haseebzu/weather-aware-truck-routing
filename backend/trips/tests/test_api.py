"""The API from request to response. Routes are recorded; weather uses the recorded format.

The tests play the browser's part: plan a trip, make forecasts for it, then analyse it.
"""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from django.conf import settings
from django.core.cache import caches

from trips.api import serializers
from trips.domain.corridor import MAX_CELLS
from trips.providers import polyline
from trips.services import planner, routing
from trips.tests.conftest import recorded

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
TRIP = {
    "origin": {"label": "Dallas, Texas", "lat": 32.7767, "lon": -96.797},
    "destination": {"label": "Fort Worth, Texas", "lat": 32.7555, "lon": -97.3308},
    "departure_local": "2026-12-30T08:20",  # 14:20 UTC
    "load_lb": 42_000,
    "interval_miles": 10,
}


class Providers:
    """Fake external services. Change an attribute to cause a failure."""

    def __init__(self):
        self.routing_status = 200
        self.route = recorded("ors_dallas_fort_worth.json")

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if "directions" in request.url.path:
            return httpx.Response(self.routing_status, json=self.route)
        if "photon" in request.url.path:
            return httpx.Response(self.routing_status, json=recorded("photon_denver.json"))
        return httpx.Response(503)  # OSRM is down too


def forecasts_for(weather: dict, wind=0.0, rain=0.0, snow=0.0) -> list[dict]:
    """Answer a plan with the same weather at every cell and hour."""
    params = weather["params"]
    start, end = (datetime.fromisoformat(params[key]) for key in ("start_hour", "end_hour"))
    hours = (end - start) // timedelta(hours=1) + 1
    hourly = {
        "time": [f"{start + timedelta(hours=h):%Y-%m-%dT%H:%M}" for h in range(hours)],
        "wind_speed_10m": [wind] * hours,
        "wind_gusts_10m": [wind] * hours,
        "rain": [rain] * hours,
        "showers": [0.0] * hours,
        "snowfall": [snow] * hours,
    }
    units = recorded("open_meteo_two_locations.json")[0]["hourly_units"]
    return [{**cell, "hourly_units": units, "hourly": hourly} for cell in weather["cells"]]


@pytest.fixture(autouse=True)
def providers(api, monkeypatch) -> Providers:
    monkeypatch.setattr(planner, "_now", lambda: NOW)
    monkeypatch.setattr(routing, "HUBS", [])
    api.respond = Providers()
    return api.respond


@pytest.fixture
def post(client):
    def send(step, **changes):
        body = json.dumps(TRIP | changes)
        return client.post(f"/api/trips/{step}", body, content_type="application/json")

    return send


@pytest.fixture
def analyze(post):
    """Run both steps. The plan's own error is returned if it fails."""

    def run(wind=0.0, rain=0.0, snow=0.0, **changes):
        plan = post("plan", **changes)
        if plan.status_code != 200:
            return plan
        forecasts = forecasts_for(plan.json()["weather"], wind, rain, snow)
        return post("analyze", forecasts=forecasts, **changes)

    return run


def test_health(client):
    response = client.get("/api/health")

    assert (response.status_code, response.json()) == (200, {"status": "ok"})


# Successful analysis


def test_calm_trip_is_recommended(analyze):
    response = analyze()
    data = response.json()

    assert response.status_code == 200
    assert data["recommendation"] == {
        "status": "RECOMMENDED",
        "route_id": "r1",
        "least_risky_route_id": None,
        "reason": "No Severe or High miles; the fastest route.",
    }
    assert [(r["id"], r["name"], r["rank"]) for r in data["routes"]] == [
        ("r1", "Direct route", 1),
        ("r2", "via TX 183", 2),
    ]
    assert data["warnings"] == ["Only two distinct routes were found for this trip."]


def test_route_distances_agree(analyze):
    for route in analyze().json()["routes"]:
        by_level = sum(route["summary"]["miles_by_level"].values())
        represented = sum(c["represented_miles"] for c in route["checkpoints"])
        assert by_level == pytest.approx(route["distance_miles"], abs=0.2)
        assert represented == pytest.approx(route["distance_miles"], abs=0.5)


def test_checkpoints_start_at_the_local_departure_time(analyze):
    first, second = analyze().json()["routes"][0]["checkpoints"][:2]

    assert first["mile"] == 0
    assert first["eta_utc"] == "2026-12-30T14:20:00Z"
    assert first["timezone"] == "America/Chicago"
    assert second["mile"] == 10
    assert second["eta_utc"] > first["eta_utc"]


def test_checkpoint_explains_its_risk(analyze):
    checkpoint = analyze(wind=38).json()["routes"][0]["checkpoints"][0]

    assert checkpoint["weather"]["wind_mph"] == 38
    assert checkpoint["risk"] == {
        "level": "SEVERE",
        "cause": "wind",
        "cause_text": "Wind 38 mph with 42,000 lb load",
    }


def test_heatmap_starts_at_departure_and_has_49_hours(analyze):
    heatmap = analyze(snow=1.5).json()["heatmap"]

    assert heatmap["start_utc"] == "2026-12-30T14:20:00Z"
    assert heatmap["cell_size_deg"] == 0.1
    assert all(cell["levels"] == [2] * 49 for cell in heatmap["cells"])


def test_geometry_and_truck_positions_start_and_end_with_the_route(analyze):
    route = analyze().json()["routes"][0]
    points = polyline.decode(route["geometry"])

    assert len(route["hourly_positions"]) == 49
    assert route["hourly_positions"][0] == pytest.approx(points[0], abs=1e-4)
    assert route["hourly_positions"][-1] == pytest.approx(points[-1], abs=1e-4)


def test_no_safe_route_is_not_recommended(analyze):
    recommendation = analyze(wind=60).json()["recommendation"]

    assert recommendation["status"] == "NO_SAFE_ROUTE"
    assert recommendation["route_id"] is None
    assert recommendation["least_risky_route_id"] == "r1"


def test_without_any_weather_the_routes_have_unknown_risk(post):
    response = post("analyze", forecasts=[])
    data = response.json()
    route = data["routes"][0]

    assert response.status_code == 200
    assert data["recommendation"]["status"] == "INCOMPLETE"
    assert data["recommendation"]["route_id"] is None
    assert route["rank"] is None
    assert route["summary"]["average_risk"] is None
    assert route["summary"]["miles_by_level"]["UNKNOWN"] == route["distance_miles"]
    assert route["summary"]["miles_by_level"]["LOW"] == 0
    assert route["checkpoints"][0]["risk"]["level"] == "UNKNOWN"
    assert route["checkpoints"][0]["weather"]["wind_mph"] is None
    assert data["heatmap"]["cells"][0]["levels"] == [None] * 49


def test_repeated_analysis_uses_the_cache(analyze, api):
    first = analyze()
    requests = len(api.requests)

    assert first.status_code == 200
    assert analyze().json() == first.json()
    assert len(api.requests) == requests


# Validation


def place(lat, lon, label="Somewhere"):
    return {"label": label, "lat": lat, "lon": lon}


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"origin": None}, "origin"),
        ({"origin": place(51.5, -0.1)}, "origin"),
        ({"origin": place("abc", -96)}, "origin.lat"),
        ({"origin": place("nan", -96)}, "origin.lat"),
        ({"destination": place(32.777, -96.797)}, "destination"),
        ({"departure_local": "2026-12-28T08:00"}, "departure_local"),
        ({"departure_local": "2026-12-30T08:00Z"}, "departure_local"),
        ({"departure_local": "tomorrow"}, "departure_local"),
        ({"load_lb": -1}, "load_lb"),
        ({"load_lb": 80_001}, "load_lb"),
        ({"interval_miles": 15}, "interval_miles"),
    ],
)
@pytest.mark.parametrize("step", ["plan", "analyze"])
def test_invalid_input_names_the_field(post, api, step, changes, field):
    response = post(step, **changes)
    error = response.json()["error"]

    assert response.status_code == 400
    assert error["code"] == "INVALID_INPUT"
    assert list(error["fields"]) == [field]
    assert api.requests == []


def test_departure_skipped_by_daylight_saving_is_invalid(analyze, monkeypatch):
    monkeypatch.setattr(planner, "_now", lambda: datetime(2027, 3, 12, tzinfo=UTC))

    error = analyze(departure_local="2027-03-14T02:30").json()["error"]

    assert "does not exist" in error["fields"]["departure_local"]


@pytest.mark.parametrize("load", [0, 80_000])
def test_load_limits_are_inclusive(analyze, load):
    assert analyze(load_lb=load).status_code == 200


@pytest.mark.parametrize("step", ["plan", "analyze"])
def test_malformed_json(client, step):
    response = client.post(f"/api/trips/{step}", "{", content_type="application/json")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_INPUT"


# Forecast range. NOW is 29 December, so the forecast ends on 13 January at 23:00 UTC.


@pytest.mark.parametrize(
    ("departure", "status"),
    [("2027-01-11T16:59", 200), ("2027-01-11T17:00", 422)],
)
def test_the_whole_slider_must_fit_in_the_forecast(analyze, departure, status):
    response = analyze(departure_local=departure)

    assert response.status_code == status
    if status == 422:
        assert response.json()["error"]["code"] == "OUTSIDE_FORECAST"


# Provider failures and limits


def test_no_route(analyze, providers):
    providers.routing_status, providers.route = 404, recorded("ors_no_road_nearby.json")

    response = analyze()

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NO_ROUTE"


def test_routing_failure(analyze, providers):
    providers.routing_status = 503

    response = analyze()

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "PROVIDER_ERROR"
    assert response.json()["error"]["fields"] == {}


@pytest.mark.parametrize("step", ["plan", "analyze"])
def test_each_step_is_rate_limited(post, step):
    statuses = [post(step, load_lb=-1).status_code for _ in range(7)]

    assert statuses == [400] * 6 + [429]
    response = post(step)
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert int(response["Retry-After"]) > 0


def test_unknown_address_and_wrong_method_use_the_error_format(client):
    assert client.get("/api/nothing").json()["error"]["code"] == "NOT_FOUND"
    assert client.get("/api/trips/analyze").json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_unexpected_error_does_not_leak_details(analyze, client, monkeypatch):
    def fail(**_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr("trips.api.views.plan_trip", fail)
    client.raise_request_exception = False

    response = analyze()

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "SERVER_ERROR"
    assert "secret" not in response.content.decode()


# Geocoding


def test_geocode(client):
    results = client.get("/api/geocode", {"q": "denver"}).json()["results"]

    assert len(results) == 5
    assert results[0]["label"] == "Denver, Colorado"
    assert set(results[0]) == {"label", "lat", "lon"}


@pytest.mark.parametrize("query", [{}, {"q": "d"}, {"q": "x" * 101}])
def test_geocode_rejects_a_bad_query(client, query):
    response = client.get("/api/geocode", query)

    assert response.status_code == 400
    assert list(response.json()["error"]["fields"]) == ["q"]


def test_heatmap_reports_the_worst_level_each_hour(analyze):
    assert analyze(snow=1.5).json()["heatmap"]["worst_levels"] == [2] * 49


def test_date_beyond_the_calendar_is_a_field_error(analyze):
    response = analyze(departure_local="9999-12-31T23:00")

    assert response.status_code == 400
    assert response.json()["error"]["fields"] == {"departure_local": "Enter a valid date."}


def test_a_short_distance_is_never_rounded_to_zero():
    assert serializers._rounded_miles(0.03) == 0.1
    assert serializers._rounded_miles(0) == 0


# The two steps together


def test_plan_lists_the_cells_and_hours_that_the_analysis_uses(post):
    weather = post("plan").json()["weather"]
    heatmap = post("analyze", forecasts=forecasts_for(weather)).json()["heatmap"]

    # From the departure hour, 14:00, to the hour after departure + 48 h.
    assert weather["params"]["start_hour"] == "2026-12-30T14:00"
    assert weather["params"]["end_hour"] == "2027-01-01T15:00"
    assert weather["cells"] == [{"lat": c["lat"], "lon": c["lon"]} for c in heatmap["cells"]]


def test_analysis_reuses_the_planned_routes(post, api):
    weather = post("plan").json()["weather"]
    requests = len(api.requests)

    assert post("analyze", forecasts=forecasts_for(weather)).status_code == 200
    assert len(api.requests) == requests


def test_analysis_finds_the_routes_again_after_a_restart(post, api):
    weather = post("plan").json()["weather"]
    expected = post("analyze", forecasts=forecasts_for(weather, wind=30)).json()
    caches["routes"].clear()
    requests = len(api.requests)

    assert post("analyze", forecasts=forecasts_for(weather, wind=30)).json() == expected
    assert len(api.requests) > requests


def test_a_missing_cell_is_unknown_and_prevents_a_recommendation(post):
    weather = post("plan").json()["weather"]

    data = post("analyze", forecasts=forecasts_for(weather)[1:]).json()

    assert data["recommendation"]["status"] == "INCOMPLETE"
    levels = [cell["levels"] for cell in data["heatmap"]["cells"]]
    assert levels[0] == [None] * 49
    assert levels[1] == [0] * 49


def test_forecasts_for_another_trip_are_rejected(post):
    weather = post("plan").json()["weather"]

    error = post(
        "analyze", forecasts=forecasts_for(weather), departure_local="2026-12-30T10:20"
    ).json()["error"]

    assert error["code"] == "INVALID_FORECAST"
    assert error["fields"] == {}


def test_forecasts_are_required(post):
    response = post("analyze")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_FORECAST"


def test_body_limit_fits_the_longest_trip():
    """No trip needs more than 500 cells, and none within the US takes more than 150 hours."""
    hours = [f"2026-12-30T{h % 24:02}:00" for h in range(150)]
    units = recorded("open_meteo_two_locations.json")[0]["hourly_units"]
    hourly = {name: [100.25] * 150 for name in units} | {"time": hours}
    cell = {"lat": 39.123456, "lon": -105.123456, "hourly_units": units, "hourly": hourly}
    body = json.dumps(TRIP | {"forecasts": [cell] * MAX_CELLS}, separators=(",", ":"))

    assert len(body) < settings.DATA_UPLOAD_MAX_MEMORY_SIZE


def test_a_larger_body_is_refused(client):
    body = " " * (settings.DATA_UPLOAD_MAX_MEMORY_SIZE + 1)
    response = client.post("/api/trips/analyze", body, content_type="application/json")

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "REQUEST_TOO_LARGE"
