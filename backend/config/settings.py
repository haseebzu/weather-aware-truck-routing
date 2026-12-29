import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_list(name: str, default: str = "") -> list[str]:
    return [item.strip() for item in (os.environ.get(name) or default).split(",") if item.strip()]


# Nothing in this app is signed (no sessions or accounts), so a random key per process is safe.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY") or get_random_secret_key()
DEBUG = os.environ.get("DEBUG", "").lower() == "true"
ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1")
if render_hostname := os.environ.get("RENDER_EXTERNAL_HOSTNAME"):
    ALLOWED_HOSTS.append(render_hostname)
CORS_ALLOWED_ORIGINS = env_list("CORS_ALLOWED_ORIGINS", "http://localhost:5173")

HEIGIT_API_KEY = os.environ.get("HEIGIT_API_KEY", "")

INSTALLED_APPS = ["corsheaders", "rest_framework", "trips"]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # A long trip is over 500 KB of JSON, which compresses well.
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
]
SILENCED_SYSTEM_CHECKS = [
    "security.W002",  # clickjacking: the API returns only JSON, so there is no page to frame
    "security.W003",  # CSRF: there are no cookies or sessions to misuse
    "security.W004",  # HSTS: browsers never open the API as a page
    "security.W008",  # HTTPS redirect: the host does it before the request reaches Django
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# There is no database: each analysis is computed from the request and cached.
DATABASES = {}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        # The default of 300 is smaller than the weather cells of one long trip.
        "OPTIONS": {"MAX_ENTRIES": 20_000},
    },
    # Routes are far larger than other entries, so keep fewer of them.
    "routes": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "routes",
        "OPTIONS": {"MAX_ENTRIES": 50},
    },
}

# The browser sends the forecasts: about 1.7 MB for Miami to Seattle. Slower trips need more hours
# and could reach Django's default limit of 2.5 MB.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5_000_000

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "trips.api.errors.handle_exception",
    # Per IP address. One trip uses one "plan" and one "analyze". Planning makes up to six routing
    # requests, and the key allows 40 a minute for all users together. Analysing normally finds
    # the routes in the cache, but needs the same limit because it can search again.
    "DEFAULT_THROTTLE_RATES": {"plan": "6/min", "analyze": "6/min", "geocode": "60/min"},
    # How many proxies the host puts in front of the app. Needed to find the real IP address.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES") or 0),
}

USE_TZ = True
TIME_ZONE = "UTC"
