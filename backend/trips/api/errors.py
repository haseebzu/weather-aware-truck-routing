"""Turn every failure into {"error": {"code", "message", "fields"}}."""

import logging

from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from rest_framework import exceptions
from rest_framework.response import Response

from trips.providers.http import NoRouteError, ProviderError
from trips.providers.open_meteo import InvalidForecastError
from trips.services.planner import InvalidDepartureError, OutsideForecastError

logger = logging.getLogger(__name__)

INVALID_INPUT = "Some of the trip details are not valid."


def handle_exception(error: Exception, context: dict) -> Response | None:
    if isinstance(error, exceptions.ValidationError):
        return _response(400, "INVALID_INPUT", INVALID_INPUT, _flatten(error.detail))
    if isinstance(error, InvalidDepartureError):
        return _response(400, "INVALID_INPUT", INVALID_INPUT, {"departure_local": str(error)})
    if isinstance(error, NoRouteError):
        return _response(422, "NO_ROUTE", "No truck route connects these places.")
    if isinstance(error, OutsideForecastError):
        return _response(422, "OUTSIDE_FORECAST", str(error))
    if isinstance(error, InvalidForecastError):
        logger.warning("Forecasts rejected: %s", error)
        message = "The downloaded weather does not match this trip. Please try again."
        return _response(400, "INVALID_FORECAST", message)
    if isinstance(error, ProviderError):
        logger.error("Provider failed: %s", error)
        message = "An external service is not responding. Please try again in a minute."
        return _response(502, "PROVIDER_ERROR", message)
    if isinstance(error, exceptions.Throttled):
        response = _response(
            429, "RATE_LIMITED", f"Too many requests. Try again in {error.wait or 60:.0f} seconds."
        )
        response["Retry-After"] = f"{error.wait or 60:.0f}"
        return response
    if isinstance(error, RequestDataTooBig):
        return _response(413, "REQUEST_TOO_LARGE", "The request is too large.")
    if isinstance(error, exceptions.ParseError):
        return _response(400, "INVALID_INPUT", "The request is not valid JSON.")
    if isinstance(error, exceptions.APIException):
        return _response(error.status_code, error.default_code.upper(), str(error.detail))
    return None  # a bug: Django logs it and calls server_error below


def not_found(request, exception=None) -> JsonResponse:
    return JsonResponse(_body("NOT_FOUND", "This address does not exist."), status=404)


def server_error(request) -> JsonResponse:
    return JsonResponse(_body("SERVER_ERROR", "Something went wrong on our side."), status=500)


def _response(status: int, code: str, message: str, fields: dict | None = None) -> Response:
    return Response(_body(code, message, fields), status=status)


def _body(code: str, message: str, fields: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "fields": fields or {}}}


def _flatten(detail, prefix: str = "") -> dict[str, str]:
    """Turn nested errors into one message per field, such as {"origin.lat": "..."}."""
    if not isinstance(detail, dict):
        return {prefix: str(detail[0])}
    fields = {}
    for name, value in detail.items():
        # Errors about a whole object belong to the object itself.
        path = prefix if name == "non_field_errors" else f"{prefix}.{name}".lstrip(".")
        fields |= _flatten(value, path or "request")
    return fields
