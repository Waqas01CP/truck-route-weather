"""Geometry helpers for the API: US bounds, line thinning and route overlap.

Distances use a sinusoidal projection centred on each route (x scaled by the
cosine of each point's latitude). Its error over a single route is a few
percent at most, which is enough for a drawing tolerance and an overlap test;
checkpoint distances use the haversine formula in the risk package instead.
"""
from __future__ import annotations

import math
from typing import Sequence

Point = tuple[float, float]

_M_PER_DEG = 6_371_008.8 * math.pi / 180

# Simplified US outlines as (lat, lon) rings. Land borders with Canada and
# Mexico follow the border to within a few kilometres; coastlines are pushed
# offshore, since no route starts at sea. Places within a few kilometres of a
# land border can be misjudged; the place search is limited to the US anyway.
CONTIGUOUS_US = (
    # Canada, west to east
    (48.30, -124.90), (48.22, -123.20), (48.55, -123.20), (48.80, -123.00), (49.00, -123.06),
    (49.00, -95.15), (49.38, -95.15), (49.30, -94.80), (48.70, -94.60), (48.60, -93.40),
    (48.25, -92.00), (48.02, -89.57), (47.40, -87.20), (46.51, -84.60), (46.505, -84.20),
    (46.00, -83.50), (45.30, -82.50), (43.00, -82.42), (42.55, -82.55), (42.30, -83.10),
    (41.95, -83.12), (41.68, -82.45), (42.30, -81.00), (42.60, -79.80), (42.90, -78.91),
    (43.05, -79.02), (43.09, -79.066), (43.26, -79.06), (43.62, -78.70), (43.60, -77.00),
    (44.10, -76.40), (44.35, -75.95), (44.72, -75.45), (44.99, -74.90), (45.00, -74.70),
    (45.01, -71.50), (45.25, -71.05), (45.90, -70.30), (46.40, -70.00),
    (47.45, -69.22), (47.35, -68.30), (47.06, -67.79), (45.60, -67.43), (45.15, -67.30),
    (44.95, -67.00), (44.80, -66.95),
    # Atlantic and Gulf coasts, offshore
    (44.30, -67.50), (43.00, -69.80), (41.20, -69.70), (40.30, -73.50), (38.50, -74.60),
    (35.00, -75.20), (32.00, -80.50), (29.00, -80.60), (25.50, -79.90), (24.30, -80.60),
    (24.40, -82.00), (25.50, -81.60), (28.00, -83.20), (29.50, -85.60), (30.00, -88.00),
    (28.80, -89.00), (29.20, -91.50), (29.40, -94.50), (27.50, -97.00), (25.96, -97.10),
    # Mexico, east to west
    (25.885, -97.50), (26.09, -98.27), (26.38, -99.00), (27.50, -99.50), (28.70, -100.50), (29.35, -100.95),
    (29.75, -101.40), (29.80, -102.40), (29.15, -103.00), (28.98, -103.30), (29.50, -104.40),
    (30.60, -104.95), (31.72, -106.40), (31.75, -106.50), (31.78, -106.53), (31.78, -108.21), (31.33, -108.21),
    (31.33, -111.07), (32.50, -114.80), (32.72, -114.72), (32.54, -117.12),
    # Pacific coast, offshore
    (32.50, -117.40), (34.00, -120.60), (36.00, -122.00), (38.00, -123.20), (40.40, -124.60),
    (43.00, -124.80), (46.30, -124.40), (48.40, -124.90),
)
ALASKA_MAINLAND = ((51.0, -180.0), (71.6, -180.0), (71.6, -141.0), (51.0, -141.0))
ALASKA_PANHANDLE = (
    (60.30, -141.00), (59.80, -139.00), (59.60, -136.40), (59.62, -135.15), (58.90, -133.40),
    (58.40, -133.40), (57.00, -132.00), (56.30, -131.00), (55.90, -130.00), (54.70, -130.60),
    (54.60, -133.00), (56.00, -135.00), (58.00, -137.50), (59.50, -141.00),
)
HAWAII = ((18.8, -160.4), (22.4, -160.4), (22.4, -154.7), (18.8, -154.7))
US_OUTLINES = (CONTIGUOUS_US, ALASKA_MAINLAND, ALASKA_PANHANDLE, HAWAII)


def _inside(lat: float, lon: float, ring) -> bool:
    inside = False
    for (lat1, lon1), (lat2, lon2) in zip(ring, ring[1:] + ring[:1]):
        if (lat1 > lat) != (lat2 > lat):
            crossing = lon1 + (lat - lat1) / (lat2 - lat1) * (lon2 - lon1)
            if lon < crossing:
                inside = not inside
    return inside


