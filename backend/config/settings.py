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
# Optional. Without it, the free weather service is used.
OPEN_METEO_API_KEY = os.environ.get("OPEN_METEO_API_KEY", "").strip()

# These libraries log full URLs at lower levels, and Open-Meteo takes its key in the URL.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "loggers": {"httpx": {"level": "WARNING"}, "httpcore": {"level": "WARNING"}},
}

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

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "UNAUTHENTICATED_USER": None,
    "EXCEPTION_HANDLER": "trips.api.errors.handle_exception",
    # Per IP address. One analysis makes up to six routing requests, and the key allows 40 a
    # minute for all users together.
    "DEFAULT_THROTTLE_RATES": {"analyze": "6/min", "geocode": "60/min"},
    # How many proxies the host puts in front of the app. Needed to find the real IP address.
    "NUM_PROXIES": int(os.environ.get("NUM_PROXIES") or 0),
}

USE_TZ = True
TIME_ZONE = "UTC"
