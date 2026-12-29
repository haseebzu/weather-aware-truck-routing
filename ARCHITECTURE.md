# Weather-Aware Truck Routing: Architecture

A React + Django app that compares three truck routes, scores the weather a driver will meet at each point **at the time they reach it**, and recommends the safest practical route.

## 1. Overview

```mermaid
flowchart LR
    U[Driver] --> FE[React SPA<br/>MapLibre]
    FE -->|REST / JSON| API[Django REST API]
    API --> P[Trip planner]
    P --> R[Routing service]
    P --> K[Risk engine]
    P --> C[Recommender]
    R --> ORS[openrouteservice<br/>driving-hgv]
    FE -->|Raw forecasts| OM[Open-Meteo]
    API --> G[Geocoding service] --> PHO[Photon / HeiGIT]
    R & G <--> CA[(Cache)]
    FE --> T[OpenFreeMap tiles]
```

Principles:

1. **All decisions are made in Django.** React displays results and never calculates risk. It downloads forecasts, but only passes the raw values on.
2. **Risk and ranking are pure functions.** No network, Django or clock access, so every rule is unit-testable.
3. **One weather download serves everything.** Checkpoints and the 48-hour heatmap share it, so the slider makes no network calls.
4. **Failures are visible.** Missing weather is reported as unknown, never as low risk.

### Stack

| Layer | Choice | Reason |
|---|---|---|
| Frontend | React, TypeScript, Vite | Single map screen; no need for server rendering |
| Map | MapLibre GL JS, OpenFreeMap tiles | GPU rendering, no map key |
| Server state | TanStack Query | Loading, error and cancellation handling |
| UI state | Zustand | The slider can update the map without re-rendering the page |
| Backend | Django, Django REST Framework | Required by the brief |
| HTTP client | httpx | Timeouts and parallel requests |
| Routing | openrouteservice (HeiGIT) | Truck profile |
| Geocoding | Photon (HeiGIT) | Autocomplete; same key as routing |
| Weather | Open-Meteo | Hourly forecast, many locations per request, no key, callable from a browser |

There is no application database: each analysis is computed from the request and cached.

## 2. Request flow

```mermaid
sequenceDiagram
    participant FE as React
    participant API as Django
    participant ORS as openrouteservice
    participant OM as Open-Meteo
    FE->>API: POST /api/trips/plan
    API->>API: Validate, convert departure to UTC
    API->>ORS: Base route, then candidate routes
    ORS-->>API: Geometry, distance, step durations
    API->>API: Select 3 distinct routes
    API->>API: Build checkpoints, ETAs, heatmap grid
    API-->>FE: Cells, hours, variables and units needed
    FE->>OM: Batched hourly forecast for unique cells
    OM-->>FE: Wind, rain, snow
    FE->>API: POST /api/trips/analyze: same trip + raw forecasts
    API->>API: Reuse the cached routes, or find them again
    API->>API: Check the forecasts strictly
    API->>API: Classify, summarise, rank
    API-->>FE: Routes, checkpoints, heatmap, recommendation
```

### Why the browser downloads the forecasts

Open-Meteo's free limits are per IP address. On Render the API shares its outgoing address with other apps, and they used up the daily limit, so trips had no weather. Each driver's own connection has its own limit.

Only the download moved. The browser does not read the values: Django does all hour matching, risk, heatmap levels, summaries and ranking.

**Trust:** forecasts now come from the client, so Django treats them as untrusted input (section 6). The checks stop malformed or impossible data, but cannot prove that a believable value is real. A client that sends false forecasts only falsifies its own result, because analyses are never stored or shown to anyone else. If results were ever shared, the server would need to download the forecasts itself.

**Privacy:** Open-Meteo sees the driver's IP address and the cells along the routes.

## 3. Project structure

