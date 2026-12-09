"""TomTom Routing and Search calls.

Each call parses the response once. A connection that fails before any
response (for example a TLS handshake reset) is retried once; HTTP errors are
never retried. Error messages never contain the request URL, which carries
the API key.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from django.conf import settings
from rest_framework import status

from .errors import ApiError

BASE_URL = "https://api.tomtom.com"
TIMEOUT_S = 45


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
        return response.read()


def _get_json(url: str, service: str) -> dict:
    for attempt in (1, 2):
        try:
            return json.loads(_fetch(url))
        except urllib.error.HTTPError as exc:
            raise _http_error(exc, service) from None
        except (urllib.error.URLError, ConnectionError) as exc:
            if attempt == 2 or isinstance(getattr(exc, "reason", None), TimeoutError):
                raise ApiError(f"The {service} service could not be reached. Please try again.",
                               code="provider_unreachable",
                               status_code=status.HTTP_502_BAD_GATEWAY) from None
        except TimeoutError:
            raise ApiError(f"The {service} service took too long to answer. Please try again.",
                           code="provider_timeout", status_code=status.HTTP_504_GATEWAY_TIMEOUT) from None
    raise AssertionError("unreachable")


def _http_error(exc: urllib.error.HTTPError, service: str) -> ApiError:
    if exc.code == 429:
        return ApiError(f"The {service} service is busy. Please try again in a minute.",
                        code="provider_busy", status_code=status.HTTP_503_SERVICE_UNAVAILABLE)
    if exc.code == 400 and service == "routing":
        return ApiError("No truck route was found between these places.", code="no_route",
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return ApiError(f"The {service} service returned an error ({exc.code}).", code="provider_error",
                    status_code=status.HTTP_502_BAD_GATEWAY)


def _key() -> str:
    if not settings.TOMTOM_API_KEY:
        raise ApiError("The server is missing its routing key.", code="not_configured",
                       status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return settings.TOMTOM_API_KEY


def calculate_route(origin: tuple[float, float], destination: tuple[float, float],
                    depart_local: datetime, vehicle_weight_kg: int, route_type: str = "fastest",
                    max_alternatives: int = 2) -> dict:
    """Truck routes with progress entries. `depart_local` has no zone: TomTom reads it
    in the origin's time zone and returns times with that zone's offset."""
    params = [
        ("key", _key()),
        ("travelMode", "truck"),
        ("vehicleCommercial", "true"),
        ("vehicleWeight", str(vehicle_weight_kg)),
        ("departAt", depart_local.strftime("%Y-%m-%dT%H:%M:%S")),
        ("routeType", route_type),
        ("traffic", "true"),
        ("maxAlternatives", str(max_alternatives)),
        ("extendedRouteRepresentation", "distance"),
        ("extendedRouteRepresentation", "travelTime"),
    ]
    locations = f"{origin[0]},{origin[1]}:{destination[0]},{destination[1]}"
    url = f"{BASE_URL}/routing/1/calculateRoute/{locations}/json?{urllib.parse.urlencode(params)}"
    return _get_json(url, "routing")


def search_places(query: str, limit: int) -> dict:
    """Fuzzy search in predictive (type-ahead) mode, US only, over places, addresses
    and streets; cross streets and businesses are not searched."""
    params = urllib.parse.urlencode({"key": _key(), "typeahead": "true", "countrySet": "US",
                                     "limit": str(limit), "idxSet": "Geo,PAD,Addr,Str"})
    url = f"{BASE_URL}/search/2/search/{urllib.parse.quote(query, safe='')}.json?{params}"
    return _get_json(url, "place search")
