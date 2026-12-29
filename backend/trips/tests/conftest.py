import json
from pathlib import Path

import httpx
import pytest
from django.core.cache import caches

from trips.providers import http

FIXTURES = Path(__file__).parent / "fixtures"


def recorded(name: str):
    """Load a real API response that was saved to disk."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeApi:
    """Answers HTTP requests in tests and remembers them. `respond` decides each answer."""

    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.respond = self._refuse

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.respond(request)

    @staticmethod
    def _refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unexpected network request in a test: {request.url}")


@pytest.fixture(autouse=True)
def api(monkeypatch, settings) -> FakeApi:
    """Replace the network in every test, skip the retry delay and start with empty caches."""
    fake = FakeApi()
    monkeypatch.setattr(http, "client", httpx.Client(transport=httpx.MockTransport(fake)))
    monkeypatch.setattr(http, "RETRY_DELAY_S", 0)
    settings.HEIGIT_API_KEY = "test-key"
    settings.OPEN_METEO_API_KEY = ""
    for cache in caches.all(initialized_only=False):
        cache.clear()
    return fake
