import json
from datetime import UTC, datetime

import httpx
import pytest

from trips.providers import geocoder, open_meteo, ors, osrm, polyline
from trips.providers.http import NoRouteError, ProviderError, request
from trips.tests.conftest import recorded

DALLAS, FORT_WORTH = (32.7767, -96.797), (32.7555, -97.3308)
START, END = datetime(2026, 12, 30, 15, tzinfo=UTC), datetime(2026, 12, 30, 20, tzinfo=UTC)
CELLS = [(39.7, -105.0), (41.9, -87.6)]


# Shared HTTP behaviour


@pytest.mark.parametrize("status", [429, 500, 503])
def test_temporary_failure_is_retried_once(api, status):
    answers = iter([httpx.Response(status), httpx.Response(200)])
    api.respond = lambda _: next(answers)

    assert request("Test", "GET", "https://example.test").status_code == 200
    assert len(api.requests) == 2


def test_second_failure_is_reported(api):
    api.respond = lambda _: httpx.Response(503)

    with pytest.raises(ProviderError, match="Test returned 503"):
        request("Test", "GET", "https://example.test")
    assert len(api.requests) == 2


def test_timeout_is_retried_then_reported(api):
    def time_out(req):
        raise httpx.ReadTimeout("slow", request=req)

    api.respond = time_out

    with pytest.raises(ProviderError, match="ReadTimeout"):
        request("Test", "GET", "https://example.test")
    assert len(api.requests) == 2


def test_bad_request_is_not_retried(api):
    api.respond = lambda _: httpx.Response(400)

    assert request("Test", "GET", "https://example.test").status_code == 400
    assert len(api.requests) == 1


def test_polyline_example_from_the_format_documentation():
    assert polyline.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == [
        (38.5, -120.2),
        (40.7, -120.95),
        (43.252, -126.453),
    ]


def test_polyline_encoding_can_be_decoded_again():
    points = [(38.5, -120.2), (40.7, -120.95), (40.7, -120.95), (-0.00001, 0.00001)]

    assert polyline.encode(points[:2]) == "_p~iF~ps|U_ulLnnqC"
    assert polyline.decode(polyline.encode(points)) == points


# openrouteservice


def test_ors_parses_distance_time_and_position(api):
    data = recorded("ors_dallas_fort_worth.json")
    api.respond = lambda _: httpx.Response(200, json=data)

    routes = ors.fetch_routes([DALLAS, FORT_WORTH], gross_tons=34.9, alternatives=3)

    assert len(routes) == len(data["routes"])
    for route, raw in zip(routes, data["routes"], strict=True):
        assert route.distance_miles == pytest.approx(
            raw["summary"]["distance"] / 1609.344, abs=0.01
        )
        assert route.duration_s == pytest.approx(raw["summary"]["duration"], abs=1)
        assert (route.points[0].lat, route.points[0].lon) == pytest.approx(DALLAS, abs=0.01)
        assert (route.points[-1].lat, route.points[-1].lon) == pytest.approx(FORT_WORTH, abs=0.01)


def test_ors_request_is_truck_specific(api):
    api.respond = lambda _: httpx.Response(200, json=recorded("ors_dallas_fort_worth.json"))

    ors.fetch_routes([DALLAS, FORT_WORTH], gross_tons=34.9)

    sent = json.loads(api.requests[0].content)
    assert sent["coordinates"] == [[-96.797, 32.7767], [-97.3308, 32.7555]]
    assert sent["options"]["vehicle_type"] == "hgv"
    assert sent["options"]["profile_params"]["restrictions"]["weight"] == 34.9
    assert "alternative_routes" not in sent


def test_ors_place_without_a_road_is_no_route(api):
    api.respond = lambda _: httpx.Response(404, json=recorded("ors_no_road_nearby.json"))

    with pytest.raises(NoRouteError):
        ors.fetch_routes([DALLAS, (30.0, -60.0)], gross_tons=34.9)


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(403, json={"error": "Access to this API has been disallowed"}),
        httpx.Response(200, json={"unexpected": True}),
        httpx.Response(200, text="not json"),
    ],
)
def test_ors_other_failures_are_provider_errors(api, response):
    api.respond = lambda _: response

    with pytest.raises(ProviderError):
        ors.fetch_routes([DALLAS, FORT_WORTH], gross_tons=34.9)


