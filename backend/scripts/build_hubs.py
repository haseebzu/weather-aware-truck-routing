"""Build trips/data/hubs.json: interstate points near the cities below.

Run from backend/:  python scripts/build_hubs.py   (takes 2 to 3 minutes)

Each hub has two points, one per direction of travel. A route sent to the wrong carriageway has to
drive on to the next exit and turn around, so the app picks the point that matches its direction.

No coordinates are typed in by hand:
1. The geocoder finds the city centre.
2. OpenStreetMap provides nearby sections of the wanted interstate, and their direction.
3. The routing API must snap both points, for trucks, to that interstate.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from math import asin, atan2, cos, degrees, hypot, radians, sin, sqrt
from pathlib import Path

import httpx
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND / ".env")
HEADERS = {"Authorization": os.environ["HEIGIT_API_KEY"].strip()}
OUTPUT = BACKEND / "trips" / "data" / "hubs.json"

# Far enough out to avoid downtown streets, close enough to deserve the city's name.
NEAREST_KM, PREFERRED_KM, FARTHEST_KM = 10, 18, 35
SITES_PER_CITY = 4  # spares, in case the first choice cannot be verified
CARRIAGEWAY_GAP_M = 150
SNAP_TOLERANCE_M = 5

CITIES = """
Seattle, WA, I 90; Spokane, WA, I 90; Portland, OR, I 84
Medford, OR, I 5; Boise, ID, I 84; Butte, MT, I 90
Billings, MT, I 90; Rapid City, SD, I 90; Sioux Falls, SD, I 90
Bismarck, ND, I 94; Fargo, ND, I 94; Minneapolis, MN, I 94
Madison, WI, I 90; Chicago, IL, I 80; Indianapolis, IN, I 70
Detroit, MI, I 94; Toledo, OH, I 80; Cleveland, OH, I 80
Columbus, OH, I 70; Cincinnati, OH, I 75; Pittsburgh, PA, I 76
Harrisburg, PA, I 81; Scranton, PA, I 81; Buffalo, NY, I 90
Albany, NY, I 90; Boston, MA, I 90; Hartford, CT, I 84
Baltimore, MD, I 95; Richmond, VA, I 95; Roanoke, VA, I 81
Charleston, WV, I 64; Raleigh, NC, I 40; Charlotte, NC, I 85
Columbia, SC, I 26; Atlanta, GA, I 20; Savannah, GA, I 95
Jacksonville, FL, I 10; Tallahassee, FL, I 10; Orlando, FL, I 4
Tampa, FL, I 75; Miami, FL, I 75; Mobile, AL, I 10
Birmingham, AL, I 20; Nashville, TN, I 40; Knoxville, TN, I 40
Memphis, TN, I 40; Louisville, KY, I 64; St. Louis, MO, I 70
Kansas City, MO, I 70; Springfield, MO, I 44; Des Moines, IA, I 80
Omaha, NE, I 80; Salina, KS, I 70
Wichita, KS, I 35; Oklahoma City, OK, I 40; Tulsa, OK, I 44
Little Rock, AR, I 40; Shreveport, LA, I 20; Jackson, MS, I 20
New Orleans, LA, I 10; Houston, TX, I 10; San Antonio, TX, I 10
Dallas, TX, I 635; Dallas, TX, I 20; Fort Worth, TX, I 20
Fort Worth, TX, I 820; Odessa, TX, I 20; El Paso, TX, I 10
Amarillo, TX, I 40; Albuquerque, NM, I 40; Tucson, AZ, I 10
Phoenix, AZ, I 10; Las Vegas, NV, I 15
Elko, NV, I 80; Salt Lake City, UT, I 80
Rock Springs, WY, I 80; Cheyenne, WY, I 80; Casper, WY, I 25
Denver, CO, I 70; Grand Junction, CO, I 70; Colorado Springs, CO, I 25
Sacramento, CA, I 80; Redding, CA, I 5; Barstow, CA, I 40
San Diego, CA, I 8
"""

City = tuple[str, str, str]  # name, state, interstate
Point = tuple[float, float]  # lat, lon


def main() -> int:
    cities: list[City] = [
        tuple(part.strip() for part in entry.split(","))
        for line in CITIES.strip().splitlines()
        for entry in line.split(";")
    ]
    with ThreadPoolExecutor(4) as pool:
        centers = dict(zip(cities, pool.map(find_city_center, cities), strict=True))
    print(f"Located {len(centers)} cities", flush=True)

    sites = find_sites(centers)
    print(f"Found {sum(map(len, sites.values()))} possible sites", flush=True)
    pairs = find_carriageways(sites)
    print(f"Found {sum(map(len, pairs.values()))} sites with both directions", flush=True)
    snapped = snap_for_trucks(
        [point for options in pairs.values() for pair in options for point in pair]
    )

    hubs, failed = [], []
    for city, options in pairs.items():
        name, state, interstate = city
        verified = [pair for pair in options if all(interstate in snapped[point] for point in pair)]
        if verified:
            points = [
                {"lat": round(lat, 6), "lon": round(lon, 6), "bearing": round(bearing)}
                for lat, lon, bearing in verified[0]
            ]
            hubs.append({"name": name, "state": state, "interstate": interstate, "points": points})
        else:
            failed.append(city)

    rows = ",\n".join("  " + json.dumps(hub) for hub in hubs)
    OUTPUT.write_text(f"[\n{rows}\n]\n", encoding="utf-8")
    print(f"Verified {len(hubs)} of {len(cities)} hubs")
    for city in failed:
        print("FAILED:", *city)
    return 1 if failed else 0


def find_city_center(city: City) -> Point:
    name, state, _ = city
    response = httpx.get(
        "https://api.heigit.org/photon/v1/api",
        headers=HEADERS,
        params={"q": f"{name}, {state}", "countrycode": "US", "layer": "city", "limit": 1},
        timeout=20,
    ).raise_for_status()
    lon, lat = response.json()["features"][0]["geometry"]["coordinates"]
    return lat, lon


def query_openstreetmap(query: str) -> httpx.Response:
    """Send one large query at a time: the public Overpass server limits parallel use."""
    return httpx.post(
        "https://overpass-api.de/api/interpreter",
        data={"data": query},
        headers={"User-Agent": "weather-aware-truck-routing"},
        timeout=180,
    ).raise_for_status()


def find_sites(centers: dict[City, Point]) -> dict[City, list[Point]]:
    """Return a few points on each city's interstate, best distance from the centre first."""
    parts = "".join(
        f"way(around:{FARTHEST_KM * 1000},{lat},{lon})"
        f'[highway=motorway][ref~"(^|;) *{city[2]} *(;|$)"];'
        for city, (lat, lon) in centers.items()
    )
    response = query_openstreetmap(
        f"[out:csv(ref,::lat,::lon;false)][timeout:170];({parts});out center;"
    )
    roads = []
    for line in response.text.splitlines():
        ref, lat, lon = line.split("\t")
        roads.append((road_refs(ref), (float(lat), float(lon))))

    sites = {}
    for city, center in centers.items():
        distances = {point: distance_km(center, point) for refs, point in roads if city[2] in refs}
        suitable = [p for p, km in distances.items() if NEAREST_KM <= km <= FARTHEST_KM]
        suitable.sort(key=lambda point: abs(distances[point] - PREFERRED_KM))
        sites[city] = suitable[:SITES_PER_CITY]
    return sites


