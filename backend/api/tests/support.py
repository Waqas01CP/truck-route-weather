"""Fixtures and a fake HTTP layer for API tests. No test makes a network call."""
import io
import json
import urllib.error
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def fixture_bytes(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def fixture(name: str) -> dict:
    return json.loads(fixture_bytes(name))


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "error", {}, io.BytesIO(b"{}"))


class FakeTomTom:
    """Stands in for api.tomtom._fetch. `responses` are bytes or exceptions, used in order."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.urls = []

    def __call__(self, url):
        self.urls.append(url)
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response

    def params(self, i=0) -> dict:
        query = urllib.parse.urlsplit(self.urls[i]).query
        return {k: v if len(v) > 1 else v[0] for k, v in urllib.parse.parse_qs(query).items()}

    def patch(self):
        return mock.patch("api.tomtom._fetch", self)


def fixed_now(*args):
    return mock.patch("api.clock.now_utc", return_value=datetime(*args, tzinfo=timezone.utc))


def calm(lat, lon, hour):
    """Default fake weather: (wind mph, rain, showers, snowfall inches)."""
    return (5.0, 0.0, 0.0, 0.0)


class FakeOpenMeteo:
    """Stands in for api.weather._fetch, answering in Open-Meteo's recorded shape.

    It reads the coordinates and hours from the URL, takes values from
    `weather(lat, lon, hour)`, charges one call per location against
    `allowance` per window and returns the X-RateLimit headers Open-Meteo sends.
    `refuse` answers every request with 429; `fail_status` with that status;
    `nulls` makes every value None. Each request's location count is recorded.
    """

    def __init__(self, weather=calm, allowance=600.0, reset_epoch=1796900000, refuse=False,
                 fail_status=None, nulls=False):
        self.weather, self.left, self.reset = weather, allowance, reset_epoch
        self.refuse, self.fail_status, self.nulls = refuse, fail_status, nulls
        self.requests = []
        self.urls = []

    def headers(self, cost):
        return {"X-RateLimit-Cost": f"{cost:.1f}", "X-RateLimit-Limit": "600.0",
                "X-RateLimit-Remaining": f"{self.left:.1f}", "X-RateLimit-Reset": str(self.reset),
                "X-RateLimit-Window": "60"}

    def __call__(self, url):
        self.urls.append(url)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        lats = [float(x) for x in q["latitude"][0].split(",")]
        lons = [float(x) for x in q["longitude"][0].split(",")]
        if self.refuse:
            return 429, self.headers(0), b'{"error":true,"reason":"Minutely API request limit exceeded."}'
        if self.fail_status:
            return self.fail_status, {}, b'{"error":true,"reason":"Internal error"}'
        self.requests.append(len(lats))
        self.left -= len(lats)
        first = datetime.fromisoformat(q["start_hour"][0]).replace(tzinfo=timezone.utc)
        last = datetime.fromisoformat(q["end_hour"][0]).replace(tzinfo=timezone.utc)
        hours = []
        h = first
        while h <= last:
            hours.append(h)
            h += timedelta(hours=1)
        body = []
        for lat, lon in zip(lats, lons):
            values = [self.weather(lat, lon, hour) for hour in hours]
            column = (lambda k: [None if self.nulls else v[k] for v in values])
            body.append({"latitude": lat, "longitude": lon, "utc_offset_seconds": 0, "timezone": "GMT",
                         "hourly": {"time": [x.strftime("%Y-%m-%dT%H:%M") for x in hours],
                                    "wind_speed_10m": column(0), "rain": column(1),
                                    "showers": column(2), "snowfall": column(3)}})
        return 200, self.headers(len(lats)), json.dumps(body if len(body) > 1 else body[0]).encode()

    def patch(self):
        return mock.patch("api.weather._fetch", self)
