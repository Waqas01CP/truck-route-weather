"""The heatmap call: the combined risk level, with the load rule, on 0.5 degree
cells along the routes, for each hour from the current UTC hour to 48 hours
later.

The level at hour T uses the wind at T and the rain, showers and snowfall of
the hour ending at T, scored with the same rules as checkpoints. Levels come
back as one string per hour, one character per cell: "0" to "4" for Low to
No Travel, "-" for a cell whose weather is still loading (see `state`), and
"?" for an hour the weather service had no value for.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

from risk.bands import assess_conditions
from risk.forecast import RATE_DECIMALS

from . import clock, weather
from .assessment import LEVEL_LABELS, _iso
from .timing import stage

CELL_DEG = 0.5
HOURS = 49  # 0 to 48 hours ahead
SAMPLE_DEG = 0.1  # route lines are sampled at least this often when finding cells
LOADING, NO_VALUE = "-", "?"


def cell_of(lat: float, lon: float) -> tuple[int, int]:
    return (math.floor(lat / CELL_DEG), math.floor(lon / CELL_DEG))


def centre(cell: tuple[int, int]) -> tuple[float, float]:
    return ((cell[0] + 0.5) * CELL_DEG, (cell[1] + 0.5) * CELL_DEG)


def corridor_cells(lines: list) -> list[tuple[int, int]]:
    """Cells any route line passes through, in order along the routes."""
    seen: dict = {}
    for line in lines:
        for (lat0, lon0), (lat1, lon1) in zip(line, line[1:] or line):
            steps = max(1, math.ceil(max(abs(lat1 - lat0), abs(lon1 - lon0)) / SAMPLE_DEG))
            for k in range(steps + 1):
                f = k / steps
                seen.setdefault(cell_of(lat0 + f * (lat1 - lat0), lon0 + f * (lon1 - lon0)), None)
    return list(seen)


def _levels(series: weather.Series, load_lb: float) -> str:
    out = []
    for k in range(HOURS):
        values = (series.wind[k], series.rain[k], series.showers[k], series.snow[k])
        if any(v is None for v in values):
            out.append(NO_VALUE)
            continue
        wind, rain, showers, snow = values
        level = assess_conditions(wind, round(rain + showers, RATE_DECIMALS), snow, load_lb).overall
        out.append(str(int(level)))
    return "".join(out)


def build(request, lines: list, load_lb: float, held: dict, reserve: int = 0) -> dict:
    """`held` is {"start": iso hour, "cells": {"i,j": levels}} from an earlier answer;
    `reserve` is how many checkpoint locations still need weather (they come first)."""
    now = clock.now_utc()
    start = now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=HOURS - 1)
    with stage(request, "cells"):
        cells = corridor_cells(lines)
        known = held.get("cells", {}) if held.get("start") == _iso(start) else {}
        per_cell: dict = {}
        needs = []
        for cell in cells:
            key = f"{cell[0]},{cell[1]}"
            if key in known:
                per_cell[cell] = known[key]
            else:
                needs.append(weather.Need(centre(cell), start, end))
    with stage(request, "openmeteo"):
        fetched = weather.fetch(needs, reserve=reserve)
    with stage(request, "levels"):
        for cell in cells:
            if cell not in per_cell and centre(cell) in fetched.series:
                per_cell[cell] = _levels(fetched.series[centre(cell)].window(start, end), load_lb)
        loading = "-" * HOURS
        columns = [per_cell.get(cell, loading) for cell in cells]
        levels = ["".join(col[k] for col in columns) for k in range(HOURS)]

    loaded = sum(1 for cell in cells if cell in per_cell)
    body = {
        "levels_legend": LEVEL_LABELS,
        "cell_deg": CELL_DEG,
        "cells": [[round(c[0], 2), round(c[1], 2)] for c in map(centre, cells)],
        "start": _iso(start),
        "hours": [_iso(start + timedelta(hours=k)) for k in range(HOURS)],
        "levels": levels,
        "loaded": loaded,
        "total": len(cells),
        "weather_calls": fetched.calls,
    }
    missing_values = sum(col.count(NO_VALUE) for col in per_cell.values())
    if fetched.failed:
        body.update(state="failed", message=f"{fetched.error} Part of the heatmap is not available; try again.")
    elif fetched.pending:
        body.update(state="pending", retry_at=_iso(fetched.retry_at),
                    message=f"Weather for {len(fetched.pending)} more area"
                            f"{'s' if len(fetched.pending) != 1 else ''} loads after {_iso(fetched.retry_at)}.")
    else:
        body["state"] = "complete"
    if missing_values:
        body["notice"] = {"code": "weather_missing",
                          "message": f"The weather service had no value for {missing_values} cell-hours, "
                                     f"shown as '{NO_VALUE}'."}
    if body["state"] != "complete":
        body["held"] = {"start": _iso(start),
                        "cells": {f"{c[0]},{c[1]}": per_cell[c] for c in cells if c in per_cell}}
    return body
