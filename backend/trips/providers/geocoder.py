"""US place and address search from Photon, hosted by HeiGIT."""

from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache

from trips.providers.http import MALFORMED_RESPONSE, ProviderError, request

URL = "https://api.heigit.org/photon/v1/api"
CACHE_S = 24 * 60 * 60
MAX_RESULTS = 5


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float


def search(query: str) -> list[Place]:
    normalised = " ".join(query.lower().split())
    # Quoting keeps spaces and control characters out of the cache key.
    key = "geocode:" + normalised.encode().hex()
    places = cache.get(key)
    if places is None:
        places = _fetch(normalised)
        cache.set(key, places, CACHE_S)
    return places


def _fetch(query: str) -> list[Place]:
    response = request(
        "Photon",
        "GET",
        URL,
        params={"q": query, "countrycode": "US", "lang": "en", "limit": MAX_RESULTS * 2},
        headers={"Authorization": settings.HEIGIT_API_KEY},
    )
    if response.status_code != 200:
        raise ProviderError(f"Photon returned {response.status_code}")
    try:
        found = [_parse_place(feature) for feature in response.json()["features"]]
    except MALFORMED_RESPONSE as error:
        raise ProviderError("Photon returned an unexpected response") from error
    return _without_duplicates(found)[:MAX_RESULTS]


def _parse_place(feature: dict) -> Place:
    details = feature["properties"]
    street = " ".join(filter(None, [details.get("housenumber"), details.get("street")]))
    parts = [details.get("name") or street, details.get("city"), details.get("state")]
    lon, lat = feature["geometry"]["coordinates"]
    # dict.fromkeys drops repeats, such as a city whose name is also its "city" value.
    return Place(label=", ".join(dict.fromkeys(filter(None, parts))), lat=lat, lon=lon)


def _without_duplicates(places: list[Place]) -> list[Place]:
    """Keep the first of any places with the same label or practically the same position."""
    unique: list[Place] = []
    seen = set()
    for place in places:
        position = (round(place.lat, 2), round(place.lon, 2))
        if place.label and place.label not in seen and position not in seen:
            unique.append(place)
            seen |= {place.label, position}
    return unique