# OSRM


def test_osrm_joins_steps_into_one_route(api):
    data = recorded("osrm_dallas_fort_worth.json")
    api.respond = lambda _: httpx.Response(200, json=data)

    route = osrm.fetch_routes(DALLAS, FORT_WORTH, alternatives=3)[0]

    assert route.distance_miles == pytest.approx(data["routes"][0]["distance"] / 1609.344, abs=0.01)
    assert route.duration_s == pytest.approx(data["routes"][0]["duration"], abs=1)
    assert (route.points[-1].lat, route.points[-1].lon) == pytest.approx(FORT_WORTH, abs=0.01)


def test_osrm_no_route(api):
    api.respond = lambda _: httpx.Response(400, json={"code": "NoRoute", "message": "Impossible"})

    with pytest.raises(NoRouteError):
        osrm.fetch_routes(DALLAS, (21.3, -157.86), alternatives=3)


# Open-Meteo


def test_weather_is_matched_to_the_requested_cells(api):
    data = recorded("open_meteo_two_locations.json")
    api.respond = lambda _: httpx.Response(200, json=data)

    forecasts = open_meteo.fetch_forecasts(CELLS, START, END)

    assert list(forecasts) == CELLS
    chicago = forecasts[CELLS[1]]
    assert chicago.start == START
    assert chicago.wind_mph == tuple(data[1]["hourly"]["wind_speed_10m"])
    assert chicago.snow_in == tuple(data[1]["hourly"]["snowfall"])


def test_weather_is_cached(api):
    api.respond = lambda _: httpx.Response(200, json=recorded("open_meteo_two_locations.json"))

    first = open_meteo.fetch_forecasts(CELLS, START, END)
    second = open_meteo.fetch_forecasts(CELLS, START, END)

    assert first == second
    assert len(api.requests) == 1


def test_missing_hours_stay_missing(api):
    data = recorded("open_meteo_two_locations.json")
    data[0]["hourly"]["rain"][2] = None
    api.respond = lambda _: httpx.Response(200, json=data)

    assert open_meteo.fetch_forecasts(CELLS, START, END)[CELLS[0]].rain_in[2] is None


def change_units(data):
    data[0]["hourly_units"]["wind_speed_10m"] = "km/h"


def change_hours(data):
    data[0]["hourly"]["time"][0] = "2026-12-30T00:00"


def drop_location(data):
    data.pop()


@pytest.mark.parametrize("damage", [change_units, change_hours, drop_location])
def test_unexpected_weather_is_rejected_not_guessed(api, damage):
    data = recorded("open_meteo_two_locations.json")
    damage(data)
    api.respond = lambda _: httpx.Response(200, json=data)

    assert open_meteo.fetch_forecasts(CELLS, START, END) == {}


def test_one_failed_batch_does_not_lose_the_others(api):
    location = recorded("open_meteo_two_locations.json")[0]
    cells = [(30 + i / 10, -100.0) for i in range(150)]

    def respond(req):
        count = len(req.url.params["latitude"].split(","))
        return httpx.Response(200, json=[location] * count) if count == 100 else httpx.Response(500)

    api.respond = respond

    assert set(open_meteo.fetch_forecasts(cells, START, END)) == set(cells[:100])


# Photon


def test_geocoder_returns_five_labelled_places_without_duplicates(api):
    api.respond = lambda _: httpx.Response(200, json=recorded("photon_denver.json"))

    places = geocoder.search("denver")

    assert places[0].label == "Denver, Colorado"
    assert (places[0].lat, places[0].lon) == pytest.approx((39.739, -104.985), abs=0.01)
    assert len(places) == 5
    assert len({place.label for place in places}) == 5


def test_geocoder_caches_the_normalised_query(api):
    api.respond = lambda _: httpx.Response(200, json=recorded("photon_denver.json"))

    assert geocoder.search("Denver ") == geocoder.search("  denver")
    assert len(api.requests) == 1
    assert api.requests[0].url.params["countrycode"] == "US"


