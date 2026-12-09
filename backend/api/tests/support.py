"""Fixtures and a fake HTTP layer for API tests. No test makes a network call."""
import io
import json
import urllib.error
import urllib.parse
from datetime import datetime, timezone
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
