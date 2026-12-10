"""Input checks for the risk and heatmap calls.

Written as plain functions rather than nested serializers because a long trip
sends about 1,500 checkpoints; every failure still raises a ValidationError
naming the field, which the API returns as an `invalid_input` error.

Checkpoints and lines must carry the routes call's signatures, and weather or
heatmap cells sent back for a retry the signature that came with them (see
signing.py), so the weather allowance is spent only on plans this server
made. Sizes are capped at about twice the largest real plan measured (a
5,083-mile route: 509 checkpoints at 10 miles, a 4,074-point line), and every
location must lie in the region of the US and the roads between its states.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from rest_framework.exceptions import ValidationError

from . import signing, weather
from .geo import in_us_region

SPACING_KEYS = ("10", "25", "50")
MAX_ROUTES = 3
MAX_CHECKPOINTS = 1_000  # per route and spacing: 10-mile spacing on a 9,990-mile route
MAX_LINE_POINTS = 10_000
MAX_HELD = 5_000  # weather items sent back: every checkpoint location of three such routes
MAX_HELD_CELLS = 2_000
MAX_HELD_HOURS = 24 * (weather.FORECAST_DAYS + 1)
LEVEL_CHARS = set("01234-?")


def _fail(field: str, message: str):
    raise ValidationError({field: [message]})


def _number(value, field: str, low=None, high=None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        _fail(field, "Must be a number.")
    if (low is not None and value < low) or (high is not None and value > high):
        _fail(field, f"Must be between {low} and {high}.")
    return float(value)


def _list(value, field: str, low: int, high: int) -> list:
    if not isinstance(value, list) or not low <= len(value) <= high:
        _fail(field, f"Must be a list of {low} to {high} items.")
    return value


def load(data: dict) -> float:
    value = data.get("load_lb")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        _fail("load_lb", "The load weight must be a positive number of pounds.")
    return float(value)


def _utc(value, field: str) -> datetime:
    if not isinstance(value, str):
        _fail(field, "Must be an ISO 8601 time with a zone, for example 2026-12-11T14:00:00Z.")
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(field, "Must be an ISO 8601 time with a zone, for example 2026-12-11T14:00:00Z.")
    if moment.tzinfo is None:
        _fail(field, "Must carry a time zone.")
    return moment.astimezone(timezone.utc)


def _in_region(lat: float, lon: float, field: str) -> None:
    if not in_us_region(lat, lon):
        _fail(field, "Must lie in the United States or on a road between its states.")


def _checkpoint(c, field: str) -> dict:
    if not isinstance(c, dict):
        _fail(field, "Each checkpoint must be an object.")
    _in_region(_number(c.get("lat"), f"{field}.lat", -90, 90), _number(c.get("lon"), f"{field}.lon", -180, 180), field)
    return {
        "lat": _number(c.get("lat"), f"{field}.lat", -90, 90),
        "lon": _number(c.get("lon"), f"{field}.lon", -180, 180),
        "mile": _number(c.get("mile"), f"{field}.mile", 0, 1e6),
        "miles": _number(c.get("miles"), f"{field}.miles", 0, 1e6),
        "t": _number(c.get("t"), f"{field}.t", 0, 1e7),
    }


def _held_weather(items) -> dict:
    if items is None:
        return {}
    out = {}
    for n, item in enumerate(_list(items, "weather", 0, MAX_HELD)):
        field = f"weather[{n}]"
        if not isinstance(item, dict):
            _fail(field, "Must be an object.")
        start = _utc(item.get("start"), f"{field}.start")
        if start != start.replace(minute=0, second=0, microsecond=0):
            _fail(f"{field}.start", "Must be on the hour.")
        arrays = []
        for name in ("wind", "rain", "showers", "snow"):
            values = _list(item.get(name), f"{field}.{name}", 1, MAX_HELD_HOURS)
            for v in values:
                if v is not None:
                    _number(v, f"{field}.{name}", 0, 1e4)
            arrays.append(values)
        if len({len(a) for a in arrays}) != 1:
            _fail(field, "The hourly arrays must have the same length.")
        loc = (_number(item.get("lat"), f"{field}.lat", -90, 90), _number(item.get("lon"), f"{field}.lon", -180, 180))
        _in_region(*loc, field)
        out[loc] = weather.Series(start, *arrays)
    return out


def risk_request(data) -> dict:
    if not isinstance(data, dict):
        _fail("non_field_errors", "The request must be a JSON object.")
    spacing = data.get("selected_spacing")
    if spacing not in (10, 25, 50):
        _fail("selected_spacing", "Must be 10, 25 or 50.")
    routes, ids = [], set()
    for n, route in enumerate(_list(data.get("routes"), "routes", 1, MAX_ROUTES)):
        field = f"routes[{n}]"
        if not isinstance(route, dict):
            _fail(field, "Must be an object.")
        rid = route.get("id")
        if not isinstance(rid, str) or not 1 <= len(rid) <= 16 or rid in ids:
            _fail(f"{field}.id", "Must be a unique id of 1 to 16 characters.")
        ids.add(rid)
        cps = route.get("checkpoints")
        if not isinstance(cps, dict) or set(cps) != set(SPACING_KEYS):
            _fail(f"{field}.checkpoints", "Must hold the checkpoints for 10, 25 and 50 miles.")
        routes.append({"id": rid, "checkpoints": {
            int(key): [_checkpoint(c, f"{field}.checkpoints.{key}[{i}]")
                       for i, c in enumerate(_list(cps[key], f"{field}.checkpoints.{key}", 2, MAX_CHECKPOINTS))]
            for key in SPACING_KEYS}})
    out = {"routes": routes, "departure": _utc(data.get("departure_utc"), "departure_utc"), "load_lb": load(data),
           "selected": spacing, "held": _held_weather(data.get("weather"))}
    # Signatures last, so a malformed request is told which field is wrong.
    signing.verify("checkpoints", signing.checkpoints_value(routes), data.get("signature"))
    if data.get("weather") is not None:
        signing.verify("weather", data["weather"], data.get("weather_signature"))
    return out


def heatmap_request(data) -> dict:
    if not isinstance(data, dict):
        _fail("non_field_errors", "The request must be a JSON object.")
    lines = []
    for n, line in enumerate(_list(data.get("lines"), "lines", 1, MAX_ROUTES)):
        field = f"lines[{n}]"
        points = []
        for p in _list(line, field, 2, MAX_LINE_POINTS):
            if not isinstance(p, list) or len(p) != 2:
                _fail(field, "Each point must be [lat, lon].")
            point = (_number(p[0], field, -90, 90), _number(p[1], field, -180, 180))
            _in_region(*point, field)
            points.append(point)
        lines.append(points)
    held = data.get("held") or {}
    if not isinstance(held, dict):
        _fail("held", "Must be an object.")
    cells = held.get("cells") or {}
    if not isinstance(cells, dict) or len(cells) > MAX_HELD_CELLS:
        _fail("held.cells", "Must be an object of cell levels.")
    for levels in cells.values():
        if not isinstance(levels, str) or len(levels) != 49 or not set(levels) <= LEVEL_CHARS:
            _fail("held.cells", "Each cell must hold 49 level characters.")
    reserve = data.get("reserve", 0)
    if isinstance(reserve, bool) or not isinstance(reserve, int) or not 0 <= reserve <= 100_000:
        _fail("reserve", "Must be a whole number of locations, 0 or more.")
    out = {"lines": lines, "load_lb": load(data), "reserve": reserve,
           "departure": _utc(data.get("departure_utc"), "departure_utc"),
           "held": {"start": held.get("start"), "cells": cells}}
    signing.verify("lines", data["lines"], data.get("signature"))
    if held:
        signing.verify("held", held, data.get("held_signature"))
    return out

