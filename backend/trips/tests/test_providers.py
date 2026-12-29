import json

import httpx
import pytest

from trips.providers import geocoder, ors, osrm, polyline
from trips.providers.http import NoRouteError, ProviderError, request
from trips.tests.conftest import recorded

DALLAS, FORT_WORTH = (32.7767, -96.797), (32.7555, -97.3308)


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