```
backend/
  config/                  settings, urls, wsgi
  trips/
    api/                   views.py, serializers.py, urls.py
    domain/                pure Python, no Django imports
      models.py            Route, Checkpoint, Weather, RiskLevel
      risk.py              thresholds and load rules
      checkpoints.py       sampling, ETAs, represented miles
      corridor.py          heatmap grid
      recommend.py         route summary and ranking
    services/
      planner.py           plans a trip, then analyses it
      routing.py           candidate generation and selection
    providers/             external APIs behind small interfaces
      ors.py  osrm.py  geocoder.py
      open_meteo.py        forecast request and strict checks, no network
      http.py  polyline.py shared retry, errors and decoding
    data/hubs.json         interstate waypoints for detours
    tests/
  scripts/                 check_apis.py, build_hubs.py
frontend/src/
  api/                     client, types, forecast download
  features/
    trip-form/             inputs and validation
    map/                   map, routes, checkpoints, heatmap layers
    routes/                route cards and recommendation
    timeline/              0-48 h slider
  store/                   selected route, forecast hour
```

Dependencies point inward: `api → services → domain`. Providers can be swapped or mocked without touching the rules.

## 4. Generating three routes

openrouteservice only returns alternatives for routes up to **100 km**, so long trips need another method.

1. Request the base route with the `driving-hgv` profile, `options.vehicle_type: "hgv"` and `options.profile_params.restrictions.weight`. Truck restrictions only apply when `vehicle_type` is sent.
2. **If the base route is 100 km or less**, request up to three native alternatives.
3. **For longer trips, or to fill gaps**, force detours through hubs from `hubs.json`. These are points on interstates near major cities, not in downtowns. Choose up to four on both sides of the base route, preferring the smallest straight-line detour.
4. Request the candidates in parallel and reject any that:
   - take more than 1.5 times the fastest duration
   - share more than 80% of their length with a selected route
   - backtrack around the waypoint
5. Keep the base route and the two fastest remaining candidates. If fewer than three survive, relax the overlap limit to 90%.

**How overlap is measured:** each route becomes the set of 0.01° cells (about 0.7 miles) it crosses. Overlap is the share of a candidate's cells that are in, or next to, another route's cells.

**Hubs have one point per travel direction.** A waypoint on the wrong carriageway forces the truck to the next exit and back, 7 to 11 miles in live tests. The app picks the point whose bearing best matches the trip. `scripts/build_hubs.py` builds the list from OpenStreetMap and keeps a hub only if the routing API snaps both points to the expected interstate.

If three distinct routes still do not exist, return those found with a warning. A duplicate is never presented as a third option. Short trips such as Dallas to Fort Worth may genuinely have fewer than three.

**Load weight:** the routing API uses gross vehicle weight, while the user enters load weight. The app adds an assumed 35,000 lb empty tractor-trailer weight and converts to metric tons. Risk rules use the **load weight** as entered. If load plus empty weight exceeds 80,000 lb, the usual US gross limit, the trip is still analysed but the response includes a warning.

**Fallback:** if the truck profile is unavailable, use OSRM's car profile and display a clear "not truck-specific" warning. The public OSRM server asks for light use, so the fallback sends one request for native alternatives and does not try hubs.

## 5. Checkpoints and ETAs

- Checkpoints sit at mile 0, every 10, 25 or 50 miles, and at the destination.
- Each ETA is interpolated from cumulative **step durations**, so slow city miles and fast highway miles are treated differently.
- Each checkpoint represents the road halfway to its neighbours. These lengths add up to the full route distance and provide the mileage in each risk level.

Example for a 60-mile route sampled every 25 miles:

| Checkpoint | Represents | Miles |
|---|---|---|
| 0 | 0–12.5 | 12.5 |
| 25 | 12.5–37.5 | 25 |
| 50 | 37.5–55 | 17.5 |
| 60 | 55–60 | 5 |
| **Total** | | **60** |

ETAs assume continuous driving. Rest breaks and hours-of-service limits are not modelled, and the UI says so.

