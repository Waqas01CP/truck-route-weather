"""Hourly forecasts from Open-Meteo, fetched in priority order within its
per-minute allowance.

Open-Meteo charges one call per location in a request and allows a fixed
number of calls per address per window; every response reports
X-RateLimit-Remaining and X-RateLimit-Reset. `fetch` sends the most
important locations first: one batch to learn the allowance, then as many
further batches, concurrently, as the allowance covers. Locations it cannot
fetch now are returned as pending with the reset time, never dropped.

Open-Meteo also limits calls per hour, day and month; its headers report only
the minute. A refusal's `reason` text names the limit: a minute refusal is
pending until the reset; an hourly, daily or monthly one fails with that
cause and the earliest time it may clear, and this process stops calling
until then.

Requests use GET only, stay under the URL length at which Open-Meteo answers
414, ask for the scored variables in mph and inches, in UTC, and only for the
hours needed. An in-process cache keyed by exact location avoids paying twice
for the same forecast within a few minutes.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

from risk.forecast import HourlyForecast

from . import clock

BASE_URL = "https://api.open-meteo.com/v1/forecast"
VARIABLES = ("wind_speed_10m", "rain", "showers", "snowfall")
# GET answered 414 between 7,863 and 8,547 URL characters (measured); stay well below.
MAX_URL_CHARS = 7_000
FORECAST_DAYS = 16  # the forecast reaches 16 days from the start of today (UTC)
TIMEOUT_S = 30
CACHE_SECONDS = 600
WORKERS = 4
DEFAULT_WINDOW_S = 60
# Open-Meteo's free allowance per address per minute (its terms; X-RateLimit-Limit 600.0 measured).
ALLOWANCE_PER_MINUTE = 600
# While the allowance is unknown (a fresh server process), the first request is
# kept small so it cannot spend much of an allowance that others may be using.
FIRST_BATCH = 100
HOUR = timedelta(hours=1)

Location = tuple[float, float]


@dataclass
class Need:
    """A location and the inclusive range of UTC hours its scoring needs."""
    location: Location
    first: datetime
    last: datetime


@dataclass
class Series:
    """Hourly values for one location from `start` (a UTC hour), one per hour."""
    start: datetime
    wind: list
    rain: list
    showers: list
    snow: list

    @property
    def end(self) -> datetime:
        return self.start + (len(self.wind) - 1) * HOUR

    def covers(self, first: datetime, last: datetime) -> bool:
        return self.start <= first and last <= self.end

    def window(self, first: datetime, last: datetime) -> "Series":
        i = int((first - self.start) / HOUR)
        j = int((last - self.start) / HOUR) + 1
        return Series(first, self.wind[i:j], self.rain[i:j], self.showers[i:j], self.snow[i:j])

    def forecast(self) -> HourlyForecast:
        times = [self.start + k * HOUR for k in range(len(self.wind))]
        return HourlyForecast(times=times, wind_mph=self.wind, rain_in=self.rain,
                              showers_in=self.showers, snowfall_in=self.snow)


@dataclass
class FetchResult:
    series: dict = field(default_factory=dict)  # Location -> Series
    pending: list = field(default_factory=list)  # Locations not fetched yet
    retry_at: Optional[datetime] = None  # when the allowance resets
    failed: list = field(default_factory=list)  # Locations whose request failed
    error: Optional[str] = None  # why they failed, for the user
    cause: Optional[str] = None  # "allowance_hour", "allowance_day" or "allowance_month" when that is why
    retry_after: Optional[datetime] = None  # with `cause`: the earliest time it may clear
    calls: int = 0  # locations charged by Open-Meteo in this fetch


class _RateLimited(Exception):
    def __init__(self, reset_at: datetime, period: str = "minute"):
        self.reset_at = reset_at
        self.period = period


PERIOD_WORDS = (("month", ("monthly", "month")), ("day", ("daily", "tomorrow", " day")),
                ("hour", ("hourly", "hour")), ("minute", ("minutely", "minute")))


def refusal_period(reason: str) -> str:
    """Which limit a refusal names: minute, hour, day or month. A reason that
    names none is taken as the minute limit, the only one the headers report."""
    text = f" {reason.lower()}"
    for period, words in PERIOD_WORDS:
        if any(w in text for w in words):
            return period
    return "minute"


def clears_at(period: str, now: datetime) -> datetime:
    """The earliest time a refused hourly, daily or monthly allowance may clear
    (the start of the next UTC hour, day or month)."""
    now = now.astimezone(timezone.utc)
    if period == "hour":
        return now.replace(minute=0, second=0, microsecond=0) + HOUR
    if period == "day":
        return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return (first + timedelta(days=32)).replace(day=1)


def blocked_message(period: str, until: datetime) -> str:
    word = {"hour": "hourly", "day": "daily", "month": "monthly"}[period]
    return (f"The weather service's {word} allowance for this server is used up, so weather cannot "
            f"load now. It may clear after {until:%H:%M} UTC on {until:%a %d %b}; try again then.")


class _Failed(Exception):
    pass


def horizon(now: datetime) -> tuple[datetime, datetime]:
    """First and last hour the forecast can provide."""
    start = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=FORECAST_DAYS) - HOUR


# --- allowance known to this process, shared by concurrent requests ---------

_state_lock = threading.Lock()
_allowance = {"remaining": None, "reset_at": None}
_blocked = {"period": None, "until": None}  # an hourly, daily or monthly refusal


def _known_allowance(now: datetime) -> tuple[Optional[float], Optional[datetime]]:
    with _state_lock:
        reset_at = _allowance["reset_at"]
        if reset_at is None or reset_at <= now:
            return None, None
        return _allowance["remaining"], reset_at


def _record_allowance(remaining: Optional[float], reset_at: Optional[datetime]) -> None:
    with _state_lock:
        if reset_at is None:
            return
        current = _allowance["reset_at"]
        if current is None or reset_at > current:
            _allowance.update(remaining=remaining, reset_at=reset_at)
        elif reset_at == current and remaining is not None:
            known = _allowance["remaining"]
            _allowance["remaining"] = remaining if known is None else min(known, remaining)


def _known_block(now: datetime) -> tuple[Optional[str], Optional[datetime]]:
    with _state_lock:
        until = _blocked["until"]
        if until is None or until <= now:
            return None, None
        return _blocked["period"], until


def _record_block(period: str, until: datetime) -> None:
    with _state_lock:
        if _blocked["until"] is None or until > _blocked["until"]:
            _blocked.update(period=period, until=until)


def reset_state() -> None:
    """Forget the cache, the known allowance and any block (tests)."""
    with _state_lock:
        _allowance.update(remaining=None, reset_at=None)
        _blocked.update(period=None, until=None)
    with _cache_lock:
        _cache.clear()


# --- cache by exact location -------------------------------------------------

_cache_lock = threading.Lock()
_cache: dict = {}  # Location -> (stored monotonic seconds, Series)


def _cached(need: Need) -> Optional[Series]:
    with _cache_lock:
        entry = _cache.get(need.location)
        if entry and time.monotonic() - entry[0] < CACHE_SECONDS and entry[1].covers(need.first, need.last):
            return entry[1]
    return None


def _store(location: Location, series: Series) -> None:
    with _cache_lock:
        _cache[location] = (time.monotonic(), series)


# --- requests ------------------------------------------------------------------

def _fmt(lat: float, lon: float) -> tuple[str, str]:
    return (f"{lat:.5f}".rstrip("0").rstrip("."), f"{lon:.5f}".rstrip("0").rstrip("."))


def build_url(needs: Sequence[Need]) -> str:
    first = min(n.first for n in needs)
    last = max(n.last for n in needs)
    coords = [_fmt(*n.location) for n in needs]
    params = urllib.parse.urlencode({
        "latitude": ",".join(c[0] for c in coords),
        "longitude": ",".join(c[1] for c in coords),
        "hourly": ",".join(VARIABLES),
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "GMT",
        "start_hour": first.strftime("%Y-%m-%dT%H:%M"),
        "end_hour": last.strftime("%Y-%m-%dT%H:%M"),
    }, safe=",:")
    return f"{BASE_URL}?{params}"


def batches(needs: Sequence[Need]) -> list[list[Need]]:
    """Consecutive groups, in order, each with a URL under MAX_URL_CHARS."""
    out, current = [], []
    for need in needs:
        if current and len(build_url(current + [need])) > MAX_URL_CHARS:
            out.append(current)
            current = []
        current.append(need)
    if current:
        out.append(current)
    return out


def _fetch(url: str) -> tuple[int, dict, bytes]:
    """One GET. Returns status, headers and body for any HTTP answer."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()


