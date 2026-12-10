"""The routes call: truck routes, a thinned line for drawing, and checkpoints with
arrival times for every spacing.

The full TomTom geometry is used for distances and checkpoints and never
leaves the server. When TomTom returns fewer than three routes, one extra
request with routeType=eco is made, and its route is kept only if it is
distinct from the routes already found.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from rest_framework import status

from risk.geometry import (METERS_PER_MILE, ProgressEntry, RouteDataError, checkpoint_distances_m,
                           cumulative_distances_m, travel_time_at)

from . import clock, tomtom
from .errors import ApiError
from .geo import overlap_share, simplify
from .timing import stage

# Empty weight of the five-axle tractor-semitrailer (3-S2, dry van): FHWA,
# Comprehensive Truck Size and Weight Limits Study, Modal Shift Comparative
# Analysis Technical Report, Table 4 "Assumed Tare Weights of Control and
# Scenario Vehicles". TomTom's vehicleWeight is the whole vehicle's weight;
# the risk rules use the load alone.
EMPTY_TRACTOR_TRAILER_LB = 30_800
KG_PER_LB = 0.45359237

SPACINGS_MI = (10, 25, 50)
WANTED_ROUTES = 3
DRAW_TOLERANCE_M = 50.0
# A candidate route is distinct when at most this share of its length lies
# within OVERLAP_WITHIN_M of the routes already found. TomTom's own
# alternatives overlapped their earlier routes by at most 0.857 (48 measured).
DISTINCT_MAX_OVERLAP = 0.90
OVERLAP_WITHIN_M = 100.0
DEPARTURE_GRACE = timedelta(minutes=5)


def vehicle_weight_kg(load_lb: float) -> int:
    return round((load_lb + EMPTY_TRACTOR_TRAILER_LB) * KG_PER_LB)


@dataclass
class ParsedRoute:
    source: str
    points: list
    progress: list
    summary: dict


def _parse(payload: dict, first_source: str) -> list[ParsedRoute]:
    parsed = []
    for i, route in enumerate(payload.get("routes", [])):
        points = [(p["latitude"], p["longitude"]) for leg in route["legs"] for p in leg["points"]]
        progress = [ProgressEntry(p["pointIndex"], p["distanceInMeters"], p["travelTimeInSeconds"])
                    for p in route.get("progress", [])]
        source = first_source if i == 0 else "alternative"
        parsed.append(ParsedRoute(source, points, progress, route["summary"]))
    if not parsed:
        raise ApiError("No truck route was found between these places.", code="no_route",
                       status_code=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return parsed


def _departure(summary: dict) -> datetime:
    return datetime.fromisoformat(summary["departureTime"])


def checkpoints_all_spacings(points, progress) -> dict:
    """Checkpoints for every spacing, as risk.geometry.build_checkpoints places them,
    with the route's cumulative distances computed once instead of once per spacing.

    Returns {spacing: [(lat, lon, mile, miles_counted, travel_time_s), ...]}.
    """
    cumulative = cumulative_distances_m(points, progress)
    last = len(points) - 1
    out = {}
    for spacing in SPACINGS_MI:
        items, previous = [], 0.0
        for d in checkpoint_distances_m(cumulative[-1], spacing):
            i = bisect_right(cumulative, d) - 1
            if i >= last:
                lat, lon = points[-1]
            else:
                span = cumulative[i + 1] - cumulative[i]
                f = 0.0 if span == 0 else (d - cumulative[i]) / span
                (lat0, lon0), (lat1, lon1) = points[i], points[i + 1]
                lat, lon = lat0 + f * (lat1 - lat0), lon0 + f * (lon1 - lon0)
            items.append((lat, lon, d / METERS_PER_MILE, (d - previous) / METERS_PER_MILE,
                          travel_time_at(d, progress)))
            previous = d
        out[spacing] = items
    return out


def _route_json(index: int, route: ParsedRoute, departure_utc: datetime) -> dict:
    checkpoints = {}
    for spacing, items in checkpoints_all_spacings(route.points, route.progress).items():
        checkpoints[str(spacing)] = [{
            "lat": round(lat, 5),
            "lon": round(lon, 5),
            "mile": round(mile, 6),
            "miles": round(miles, 6),
            "t": round(t, 3),
            "eta": (departure_utc + timedelta(seconds=t)).isoformat(timespec="seconds").replace("+00:00", "Z"),
        } for lat, lon, mile, miles, t in items]
    s = route.summary
    return {
        "id": f"r{index}",
        "source": route.source,
        "distance_mi": round(s["lengthInMeters"] / METERS_PER_MILE, 3),
        "travel_time_s": s["travelTimeInSeconds"],
        "traffic_delay_s": s.get("trafficDelayInSeconds", 0),
        "arrival": s["arrivalTime"],
        "line": [[round(lat, 5), round(lon, 5)] for lat, lon in simplify(route.points, DRAW_TOLERANCE_M)],
        "checkpoints": checkpoints,
    }


def weather_plan(routes_json: list) -> dict:
    """How many weather locations the risk and heatmap calls will need. When both
    fit one minute's allowance together the client calls them at once;
    otherwise the heatmap waits for the risk call, which comes first."""
    from .heatmap import corridor_cells
    from .weather import ALLOWANCE_PER_MINUTE
    checkpoints = {(c["lat"], c["lon"]) for r in routes_json for cps in r["checkpoints"].values() for c in cps}
    cells = len(corridor_cells([r["line"] for r in routes_json]))
    return {
        "checkpoint_locations": len(checkpoints),
        "heatmap_cells": cells,
        "allowance_per_minute": ALLOWANCE_PER_MINUTE,
        "heatmap_after_risk": len(checkpoints) + cells > ALLOWANCE_PER_MINUTE,
    }


def build_routes(request, origin, destination, depart_local: datetime, load_lb: float) -> dict:
    weight = vehicle_weight_kg(load_lb)
    with stage(request, "tomtom"):
        payload = tomtom.calculate_route(origin, destination, depart_local, weight)
    with stage(request, "parse"):
        routes = _parse(payload, "primary")

    departure = _departure(routes[0].summary)
    departure_utc = departure.astimezone(timezone.utc)
    if departure_utc < clock.now_utc() - DEPARTURE_GRACE:
        raise ApiError("The departure time is in the past at the origin.", code="departure_in_past")

    if len(routes) < WANTED_ROUTES:
        try:
            with stage(request, "tomtom_eco"):
                eco_payload = tomtom.calculate_route(origin, destination, depart_local, weight,
                                                     route_type="eco", max_alternatives=0)
            with stage(request, "distinct"):
                candidate = _parse(eco_payload, "eco")[0]
                share = overlap_share(candidate.points, [r.points for r in routes], OVERLAP_WITHIN_M)
            if share <= DISTINCT_MAX_OVERLAP:
                routes.append(candidate)
        except ApiError:
            pass  # the routes already found still stand

    notices = []
    if len(routes) < WANTED_ROUTES:
        notices.append({
            "code": "fewer_routes",
            "message": f"Only {len(routes)} distinct truck route{'s' if len(routes) != 1 else ''} "
                       "found for this trip.",
        })

    try:
        with stage(request, "checkpoints"):
            body = [_route_json(i, r, departure_utc) for i, r in enumerate(routes)]
    except RouteDataError:
        raise ApiError("The routing service returned a route that could not be read.",
                       code="provider_error", status_code=status.HTTP_502_BAD_GATEWAY) from None

    offset = departure.utcoffset()
    return {
        "weather_plan": weather_plan(body),
        "departure": {
            "local": departure.isoformat(timespec="seconds"),
            "utc": departure_utc.isoformat(timespec="seconds").replace("+00:00", "Z"),
            "utc_offset_minutes": int(offset.total_seconds() // 60),
        },
        "vehicle_weight_kg": weight,
        "spacings_mi": list(SPACINGS_MI),
        "routes": body,
        "notices": notices,
    }
