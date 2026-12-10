"""Checkpoint placement along a route and travel time at each checkpoint.

Input is the routing provider's polyline and its progress entries: sparse
points along the polyline carrying cumulative distance and travel time from
the origin. The first entry is the origin (0 m, 0 s) and the last is the
destination.

Distances along the polyline use the haversine formula on a sphere of the
mean Earth radius. Between two progress entries they are then scaled so that
each entry sits exactly at the provider's own distance, so checkpoint miles
agree with the route length the provider reports.

Checkpoints sit at the origin, every N miles, and the destination. Each
counts the miles nearest to it: half the gap back to the previous checkpoint
and half the gap forward to the next (the origin and the destination count
their one half gap). The counted miles add up to the route length. Weather
is known only at the checkpoints, so miles at a level are estimates at the
spacing's resolution; a finer spacing resolves more.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from typing import Iterable, Sequence

EARTH_RADIUS_M = 6_371_008.8  # mean Earth radius (IUGG)
METERS_PER_MILE = 1609.344

# A spacing checkpoint closer than this to the destination is dropped, so the
# destination is not repeated when the route length is a multiple of N.
SAME_POINT_TOLERANCE_M = 1.0

Point = tuple[float, float]  # (latitude, longitude) in degrees


class RouteDataError(ValueError):
    """The route geometry or its progress entries are not usable."""


@dataclass(frozen=True)
class ProgressEntry:
    point_index: int
    distance_m: float
    travel_time_s: float


@dataclass(frozen=True)
class Checkpoint:
    index: int  # 0 is the origin
    lat: float
    lon: float
    mile: float  # distance from the origin
    miles_counted: float  # miles nearest this checkpoint (half of each neighbouring gap)
    travel_time_s: float  # from departure

    @property
    def is_origin(self) -> bool:
        return self.index == 0


def haversine_m(a: Point, b: Point) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


def _validate(points: Sequence[Point], progress: Sequence[ProgressEntry]) -> None:
    if len(points) < 2:
        raise RouteDataError("a route needs at least two points")
    if len(progress) < 2:
        raise RouteDataError("progress needs at least the origin and the destination")
    first, last = progress[0], progress[-1]
    if (first.point_index, first.distance_m, first.travel_time_s) != (0, 0, 0):
        raise RouteDataError("the first progress entry must be the origin at 0 m and 0 s")
    if last.point_index != len(points) - 1:
        raise RouteDataError("the last progress entry must be the destination")
    if last.distance_m <= 0:
        raise RouteDataError("the route has no length")
    for a, b in zip(progress, progress[1:]):
        if not (b.point_index > a.point_index and b.distance_m >= a.distance_m
                and b.travel_time_s >= a.travel_time_s):
            raise RouteDataError("progress entries must increase along the route")


def cumulative_distances_m(points: Sequence[Point],
                           progress: Sequence[ProgressEntry]) -> list[float]:
    """Distance from the origin to each point, matching the provider at each progress entry."""
    _validate(points, progress)
    raw = [0.0]
    for a, b in zip(points, points[1:]):
        raw.append(raw[-1] + haversine_m(a, b))
    out = [0.0] * len(points)
    for start, end in zip(progress, progress[1:]):
        i0, i1 = start.point_index, end.point_index
        raw_span = raw[i1] - raw[i0]
        span = end.distance_m - start.distance_m
        for i in range(i0, i1 + 1):
            if raw_span > 0:
                fraction = (raw[i] - raw[i0]) / raw_span
            else:
                fraction = (i - i0) / (i1 - i0)
            out[i] = start.distance_m + fraction * span
        out[i1] = end.distance_m
    return out


def travel_time_at(distance_m: float, progress: Sequence[ProgressEntry]) -> float:
    """Travel time from the origin, interpolated linearly by distance between progress entries."""
    distances = [p.distance_m for p in progress]
    if not 0 <= distance_m <= distances[-1]:
        raise RouteDataError(f"distance {distance_m} m is outside the route")
    k = bisect_left(distances, distance_m)
    if distances[k] == distance_m:
        return progress[k].travel_time_s
    before, after = progress[k - 1], progress[k]
    fraction = (distance_m - before.distance_m) / (after.distance_m - before.distance_m)
    return before.travel_time_s + fraction * (after.travel_time_s - before.travel_time_s)


def _position_at(distance_m: float, points: Sequence[Point], cumulative: Sequence[float]) -> Point:
    i = bisect_right(cumulative, distance_m) - 1
    if i >= len(points) - 1:
        return points[-1]
    span = cumulative[i + 1] - cumulative[i]
    fraction = 0.0 if span == 0 else (distance_m - cumulative[i]) / span
    (lat0, lon0), (lat1, lon1) = points[i], points[i + 1]
    return (lat0 + fraction * (lat1 - lat0), lon0 + fraction * (lon1 - lon0))


def checkpoint_distances_m(route_length_m: float, spacing_mi: float) -> list[float]:
    """Origin, every spacing_mi along the route, and the destination."""
    if spacing_mi <= 0:
        raise ValueError("spacing must be positive")
    if route_length_m <= 0:
        raise RouteDataError("the route has no length")
    step = spacing_mi * METERS_PER_MILE
    out = [0.0]
    k = 1
    while k * step < route_length_m - SAME_POINT_TOLERANCE_M:
        out.append(k * step)
        k += 1
    out.append(route_length_m)
    return out


def build_checkpoints_by_spacing(points: Sequence[Point], progress: Sequence[ProgressEntry],
                                 spacings: Iterable[float]) -> dict:
    """Checkpoints for each spacing, {spacing: [Checkpoint, ...]}, with the
    route's distances computed once for all of them."""
    cumulative = cumulative_distances_m(points, progress)
    out = {}
    for spacing in spacings:
        distances = checkpoint_distances_m(cumulative[-1], spacing)
        last = len(distances) - 1
        checkpoints = []
        for index, d in enumerate(distances):
            back = (d - distances[index - 1]) / 2 if index > 0 else 0.0
            forward = (distances[index + 1] - d) / 2 if index < last else 0.0
            lat, lon = _position_at(d, points, cumulative)
            checkpoints.append(Checkpoint(
                index=index,
                lat=lat,
                lon=lon,
                mile=d / METERS_PER_MILE,
                miles_counted=(back + forward) / METERS_PER_MILE,
                travel_time_s=travel_time_at(d, progress),
            ))
        out[spacing] = checkpoints
    return out


def build_checkpoints(points: Sequence[Point], progress: Sequence[ProgressEntry],
                      spacing_mi: float) -> list[Checkpoint]:
    return build_checkpoints_by_spacing(points, progress, [spacing_mi])[spacing_mi]