Trips longer than 48 hours outlast the slider. Checkpoints still cover the whole trip, and the UI says that the truck arrives after the slider ends.

## 6. Weather

### Variables

| Rule | Open-Meteo field | Unit |
|---|---|---|
| Wind | `wind_speed_10m` | mph |
| Rain | `rain + showers` | in/hr |
| Snow | `snowfall` | in/hr |

- `precipitation` is not used for rain because it also includes snow.
- `rain + showers` is rounded to 3 decimals, so floating-point error cannot move a value across a boundary.
- Gusts are shown for information but do not affect the score, because the brief only specifies wind.

### Downloading in the browser

`frontend/src/api/weather.ts` requests the cells from `plan` in parallel batches of 100.

- Each batch has a 20-second timeout and one retry after 1 second. A 429 is not retried, because a limit does not clear that quickly.
- Forecasts stay in memory for 30 minutes, by cell and forecast window. Trying again only requests missing cells.
- Cancelling the trip stops the downloads.
- Cells that fail are left out and become unknown. The page says why, with Open-Meteo's own reason if a limit was reached.

### Checking the forecasts

`backend/trips/providers/open_meteo.py` rejects the whole request with `INVALID_FORECAST` unless every forecast has:

- a cell from this trip's plan, sent once
- exactly the planned hours, in order
- exactly the expected variables and units (Open-Meteo labels them `mp/h` and `inch`)
- one value per hour, each a finite number from 0 to 1,000 or `null`

A missing cell or a `null` value is allowed and is unknown, never Low.

### Matching weather to an ETA

Wind is an instantaneous value, while rain and snow are totals for the **preceding hour**. For an ETA of 14:20:

- **Wind:** the higher of 14:00 and 15:00
- **Rain and snow:** the 15:00 value, which covers 14:00–15:00

For an ETA exactly on the hour, wind uses that hour and rain and snow use the next hour's total.

### Forecast window

Request from the departure hour to the later of departure + 48 h or the final ETA, plus one hour. Open-Meteo forecasts up to 16 days, so trips whose window falls outside this range are rejected with a clear message.

### Staying within limits

Open-Meteo's free tier allows 600 calls per minute. Each location in a batched request counts as one call: a live two-location request returned `x-ratelimit-cost: 2.0`. Three long routes at 10-mile spacing could exceed the limit alone.

- Use **one grid** for checkpoints and heatmap: the cells that the routes cross. Each cell is downloaded once, even when routes share it, so both views always agree.
- Limit one analysis to 500 cells.
- If a trip exceeds the limit, enlarge the **weather cells** (0.1° → 0.15° → 0.25° → 0.35°, then larger if needed). Checkpoint spacing never changes, and the response reports the cell size used. On very long trips, neighbouring checkpoints can share a cell and therefore a forecast; the UI and README say so.

## 7. Risk engine

Levels: `LOW = 0`, `MODERATE = 1`, `HIGH = 2`, `SEVERE = 3`, `NO_TRAVEL = 4`.

The brief's ranges share endpoints (0.25 in/hr of rain is both Moderate and High) and leave gaps between whole numbers (34.5 mph). The app uses continuous ranges, and **a value on a shared boundary takes the higher risk**.

| Condition | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | < 25 | 25 to < 35 | 35 to < 45 | 45 to < 55 | ≥ 55 |
| Rain (in/hr) | < 0.10 | 0.10 to < 0.25 | 0.25 to < 0.50 | 0.50 to 1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5 to < 1.0 | 1.0 to < 2.0 | 2.0 to 3.0 | > 3.0 |

Load rules then adjust the wind level:

| Wind | Load | Result |
|---|---|---|
| ≥ 55 mph | Any | No Travel |
| 45 to < 55 mph | > 30,000 lb | No Travel |
| 35 to < 45 mph | > 40,000 lb | Severe |