def _header(headers: dict, name: str) -> Optional[float]:
    for key, value in headers.items():
        if key.lower() == name.lower():
            try:
                return float(value)
            except (TypeError, ValueError):
                return None
    return None


def _reset_at(headers: dict, now: datetime) -> datetime:
    reset = _header(headers, "X-RateLimit-Reset")
    if reset is not None:
        return datetime.fromtimestamp(reset, timezone.utc)
    window = _header(headers, "X-RateLimit-Window") or DEFAULT_WINDOW_S
    return now + timedelta(seconds=window)


def _request(batch: Sequence[Need]) -> tuple[dict, Optional[float], Optional[datetime], int]:
    """Fetch one batch. Returns ({location: Series}, remaining, reset_at, cost)."""
    url = build_url(batch)
    for attempt in (1, 2):
        try:
            status, headers, body = _fetch(url)
            break
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            if attempt == 2:
                raise _Failed("The weather service could not be reached.") from None
    now = clock.now_utc()
    remaining = _header(headers, "X-RateLimit-Remaining")
    if status == 429 or (status != 200 and b"limit" in body.lower()):
        try:
            reason = str(json.loads(body).get("reason") or "")
        except (ValueError, AttributeError):
            reason = body.decode("utf-8", "replace")[:300]
        period = refusal_period(reason)
        raise _RateLimited(_reset_at(headers, now) if period == "minute" else clears_at(period, now), period)
    if status != 200:
        raise _Failed(f"The weather service returned an error ({status}).")
    try:
        payload = json.loads(body)
    except ValueError:
        raise _Failed("The weather service returned an unreadable answer.") from None
    items = payload if isinstance(payload, list) else [payload]
    if len(items) != len(batch):
        raise _Failed("The weather service returned a different number of locations than asked.")
    out = {}
    for need, item in zip(batch, items):
        hourly = item.get("hourly") or {}
        times = hourly.get("time") or []
        if not times:
            raise _Failed("The weather service returned no hours for a location.")
        start = datetime.fromisoformat(times[0]).replace(tzinfo=timezone.utc)
        series = Series(start, *(list(hourly.get(v) or [None] * len(times)) for v in VARIABLES))
        if not all(len(s) == len(times) for s in (series.wind, series.rain, series.showers, series.snow)):
            raise _Failed("The weather service returned uneven hourly series.")
        out[need.location] = series
    cost = int(_header(headers, "X-RateLimit-Cost") or len(batch))
    return out, remaining, _reset_at(headers, now) if remaining is not None else None, cost