def in_us(lat: float, lon: float) -> bool:
    return any(_inside(lat, lon, ring) for ring in US_OUTLINES)


def _projector(points: Sequence[Point]):
    lon0 = sum(p[1] for p in points) / len(points)

    def project(p: Point) -> tuple[float, float]:
        return ((p[1] - lon0) * math.cos(math.radians(p[0])) * _M_PER_DEG, p[0] * _M_PER_DEG)

    return project


def _segment_distance(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def simplify(points: Sequence[Point], tolerance_m: float) -> list[Point]:
    """Douglas-Peucker thinning: no dropped point lies farther than tolerance_m from the result.

    Distances are to the chord as a segment (not an infinite line), so a hairpin
    that doubles back is kept. Written as a flat loop over squared distances
    because it runs on every route of every request.
    """
    n = len(points)
    if n < 3:
        return list(points)
    lon0 = sum(p[1] for p in points) / n
    xs = [(lon - lon0) * math.cos(math.radians(lat)) * _M_PER_DEG for lat, lon in points]
    ys = [lat * _M_PER_DEG for lat, _ in points]
    keep = bytearray(n)
    keep[0] = keep[-1] = 1
    tol2 = tolerance_m * tolerance_m
    stack = [(0, n - 1)]
    while stack:
        first, last = stack.pop()
        ax, ay, bx, by = xs[first], ys[first], xs[last], ys[last]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        worst, worst_i = tol2, -1
        for i in range(first + 1, last):
            ex, ey = xs[i] - ax, ys[i] - ay
            t = (ex * dx + ey * dy) / length2 if length2 else 0.0
            if t <= 0.0:
                d2 = ex * ex + ey * ey
            elif t >= 1.0:
                fx, fy = xs[i] - bx, ys[i] - by
                d2 = fx * fx + fy * fy
            else:
                cx, cy = ex - t * dx, ey - t * dy
                d2 = cx * cx + cy * cy
            if d2 > worst:
                worst, worst_i = d2, i
        if worst_i >= 0:
            keep[worst_i] = 1
            stack.append((first, worst_i))
            stack.append((worst_i, last))
    return [p for p, k in zip(points, keep) if k]


_CELL_DEG = 0.01  # about 1.1 km north-south; overlap thresholds stay well below it


def overlap_share(candidate: Sequence[Point], others: Sequence[Sequence[Point]], within_m: float) -> float:
    """Share of the candidate's length lying within `within_m` of any other route.

    Each candidate segment counts by its midpoint. Used to decide whether an
    extra route is distinct from the routes already found.
    """
    if within_m >= _CELL_DEG * _M_PER_DEG * 0.5:
        raise ValueError("within_m is too large for the lookup grid")
    project = _projector(candidate)
    cells: dict = {}
    for line in others:
        for a, b in zip(line, line[1:]):
            seg = (project(a), project(b))
            # Index every cell the segment's bounding box covers: a long straight
            # segment passes through cells that hold neither of its ends.
            (i0, j0), (i1, j1) = _cell(a), _cell(b)
            for i in range(min(i0, i1), max(i0, i1) + 1):
                for j in range(min(j0, j1), max(j0, j1) + 1):
                    cells.setdefault((i, j), []).append(seg)
    total = near = 0.0
    for a, b in zip(candidate, candidate[1:]):
        pa, pb = project(a), project(b)
        length = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
        total += length
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        pm = project(mid)
        ci, cj = _cell(mid)
        found = False
        for di in (-1, 0, 1):
            for dj in (-2, -1, 0, 1, 2):
                for sa, sb in cells.get((ci + di, cj + dj), ()):
                    if _segment_distance(pm, sa, sb) <= within_m:
                        found = True
                        break
                if found:
                    break
            if found:
                break
        if found:
            near += length
    return near / total if total else 1.0


def _cell(p: Point) -> tuple[int, int]:
    return (math.floor(p[0] / _CELL_DEG), math.floor(p[1] / _CELL_DEG))


# The region that holds the US states and the roads between them (including
# the Canadian roads between the lower 48 and Alaska, and through southern
# Ontario). Locations issued by the routes call are checked against it as well
# as signed; the stricter in_us outline would refuse such through routes.
REGION_LAT = (18.0, 72.0)
REGION_LON = (-170.0, -64.0)


def in_us_region(lat: float, lon: float) -> bool:
    return REGION_LAT[0] <= lat <= REGION_LAT[1] and REGION_LON[0] <= lon <= REGION_LON[1]
