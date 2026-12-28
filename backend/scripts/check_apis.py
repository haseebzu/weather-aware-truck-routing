"""Make one real request to each external API and report status, units and response shape.

Run from backend/:  python scripts/check_apis.py
The API key is never printed.
"""

import os
import sys
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
KEY = os.environ.get("HEIGIT_API_KEY", "").strip()

DALLAS = [-96.7970, 32.7767]  # lon, lat
FORT_WORTH = [-97.3308, 32.7555]


def shape(value, depth: int = 0) -> str:
    """Describe JSON structure by key and type, without dumping the data."""
    if isinstance(value, dict):
        if depth == 5:
            return "{...}"
        return "{" + ", ".join(f"{k}: {shape(v, depth + 1)}" for k, v in value.items()) + "}"
    if isinstance(value, list):
        return f"[{len(value)} x {shape(value[0], depth + 1)}]" if value else "[]"
    return type(value).__name__


def check(name: str, method: str, url: str, needs_key: bool, **kwargs) -> dict | list | None:
    """Send one request. Return the parsed body, or None if it failed."""
    print(f"\n== {name}\n{method} {url}")
    if needs_key and not KEY:
        print("SKIPPED: HEIGIT_API_KEY is missing from backend/.env")
        return None
    headers = {"Authorization": KEY} if needs_key else {}
    try:
        response = httpx.request(method, url, headers=headers, timeout=20, **kwargs)
    except httpx.HTTPError as error:
        print(f"FAILED: {type(error).__name__}")
        return None

    print(f"status: {response.status_code} in {response.elapsed.total_seconds():.2f} s")
    for header, value in response.headers.items():
        if "ratelimit" in header.lower():
            print(f"{header}: {value}")
    if response.status_code != 200:
        body = response.text[:400]
        print("body:", body.replace(KEY, "<key>") if KEY else body)
        return None
    data = response.json()
    print("shape:", shape(data))
    return data


def main() -> int:
    directions = check(
        "Directions (driving-hgv)",
        "POST",
        "https://api.heigit.org/openrouteservice/v2/directions/driving-hgv/json",
        needs_key=True,
        json={
            "coordinates": [DALLAS, FORT_WORTH],
            "options": {
                "vehicle_type": "hgv",
                "profile_params": {"restrictions": {"weight": 34.9}},
            },
        },
    )
    if directions:
        summary = directions["routes"][0]["summary"]
        km = summary["distance"] / 1000
        print(f"units: {summary} -> {km:.1f} km and {summary['duration'] / 60:.0f} min if m and s")

    geocoding = check(
        "Geocoding (Photon)",
        "GET",
        "https://api.heigit.org/photon/v1/api",
        needs_key=True,
        params={"q": "denver", "countrycode": "US", "limit": 5, "lang": "en"},
    )
    if geocoding:
        for feature in geocoding["features"]:
            place = feature["properties"]
            print(place.get("name"), place.get("state"), feature["geometry"]["coordinates"])

    weather = check(
        "Open-Meteo (two locations)",
        "GET",
        "https://api.open-meteo.com/v1/forecast",
        needs_key=False,
        params={
            "latitude": "39.74,41.88",
            "longitude": "-104.99,-87.63",
            "hourly": "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall",
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "UTC",
            "forecast_days": 3,
        },
    )
    if weather:
        print("units:", weather[0]["hourly_units"])

    passed = all([directions, geocoding, weather])
    print("\nAll checks passed" if passed else "\nSome checks did not pass")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
