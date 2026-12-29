"""Shared HTTP behaviour for every external API: timeout, one retry and clear errors."""

import logging
import time

import httpx

logger = logging.getLogger(__name__)

TIMEOUT_S = 10
RETRY_DELAY_S = 1

# What reading a response with an unexpected shape can raise.
MALFORMED_RESPONSE = (AttributeError, KeyError, IndexError, TypeError, ValueError)

client = httpx.Client(
    timeout=TIMEOUT_S,
    headers={"User-Agent": "weather-aware-truck-routing"},
)


class ProviderError(Exception):
    """An external API failed or returned something unexpected."""


class NoRouteError(Exception):
    """The routing API works, but no road connects the places."""


def request(provider: str, method: str, url: str, **kwargs) -> httpx.Response:
    """Send a request, retrying once on a network error, 429 or 5xx.

    Other 4xx responses are returned, because their meaning depends on the API.
    """
    try:
        return _send(provider, method, url, **kwargs)
    except ProviderError as error:
        logger.warning("%s, retrying", error)
        time.sleep(RETRY_DELAY_S)
        return _send(provider, method, url, **kwargs)


def _send(provider: str, method: str, url: str, **kwargs) -> httpx.Response:
    try:
        response = client.request(method, url, **kwargs)
    except httpx.HTTPError as error:
        raise ProviderError(f"{provider} request failed: {type(error).__name__}") from error
    if response.status_code == 429 or response.status_code >= 500:
        raise ProviderError(describe_failure(provider, response))
    return response


def describe_failure(provider: str, response: httpx.Response) -> str:
    """Name the status and, if the body has one, the reason. Safe to log."""
    message = f"{provider} returned {response.status_code}"
    try:
        reason = response.json()["reason"]
    except MALFORMED_RESPONSE:
        return message
    # The text comes from outside: keep it on one short line, without a key it might repeat.
    reason = " ".join(str(reason).split())
    if key := response.request.url.params.get("apikey"):
        reason = reason.replace(key, "[key]")
    return f"{message}: {reason[:200]}"