**Checkpoint risk is the highest of adjusted wind, rain and snow.** The response includes the cause (`wind`) and a sentence for the driver (`cause_text`), such as "Wind 38.4 mph with 42,000 lb load". Weather values are shown unrounded, because "55 mph" for 54.7 mph would contradict its level.

**Missing values:** if any of wind, rain or snow is missing, the checkpoint is `UNKNOWN`, unless a known value already reaches No Travel. Missing data cannot make that safer.

The simplified code below assumes all values are present:

```python
def classify(weather: Weather, load_lb: float) -> Risk:
    levels = {
        "wind": wind_level(weather.wind_mph, load_lb),
        "rain": rain_level(weather.rain_in_hr),
        "snow": snow_level(weather.snow_in_hr),
    }
    cause = max(levels, key=levels.get)
    return Risk(level=levels[cause], cause=cause)
```

## 8. Recommendation

Routes are compared in this order, moving to the next rule only on a tie:

1. Fewest **No Travel** miles
2. Fewest Severe miles
3. Fewest High miles
4. Lowest average risk (weighted by miles)
5. Shortest travel time

```python
def rank_key(s: RouteSummary):
    return (
        s.no_travel_miles > 0,  # unrounded: any No Travel ranks below none
        round(s.no_travel_miles),
        round(s.severe_miles),
        round(s.high_miles),
        round(s.average_risk, 1),
        s.duration_s,
    )
```

- **The No Travel rule is an addition.** The brief's order starts at Severe, which would let a route with 60 mph winds win for having no Severe miles.
- **Any No Travel distance counts.** Rounding alone would let 0.4 No Travel miles tie with zero, so routes with any are ranked after routes with none. Statuses also use the unrounded value.
- **Rounding makes travel time meaningful.** Without it, a 0.01 difference in average risk could outweigh hours of driving.

Example:

| Route | No Travel mi | Severe mi | High mi | Avg risk | Time | Rank |
|---|---|---|---|---|---|---|
| A | 0 | 40 | 10 | 0.6 | 10 h 00 | 3 |
| B | 0 | 0 | 25 | 0.4 | 11 h 10 | 2 |
| C | 0 | 0 | 0 | 0.4 | 11 h 40 | **1** |

Outcomes:

| Status | When | UI |
|---|---|---|
| `NO_SAFE_ROUTE` | Every route has No Travel miles | Advise delaying; show the least risky route without recommending it |
| `INCOMPLETE` | Any route has unknown miles | Show available results without a recommendation or ranks |
| `RECOMMENDED` | Otherwise | Highlight route and explain why, including what is wrong with the fastest route if another one won |

Statuses are checked in this order, so known No Travel conditions on every route are reported even when other weather is missing.

## 9. API

A trip takes two requests, with the forecast download between them.

### `POST /api/trips/plan`

```json
{
  "origin": { "label": "Denver, CO", "lat": 39.7392, "lon": -104.9903 },
  "destination": { "label": "Chicago, IL", "lat": 41.8781, "lon": -87.6298 },
  "departure_local": "2026-12-30T08:00",
  "load_lb": 42000,
  "interval_miles": 25
}
```

`departure_local` is in the **origin's** time zone. The backend finds that zone from the coordinates with `tzfpy` and uses UTC internally. A time skipped when clocks go forward is rejected; a repeated time means the first one.

Response (shortened): the forecasts to download. `params` goes to Open-Meteo unchanged, with the cells as `latitude` and `longitude`.

```json
{
  "weather": {
    "cells": [{ "lat": 39.7, "lon": -105 }, { "lat": 39.7, "lon": -104.9 }],
    "params": {
      "hourly": ["wind_speed_10m", "wind_gusts_10m", "rain", "showers", "snowfall"],
      "wind_speed_unit": "mph",
      "precipitation_unit": "inch",
      "timezone": "UTC",
      "start_hour": "2026-12-30T15:00",
      "end_hour": "2027-01-01T16:00"
    }
  }
}
```

### `POST /api/trips/analyze`

