# Weather-Aware Truck Routing

Compares up to three truck routes by the weather the driver will meet at each point, **at the time they reach it**, and recommends the safest practical one.

**Live app:** not deployed yet. The API runs on a free server that sleeps after 15 idle minutes, so the first request can take about a minute.

![A storm trip from Sacramento to Salt Lake City. The app recommends a longer route that avoids heavy snow.](docs/images/recommendation.jpg)

| Checkpoint details | On a phone |
|---|---|
| ![A checkpoint popup showing arrival time, wind, rain, snow and a High risk caused by snow.](docs/images/checkpoint.jpg) | ![The same trip on a phone, with the map above the results.](docs/images/phone.jpg) |

## What it does

1. The driver enters an origin, destination, departure time, load weight and how often to check the weather: every 10, 25 or 50 miles.
2. The API finds up to three different truck routes and estimates when the truck reaches each checkpoint.
3. The browser downloads the forecasts for those routes. The API reads the one for each checkpoint at that hour and gives it a risk level: Low, Moderate, High, Severe or No Travel.
4. It ranks the routes and explains its choice. If every route has No Travel miles, it recommends delaying instead.
5. The map shows the routes and checkpoints, with a weather heatmap that a slider or play button moves through 48 hours.

## Run it locally

You need **Python 3.13 or later** (`python --version`), **Node.js 22.22.2 or later in version 22, or 24.15 or later** (`node --version`), and a free **HeiGIT API key** from [account.heigit.org](https://account.heigit.org). The other services work without a key.

After cloning the repository, open two terminals in its folder.

### 1. Backend

Windows (PowerShell):

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
```

macOS or Linux:

```bash
cd backend
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
cp .env.example .env
```

Open `backend/.env` and put your key after `HEIGIT_API_KEY=`. Leave the other values empty. Then start the API:

```powershell
.venv\Scripts\python manage.py runserver
```

On macOS or Linux use `.venv/bin/python manage.py runserver`.

Open <http://localhost:8000/api/health>. It should show `{"status":"ok"}`.

### 2. Frontend

In the second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>, choose **Fill in an example: Denver to Chicago**, then **Compare routes**.

### Tests and checks

| In `backend/`, with `.venv\Scripts\python -m` or `.venv/bin/python -m` before each | In `frontend/` |
|---|---|
| `pytest` | `npm test` |
| `ruff check .` | `npm run lint` |
| `ruff format --check .` | `npm run format:check` |
| | `npm run build` |

The tests never use the network. To check the real services and your key, run `scripts/check_apis.py` with the same Python from `backend/`.

## Environment variables

An empty value uses the default. Real values belong in `backend/.env` or the host's dashboard, never in Git.

| Backend | Purpose | Default |
|---|---|---|
| `HEIGIT_API_KEY` | Truck routing and address search. **Required** | none |
| `DJANGO_SECRET_KEY` | Django's signing key. This app signs nothing | random at each start |
| `DEBUG` | `true` shows detailed error pages. Never use it in production | `false` |
| `ALLOWED_HOSTS` | Host names the API answers to, separated by commas | `localhost,127.0.0.1`, plus Render's own host name |
| `CORS_ALLOWED_ORIGINS` | Frontend addresses that may call the API | `http://localhost:5173` |
| `NUM_PROXIES` | Proxies in front of the app, so rate limits see the real visitor | `0` |

| Frontend | Purpose | Default |
|---|---|---|
| `VITE_API_URL` | The API's address, without a slash at the end. Read when the site is **built** | `http://localhost:8000` |

## How the decision is made

A checkpoint's risk is the **highest** of its wind, rain and snow levels. A value on a boundary takes the higher level.

| | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | < 25 | 25 to < 35 | 35 to < 45 | 45 to < 55 | ≥ 55 |
| Rain (in/hr) | < 0.10 | 0.10 to < 0.25 | 0.25 to < 0.50 | 0.50 to 1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5 to < 1.0 | 1.0 to < 2.0 | 2.0 to 3.0 | > 3.0 |

Heavy loads raise the wind level: 45 to < 55 mph with more than 30,000 lb is No Travel, and 35 to < 45 mph with more than 40,000 lb is Severe.

Routes are then ranked by fewest No Travel miles, fewest Severe miles, fewest High miles, lowest average risk and shortest time. A later rule only matters if the earlier ones tie.

## Key decisions

- **All risk logic is pure Python** in [`backend/trips/domain/`](backend/trips/domain). It uses no network, clock or Django, so every rule and boundary is tested directly. React only displays results.
- **No Travel comes first in the ranking.** This is an addition to the brief, whose order starts at Severe. Without it, a route with 60 mph winds could win for having no Severe miles.
- **Missing weather is "unknown", never Low.** If any route has unknown miles, the app shows what it has and makes no recommendation.
- **Three routes on long trips need detours.** The routing service only offers alternatives up to 100 km, so the app also tries routes through interstate hubs and rejects those that are too slow, too similar or double back.
- **One weather download serves everything.** Checkpoints and heatmap share the same grid cells, so they always agree and the slider needs no network requests.
- **The browser downloads the forecasts.** Open-Meteo's free limit is per IP address, and other apps on Render's shared address used it up. Each driver's browser has its own limit instead. It only passes the raw values on: Django checks them strictly and makes every decision. Someone could send false forecasts, but would only falsify their own result, because nothing is stored or shared.
- **The heatmap changes opacity, not data.** All 49 hours are loaded as map layers and only one is visible. On Los Angeles to New York this held 60 frames a second in a desktop browser, with no map tiles rebuilt.
- **No database.** Each analysis is computed from the request and cached in memory.

[ARCHITECTURE.md](ARCHITECTURE.md) has the full design, API and reasoning.

## Assumptions and limitations

- Trips must be inside the contiguous United States and within the forecast, about 16 days from today. The API needs weather for 48 hours after departure or until arrival, whichever is later.
- Arrival times assume continuous driving. Rest breaks and hours-of-service limits are not modelled.
- Only wind, rain and snow count. Gusts are shown but not scored. Ice, fog, road conditions and closures are not included, so drivers must still check official warnings.
- The truck is assumed to weigh 35,000 lb empty when checking road weight limits.
- Weather is read from cells about 7 miles across, and larger on very long trips. Neighbouring checkpoints can share a cell.
- The free weather service allows 600 locations a minute. Two coast-to-coast trips within a minute can exceed it, and the app then says so and reports the missing weather as unknown. The limit applies to the driver's internet connection, so people on one office network share it.
- Open-Meteo sees the driver's IP address and the places along the routes, because the browser contacts it directly.
- If truck routing is down, the app uses car routes and says clearly that they are not truck-specific.
- Address search works better for cities than for street addresses.
- The cache and rate limits live in one process, so they are cleared when the free server sleeps. Running several processes would need Redis.

## Deployment

The API runs on Render's free plan ([render.yaml](render.yaml)) and the frontend on Vercel ([frontend/vercel.json](frontend/vercel.json)). [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) has the exact steps.

GitHub Actions ([ci.yml](.github/workflows/ci.yml)) runs linting, all tests, Django's deployment check, a Gunicorn start and the frontend build on every push.

## Data sources

- Truck routing: [openrouteservice](https://openrouteservice.org) by HeiGIT. Fallback routing: [OSRM](https://project-osrm.org)
- Address search: [Photon](https://photon.komoot.io), hosted by HeiGIT
- Weather: [Open-Meteo](https://open-meteo.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Its free service is for non-commercial use
- Map tiles: [OpenFreeMap](https://openfreemap.org) and [OpenMapTiles](https://openmaptiles.org)
- Map, routing, address and hub data: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), under the ODbL
