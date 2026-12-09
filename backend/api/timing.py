"""Stage timings, reported in a Server-Timing response header.

Views wrap each stage in `stage(request, "name")`; the middleware adds the
total and writes the header, e.g. `tomtom;dur=4321.0, checkpoints;dur=120.4,
total;dur=4500.2`. Browsers show it in their network panel.
"""
from __future__ import annotations

import time
from contextlib import contextmanager


def _http_request(request):
    return getattr(request, "_request", request)


@contextmanager
def stage(request, name: str):
    start = time.perf_counter()
    try:
        yield
    finally:
        timings = getattr(_http_request(request), "timings", None)
        if timings is not None:
            timings.append((name, (time.perf_counter() - start) * 1000))


class ServerTimingMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start = time.perf_counter()
        request.timings = []
        response = self.get_response(request)
        total = (time.perf_counter() - start) * 1000
        parts = [f"{name};dur={ms:.1f}" for name, ms in request.timings]
        parts.append(f"total;dur={total:.1f}")
        response["Server-Timing"] = ", ".join(parts)
        response["Timing-Allow-Origin"] = "*"
        return response