The same trip fields, plus the raw forecast of each cell (shortened). Cells that could not be downloaded are left out.

```json
{
  "forecasts": [{
    "lat": 39.7,
    "lon": -105,
    "hourly_units": { "time": "iso8601", "wind_speed_10m": "mp/h", "wind_gusts_10m": "mp/h", "rain": "inch", "showers": "inch", "snowfall": "inch" },
    "hourly": { "time": ["2026-12-30T15:00"], "wind_speed_10m": [12.1], "wind_gusts_10m": [20.4], "rain": [0], "showers": [0], "snowfall": [null] }
  }]
}
```

Response (shortened, illustrative values):

```json
{
  "recommendation": {
    "status": "RECOMMENDED",
    "route_id": "r2",
    "least_risky_route_id": null,
    "reason": "No Severe or High miles; 25 min longer than the fastest route, which has 40 High miles."
  },
  "routes": [{
    "id": "r2",
    "name": "via Kansas City",
    "rank": 1,
    "distance_miles": 1130.4,
    "duration_s": 65400,
    "geometry": "<encoded polyline>",
    "hourly_positions": [[39.7392, -104.9903], [39.71, -103.95]],
    "summary": {
      "average_risk": 0.3,
      "miles_by_level": { "LOW": 800.4, "MODERATE": 330, "HIGH": 0, "SEVERE": 0, "NO_TRAVEL": 0, "UNKNOWN": 0 }
    },
    "checkpoints": [{
      "mile": 25, "represented_miles": 25, "lat": 39.71, "lon": -104.55,
      "eta_utc": "2026-12-30T15:28:00Z", "timezone": "America/Denver",
      "weather": { "wind_mph": 27.1, "gust_mph": 36.0, "rain_in_hr": 0, "snow_in_hr": 0.1 },
      "risk": { "level": "MODERATE", "cause": "wind", "cause_text": "Wind 27.1 mph" }
    }]
  }],
  "heatmap": {
    "start_utc": "2026-12-30T15:00:00Z",
    "cell_size_deg": 0.25,
    "cells": [{ "lat": 39.75, "lon": -104.5, "levels": [1, 1, 0] }],
    "worst_levels": [1, 1, 0]
  },
  "warnings": []
}
```

`route_id` is set only for `RECOMMENDED`, and `least_risky_route_id` only for `NO_SAFE_ROUTE`. `rank` is `null` for `INCOMPLETE`.

`hourly_positions` has the truck's estimated [lat, lon] at each slider hour, 49 in all. It stays at the destination after arrival.

Each `levels` array has 49 entries, one for each hour from 0 to 48. Entry `h` is the risk at departure + `h` hours, so `start_utc` is the exact departure time (08:20 stays 08:20). It uses the same hour-matching function as checkpoints.

`worst_levels` has the highest level among all cells for each of those hours. It is `null` if any cell is unknown, unless another cell is already No Travel.

**Unknown weather:** missing weather values are `null`, the checkpoint level is `UNKNOWN`, a heatmap entry is `null`, and `miles_by_level` includes `UNKNOWN`. Average risk covers known miles only.

### Other endpoints

- `GET /api/geocode?q=denver`: `{ "results": [{ "label", "lat", "lon" }] }` with up to five US place or address suggestions, duplicates removed. `q` must be 2 to 100 characters
- `GET /api/health`: used by the host for health checks, and by the frontend to wake the server

### Errors

All errors use `{ "error": { "code", "message", "fields" } }`.

| Status | Code | Example |
|---|---|---|
| 400 | `INVALID_INPUT` | Departure in the past, load outside 0–80,000 lb |
| 400 | `INVALID_FORECAST` | Forecasts for other cells or hours, or impossible values |
| 413 | `REQUEST_TOO_LARGE` | Body above 5 MB |
| 422 | `NO_ROUTE` | No road connection |
| 422 | `OUTSIDE_FORECAST` | Trip extends beyond the forecast |
| 404 | `NOT_FOUND` | Unknown address |
| 405 | `METHOD_NOT_ALLOWED` | GET instead of POST |
| 429 | `RATE_LIMITED` | Too many requests; includes `Retry-After` |
| 500 | `SERVER_ERROR` | Unexpected failure; details are only logged |
| 502 | `PROVIDER_ERROR` | Routing or geocoding provider failed |

