"""Input checks for the risk and heatmap calls.

Written as plain functions rather than nested serializers because a long trip
sends about 1,500 checkpoints; every failure still raises a ValidationError
naming the field, which the API returns as an `invalid_input` error.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from rest_framework.exceptions import ValidationError

from . import weather

SPACING_KEYS = ("10", "25", "50")
MAX_ROUTES = 3
MAX_CHECKPOINTS = 1500  # per route and spacing: 10-mile spacing on a 15,000-mile route
MAX_LINE_POINTS = 20_000
MAX_HELD = 10_000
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


def _checkpoint(c, field: str) -> dict:
    if not isinstance(c, dict):
        _fail(field, "Each checkpoint must be an object.")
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
    departure = _utc(data.get("departure_utc"), "departure_utc")
    return {"routes": routes, "departure": departure, "load_lb": load(data), "selected": spacing,
            "held": _held_weather(data.get("weather"))}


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
            points.append((_number(p[0], field, -90, 90), _number(p[1], field, -180, 180)))
        lines.append(points)
    held = data.get("held") or {}
    if not isinstance(held, dict):
        _fail("held", "Must be an object.")
    cells = held.get("cells") or {}
    if not isinstance(cells, dict) or len(cells) > MAX_HELD:
        _fail("held.cells", "Must be an object of cell levels.")
    for key, levels in cells.items():
        if not isinstance(levels, str) or len(levels) != 49 or not set(levels) <= LEVEL_CHARS:
            _fail("held.cells", "Each cell must hold 49 level characters.")
    reserve = data.get("reserve", 0)
    if isinstance(reserve, bool) or not isinstance(reserve, int) or not 0 <= reserve <= 100_000:
        _fail("reserve", "Must be a whole number of locations, 0 or more.")
    return {"lines": lines, "load_lb": load(data), "reserve": reserve,
            "held": {"start": held.get("start"), "cells": cells}}