def fetch(needs: Sequence[Need], reserve: int = 0) -> FetchResult:
    """Fetch forecasts for `needs`, most important first (the order given).

    `reserve` locations of the allowance are left for more important work
    elsewhere (the heatmap leaves room for checkpoints not yet fetched): only
    what remains above it is spent, and while the allowance is unknown a single
    location is fetched to learn it.

    Every location ends in exactly one of: result.series (fetched or cached),
    result.pending (allowance used up; retry at result.retry_at) or
    result.failed (the request failed, or an hourly, daily or monthly allowance
    is used up; result.error says why, and result.cause and result.retry_after
    name the allowance and when it may clear).
    """
    result = FetchResult()
    todo = []
    for need in needs:
        hit = _cached(need)
        if hit is not None:
            result.series[need.location] = hit
        else:
            todo.append(need)
    now = clock.now_utc()
    period, until = _known_block(now)
    if period is not None and todo:
        _blocked_result(result, period, until)
        result.failed.extend(n.location for n in todo)
        return result
    groups = batches(todo)
    remaining, reset_at = _known_allowance(now)
    retry_at = None

    i = 0
    while i < len(groups):
        if remaining is not None and remaining - reserve < 1:
            retry_at = reset_at or now + timedelta(seconds=DEFAULT_WINDOW_S)
            break
        if remaining is None:  # allowance unknown: one small batch to learn it
            first = 1 if reserve else FIRST_BATCH
            if len(groups[i]) > first:
                groups[i:i + 1] = [groups[i][:first], groups[i][first:]]
            take = [groups[i]]
        else:
            take, budget = [], int(remaining) - reserve
            while i + len(take) < len(groups) and budget > 0:
                k = i + len(take)
                if len(groups[k]) > budget:  # split so the batch fits what is left
                    groups[k:k + 1] = [groups[k][:budget], groups[k][budget:]]
                take.append(groups[k])
                budget -= len(groups[k])
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(take))) as pool:
            futures = [pool.submit(_request, group) for group in take]
        limited = False
        for group, future in zip(take, futures):
            try:
                series_map, left, reset, cost = future.result()
            except _RateLimited as exc:
                limited = True
                if exc.period != "minute":
                    _record_block(exc.period, exc.reset_at)
                    _blocked_result(result, exc.period, exc.reset_at)
                    result.failed.extend(n.location for n in group)
                    continue
                retry_at = exc.reset_at if retry_at is None else max(retry_at, exc.reset_at)
                _record_allowance(0.0, exc.reset_at)
                result.pending.extend(n.location for n in group)
                continue
            except _Failed as exc:
                result.failed.extend(n.location for n in group)
                result.error = str(exc)
                continue
            for location, series in series_map.items():
                result.series[location] = series
                _store(location, series)
            result.calls += cost
            if left is not None:
                # Concurrent answers each report what was left after them; the
                # smallest is the closest to the truth.
                remaining = left if remaining is None or reset != reset_at else min(remaining, left)
                reset_at = reset
                _record_allowance(left, reset)
        i += len(take)
        if limited or result.failed:
            break
    for group in groups[i:]:
        # Not attempted: after a failure the service is failing; otherwise the
        # allowance ran out and they wait for the reset.
        (result.failed if result.failed else result.pending).extend(n.location for n in group)
    if result.pending and retry_at is None:
        retry_at = reset_at or now + timedelta(seconds=DEFAULT_WINDOW_S)
    result.retry_at = retry_at if result.pending else None
    return result


def _blocked_result(result: FetchResult, period: str, until: datetime) -> None:
    result.error = blocked_message(period, until)
    result.cause = f"allowance_{period}"
    result.retry_after = until