If routing works but forecasts are missing, `analyze` returns 200 with the routes and status `INCOMPLETE`.

## 10. Frontend

```
App
├── TripForm         origin, destination, departure, load, interval
├── RecommendationBanner   best route and reason, or advice to delay
├── RouteList        three cards: time, distance, risk bar
├── CheckpointTable  the selected route's checkpoints as text
├── MapView
│   ├── HeatmapLayer
│   ├── RouteLayers
│   └── CheckpointLayer   popup: ETA, weather, risk, cause
├── TimeSlider       0-48 h, play/pause, actual date and time
└── Legend
```

**Slider meaning:** hour 0 is departure. The heatmap shows the whole corridor at the chosen hour, while checkpoint colours always show risk at the truck's ETA. The legend explains this, and a truck marker shows the estimated position at that hour.

**Smooth slider:**

- All 49 hours are loaded once as properties on the grid cells, and drawn as 49 map layers, one per hour. Only the chosen hour is visible.
- Moving the slider changes only the opacity of two hours. Changing one layer's colour expression instead looks simpler, but MapLibre then rebuilds the map tiles on every step: 2,884 rebuilds in a 12-second test, against none with opacity.
- Map data is not uploaded again and React does not re-render the page.
- Cells also have an outline that is wider when zoomed out, because a 7-mile cell is almost invisible on a map of the whole country.
- Updates are limited to one per animation frame.
- Checkpoints are a map layer, not individual HTML markers. Each is a coloured dot. Lettered markers appear where they fit, highest risk first, so 278 checkpoints on one route stay readable.
- The map code loads separately from the form, and the panel still works if the map cannot start.

**Why coloured cells:** MapLibre's built-in heatmap layer displays point *density*. Many Low points close together would look dangerous, so the app colours each grid cell by its actual risk.

**Accessibility:** risk is shown with text or an icon as well as colour. The shading has no room for letters, so the timeline names the worst level on the map at the chosen hour, using `worst_levels` from the API. Focus moves to the first form error, to the result and back to the form, the slider works from the keyboard, and the panel becomes a bottom sheet on phones.

## 11. Caching and reliability

| Data | Cache time | Key |
|---|---|---|
| Geocoding | 24 h | Normalised query |
| Routes | 6 h | Rounded coordinates + weight |
| Weather, in the browser | 30 min | Cell + forecast window |

- `analyze` normally reuses the routes that `plan` cached. If the server restarted in between, it finds them again. If the new routes differ, the forecasts no longer match, and the user is asked to try again.
- Django's in-memory cache is enough for one process with threads. `MAX_ENTRIES` is raised to 20,000, because the default of 300 is smaller than one long trip. Routes use a separate cache of 50 entries, because one long trip takes about 3 MB.
- If a request failed or the car fallback was used, routes are cached for only 2 minutes. That is long enough for both steps to use the same routes, without a temporary fault lasting 6 hours. Use Redis if more processes are added.
- The server's external calls have a 10-second timeout and one retry after 1 second for network errors, 429 and 5xx responses.
- Requests are rate-limited per IP to protect API quotas: 6 plans, 6 analyses and 60 geocoding searches a minute. The two steps are counted separately, so a visitor can still compare 6 trips a minute. `analyze` has a limit too, because it can search for routes again.
- Responses are compressed with gzip. Los Angeles to New York at 10 miles is 518 KB of JSON, sent as 186 KB.
- Request bodies are limited to 5 MB with Django's `DATA_UPLOAD_MAX_MEMORY_SIZE`. Browsers do not compress uploads: Denver to Chicago at 25 miles sends 746 KB, and Miami to Seattle at 10 miles about 1.7 MB.
- API keys stay on the server and are never sent to the browser.