def find_carriageways(
    sites: dict[City, list[Point]],
) -> dict[City, list[list[tuple[float, float, float]]]]:
    """For each site, return [lat, lon, bearing] on two carriageways that run opposite ways."""
    parts = "".join(
        f"way(around:{CARRIAGEWAY_GAP_M},{lat},{lon})[highway=motorway][oneway=yes][ref];"
        for points in sites.values()
        for lat, lon in points
    )
    response = query_openstreetmap(f"[out:json][timeout:170];({parts});out tags geom;")
    roads = [
        (road_refs(way["tags"]["ref"]), [(node["lat"], node["lon"]) for node in way["geometry"]])
        for way in response.json()["elements"]
    ]

    pairs = {}
    for city, points in sites.items():
        lines = [line for refs, line in roads if city[2] in refs]
        pairs[city] = []
        for site in points:
            nearest = sorted((nearest_on_line(site, line) for line in lines), key=lambda n: n[0])
            nearest = [n for n in nearest if n[0] <= CARRIAGEWAY_GAP_M]
            opposite = [n for n in nearest if angle_between(n[3], nearest[0][3]) > 150]
            if opposite:
                pairs[city].append([nearest[0][1:], opposite[0][1:]])
    return pairs


def nearest_on_line(site: Point, line: list[Point]) -> tuple[float, float, float, float]:
    """Return metres away, lat, lon and the direction of travel at the line's closest point."""
    meters_per_lat, meters_per_lon = 111_200, 111_200 * cos(radians(site[0]))
    found = []
    for (lat_a, lon_a), (lat_b, lon_b) in pairwise(line):
        north, east = (lat_b - lat_a) * meters_per_lat, (lon_b - lon_a) * meters_per_lon
        to_north, to_east = (site[0] - lat_a) * meters_per_lat, (site[1] - lon_a) * meters_per_lon
        length_squared = north**2 + east**2
        share = (to_north * north + to_east * east) / length_squared if length_squared else 0
        share = min(max(share, 0), 1)
        found.append(
            (
                hypot(to_north - share * north, to_east - share * east),
                lat_a + share * (lat_b - lat_a),
                lon_a + share * (lon_b - lon_a),
                degrees(atan2(east, north)) % 360,
            )
        )
    return min(found)


def angle_between(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def snap_for_trucks(points: list[tuple[float, float, float]]) -> dict[tuple, set[str]]:
    """Return the road references the routing API finds at each point."""
    response = httpx.post(
        "https://api.heigit.org/openrouteservice/v2/snap/driving-hgv/json",
        headers=HEADERS,
        json={"locations": [[lon, lat] for lat, lon, _ in points], "radius": 350},
        timeout=60,
    ).raise_for_status()
    roads = {}
    for point, result in zip(points, response.json()["locations"], strict=True):
        roads[point] = set()
        if result:
            lon, lat = result["location"]
            if distance_km(point[:2], (lat, lon)) * 1000 <= SNAP_TOLERANCE_M:
                roads[point] = road_refs(result.get("name", ""))
    return roads


def road_refs(name: str) -> set[str]:
    """Split a road name such as "Dwight D. Eisenhower Highway, I 70, US 40" into its parts."""
    return {part.strip() for part in name.replace(";", ",").split(",")}


def distance_km(a: Point, b: Point) -> float:
    lat_a, lon_a, lat_b, lon_b = map(radians, (*a, *b))
    h = sin((lat_b - lat_a) / 2) ** 2 + cos(lat_a) * cos(lat_b) * sin((lon_b - lon_a) / 2) ** 2
    return 6371 * 2 * asin(sqrt(h))


if __name__ == "__main__":
    sys.exit(main())