def test_geocoder_builds_a_label_for_an_address(api):
    feature = {
        "properties": {
            "housenumber": "1600",
            "street": "South Main Street",
            "city": "Duncanville",
            "state": "Texas",
        },
        "geometry": {"coordinates": [-96.9, 32.6]},
    }
    api.respond = lambda _: httpx.Response(200, json={"features": [feature]})

    assert geocoder.search("1600 main")[0].label == "1600 South Main Street, Duncanville, Texas"


def test_geocoder_failure_is_reported_and_not_cached(api):
    api.respond = lambda _: httpx.Response(403)

    for _ in range(2):
        with pytest.raises(ProviderError):
            geocoder.search("denver")
    assert len(api.requests) == 2


# Unexpected response shapes


@pytest.mark.parametrize(
    "payload", [None, [], {}, {"features": None}, {"routes": None}, {"code": "Ok"}]
)
def test_malformed_responses_are_provider_errors(api, payload):
    api.respond = lambda _: httpx.Response(200, json=payload)

    with pytest.raises(ProviderError):
        geocoder.search("denver")
    with pytest.raises(ProviderError):
        ors.fetch_routes([DALLAS, FORT_WORTH], 35)
    with pytest.raises(ProviderError):
        osrm.fetch_routes(DALLAS, FORT_WORTH, 3)


def test_malformed_weather_is_unknown_rather_than_a_crash(api):
    body = {"hourly_units": open_meteo.EXPECTED_UNITS, "hourly": None}
    api.respond = lambda _: httpx.Response(200, json=[body, body])

    assert open_meteo.fetch_forecasts(CELLS, START, END) == {}


# Open-Meteo errors and its optional key

LIMIT_REASON = "Too many requests"


@pytest.mark.parametrize("status", [400, 429, 500])
def test_weather_error_logs_the_status_and_reason(api, caplog, status):
    body = {"error": True, "reason": LIMIT_REASON}
    api.respond = lambda _: httpx.Response(status, json=body)

    assert open_meteo.fetch_forecasts(CELLS, START, END) == {}  # unknown, not invented
    assert f"No weather for 2 cells: Open-Meteo returned {status}: {LIMIT_REASON}" in caplog.text


@pytest.mark.parametrize("body", ["<html>Bad gateway</html>", "[]", "{}", ""])
def test_weather_error_without_a_reason_still_logs_the_status(api, caplog, body):
    api.respond = lambda _: httpx.Response(502, text=body)

    assert open_meteo.fetch_forecasts(CELLS, START, END) == {}
    assert "Open-Meteo returned 502" in caplog.text


def test_without_a_key_the_free_weather_service_is_used(api):
    api.respond = lambda _: httpx.Response(200, json=recorded("open_meteo_two_locations.json"))
    open_meteo.fetch_forecasts(CELLS, START, END)

    [sent] = api.requests
    assert sent.url.host == "api.open-meteo.com"
    assert "apikey" not in sent.url.params


def test_with_a_key_the_customer_weather_service_is_used(api, settings):
    settings.OPEN_METEO_API_KEY = "secret-key"
    api.respond = lambda _: httpx.Response(200, json=recorded("open_meteo_two_locations.json"))
    forecasts = open_meteo.fetch_forecasts(CELLS, START, END)

    [sent] = api.requests
    assert sent.url.host == "customer-api.open-meteo.com"
    assert sent.url.params["apikey"] == "secret-key"
    assert set(forecasts) == set(CELLS)


@pytest.mark.parametrize("failure", ["status", "rejected", "timeout", "none"])
def test_the_weather_key_and_url_are_never_logged(api, settings, caplog, failure):
    settings.OPEN_METEO_API_KEY = "secret-key"
    caplog.set_level("DEBUG")  # the root level; the HTTP libraries keep their own

    def respond(sent):
        if failure == "timeout":
            raise httpx.ReadTimeout(f"slow: {sent.url}", request=sent)
        if failure == "none":
            return httpx.Response(200, json=recorded("open_meteo_two_locations.json"))
        status = 429 if failure == "status" else 400
        return httpx.Response(status, json={"reason": "Key secret-key\nis not allowed"})

    api.respond = respond
    open_meteo.fetch_forecasts(CELLS, START, END)

    assert "secret-key" not in caplog.text
    assert "latitude" not in caplog.text
    if failure in ("status", "rejected"):
        assert "Key [key] is not allowed" in caplog.text