## 12. External services

Limits checked in December 2026. Confirm them in the account dashboard before release.

| Service | Base URL | Relevant limits |
|---|---|---|
| Directions | `https://api.heigit.org/openrouteservice/v2/directions` | 2,000/day, 40/min; 6,000 km; alternatives up to 100 km |
| Fallback directions | `https://router.project-osrm.org/route/v1/driving` | Public demo server; light use only |
| Geocoding | `https://api.heigit.org/photon/v1/api` | 3,000 per quota window (response header) |
| Weather | `https://api.open-meteo.com/v1/forecast` | 10,000/day, 5,000/h, 600/min per IP address; non-commercial. Called by the browser |
| Tiles | `https://tiles.openfreemap.org/styles/liberty` | No key |

**Do not use HeiGIT's Pelias geocoder** (`/pelias/v1`). It is deprecated and goes offline on 31 March 2027; Photon replaces it.

**Do not use `api.openrouteservice.org`.** It appears in many tutorials, but its shutdown was scheduled for November 2026.

The map must credit OpenStreetMap (also the source of the hub points), OpenMapTiles, OpenFreeMap, openrouteservice and Open-Meteo.

## 13. Testing

| Area | Key cases |
|---|---|
| Wind | 24.9, 25, 34.5, 35, 44.9, 45, 54.9, 55 mph |
| Load | Exactly 30,000 and 40,000 lb, and 1 lb above each |
| Rain, snow | Every boundary, including exactly 1.00 and 3.0 |
| Checkpoints | Represented miles equal route distance; destination included once |
| ETAs | Uneven speeds; midnight; time-zone and daylight-saving changes |
| Weather | Hour matching; missing values never become Low; every kind of invalid forecast is rejected |
| Download | Batches, one retry, limits, 30-minute cache, cancelling |
| Two steps | Routes are reused, or found again after a restart; the longest trip fits the body limit |
| Ranking | Each tie-break; No Travel loses to Severe; no safe route |
| Routing | Duplicates removed; fewer than three routes |
| API | Success, validation and provider failures, using recorded responses |

Before release, manually test a short trip, a trip over 1,000 miles at 10-mile spacing, a winter trip with snow, and a phone-sized screen.

## 14. Deployment

| Part | Host | Notes |
|---|---|---|
| Frontend | Vercel | Static build from `frontend/vercel.json`; set `VITE_API_URL` |
| Backend | Render | `render.yaml`: Gunicorn, one worker with threads, on the free plan |

`docs/DEPLOYMENT.md` has the exact steps.

**Free plan:** the API sleeps after 15 idle minutes, and the next request takes about a minute while it wakes. Sleeping also clears the in-memory cache. The frontend calls `/api/health` as soon as the page opens, so the server starts waking while the driver fills in the form. It sets no timeout of its own, and after 5 seconds the address search and the analysis both say that the server may be waking up. The paid `0.5c-512mb` plan avoids the wait.

Backend environment variables: `DJANGO_SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `HEIGIT_API_KEY`, `NUM_PROXIES` (proxies in front of the app, so rate limits see the real IP address). Render's own hostname is allowed automatically.

GitHub Actions runs linting, all tests, Django's deployment check, a Gunicorn start and the frontend build on every push.

## 15. Assumptions and limitations

- Trips within the contiguous US only, because the brief uses US units and detour hubs cover that area. The check is a simple box, so places just across the border can pass it.
- Heatmap hour 0 is departure time.
- Forecasts support a decision but do not replace official road closures or warnings.
- Risk covers only wind, rain and snow. Ice, fog and road condition are not included.
- Street-address search is weaker than city search, because Photon only knows addresses that are in OpenStreetMap.
- User accounts, saved trips, hours-of-service planning and live rerouting are out of scope.
