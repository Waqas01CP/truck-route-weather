"""Fetching forecasts within the per-minute allowance."""
import json
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

from django.test import SimpleTestCase

from api import weather

from .support import DAY_REFUSAL, HOUR_REFUSAL, MINUTE_REFUSAL, FakeOpenMeteo, fixed_now, fixture

T0 = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
NOW = (2026, 12, 10, 12, 0)


def needs(n, hours=3):
    return [weather.Need((40.0 + i * 0.01, -100.0), T0, T0 + timedelta(hours=hours - 1)) for i in range(n)]


class WeatherCase(SimpleTestCase):
    def setUp(self):
        weather.reset_state()

    def fetch(self, fake, items):
        with fake.patch(), fixed_now(*NOW):
            return weather.fetch(items)


class Requests(WeatherCase):
    def test_url_asks_for_the_scored_variables_in_mph_inches_utc_and_only_the_hours_needed(self):
        url = weather.build_url(needs(2, hours=5))
        for part in ("hourly=wind_speed_10m,rain,showers,snowfall", "wind_speed_unit=mph",
                     "precipitation_unit=inch", "timezone=GMT", "start_hour=2026-12-11T12:00",
                     "end_hour=2026-12-11T16:00", "latitude=40,40.01", "longitude=-100,-100"):
            with self.subTest(part=part):
                self.assertIn(part, url)

    def test_batches_stay_under_the_url_limit_and_keep_the_order(self):
        items = needs(900)
        groups = weather.batches(items)
        self.assertGreater(len(groups), 1)
        self.assertTrue(all(len(weather.build_url(g)) <= weather.MAX_URL_CHARS for g in groups))
        self.assertEqual([n for g in groups for n in g], items)

    def test_recorded_response_is_parsed_with_its_headers(self):
        rec = fixture("openmeteo_recorded.json")
        two = [weather.Need((41.88, -87.63), datetime(2026, 12, 9, 0, tzinfo=timezone.utc),
                            datetime(2026, 12, 9, 5, tzinfo=timezone.utc)),
               weather.Need((41.87, -87.67), datetime(2026, 12, 9, 0, tzinfo=timezone.utc),
                            datetime(2026, 12, 9, 5, tzinfo=timezone.utc))]
        reply = (200, rec["headers"], json.dumps(rec["body"]).encode())
        with mock.patch("api.weather._fetch", return_value=reply), fixed_now(2026, 12, 9, 0, 0):
            result = weather.fetch(two)
        first = rec["body"][0]["hourly"]
        s = result.series[(41.88, -87.63)]
        self.assertEqual(s.start, datetime(2026, 12, 9, 0, tzinfo=timezone.utc))
        self.assertEqual((s.wind, s.rain, s.showers, s.snow),
                         (first["wind_speed_10m"], first["rain"], first["showers"], first["snowfall"]))
        self.assertEqual(result.calls, 450)  # the recorded X-RateLimit-Cost
        self.assertEqual(weather._known_allowance(datetime(2026, 12, 9, tzinfo=timezone.utc))[0], 150.0)


class Allowance(WeatherCase):
    def test_everything_fetched_when_the_allowance_covers_it(self):
        fake = FakeOpenMeteo()
        result = self.fetch(fake, needs(500))
        self.assertEqual(len(result.series), 500)
        self.assertEqual((result.pending, result.failed, result.retry_at), ([], [], None))
        self.assertEqual(sum(fake.requests), 500)

    def test_first_batch_alone_then_only_what_the_allowance_allows(self):
        fake = FakeOpenMeteo(allowance=450.0)
        items = needs(700)
        result = self.fetch(fake, items)
        self.assertEqual(fake.requests[0], weather.FIRST_BATCH)  # small while the allowance is unknown
        self.assertEqual(sum(fake.requests), 450)  # never more than the allowance
        self.assertEqual(len(result.series), 450)
        # The most important come first; the rest wait, in order, for the reset.
        self.assertEqual(list(result.series), [n.location for n in items[:450]])
        self.assertEqual(result.pending, [n.location for n in items[450:]])
        self.assertEqual(result.retry_at, datetime.fromtimestamp(1796900000, timezone.utc))

    def test_known_exhausted_allowance_makes_no_request(self):
        weather._record_allowance(0.0, datetime(2026, 12, 10, 12, 0, 40, tzinfo=timezone.utc))
        fake = FakeOpenMeteo()
        result = self.fetch(fake, needs(3))
        self.assertEqual(fake.requests, [])
        self.assertEqual(len(result.pending), 3)
        self.assertEqual(result.retry_at, datetime(2026, 12, 10, 12, 0, 40, tzinfo=timezone.utc))

    def test_refused_request_becomes_pending_with_the_reset_time(self):
        result = self.fetch(FakeOpenMeteo(refuse=True), needs(3))
        self.assertEqual(len(result.pending), 3)
        self.assertEqual(result.series, {})
        self.assertEqual(result.retry_at, datetime.fromtimestamp(1796900000, timezone.utc))

    def test_failed_request_is_reported_and_nothing_is_left_pending(self):
        result = self.fetch(FakeOpenMeteo(fail_status=500), needs(3))
        self.assertEqual(len(result.failed), 3)
        self.assertEqual(result.pending, [])
        self.assertIn("error (500)", result.error)

    def test_one_connection_failure_is_retried_two_are_reported(self):
        fake = FakeOpenMeteo()
        calls = {"n": 0}

        def flaky(url):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.URLError(ConnectionResetError())
            return fake(url)
        with mock.patch("api.weather._fetch", flaky), fixed_now(*NOW):
            self.assertEqual(len(weather.fetch(needs(2)).series), 2)

        weather.reset_state()
        with mock.patch("api.weather._fetch", side_effect=urllib.error.URLError(ConnectionResetError())), \
                fixed_now(*NOW):
            result = weather.fetch(needs(2))
        self.assertEqual(len(result.failed), 2)
        self.assertIn("could not be reached", result.error)

    def test_cache_by_exact_location_avoids_paying_twice(self):
        fake = FakeOpenMeteo()
        self.fetch(fake, needs(5))
        self.fetch(fake, needs(5))
        self.assertEqual(fake.requests, [5])


class RefusalReasons(SimpleTestCase):
    """Open-Meteo's headers report only the minute; the refusal's reason names the limit."""

    def test_period_named_in_the_reason(self):
        from api.weather import refusal_period
        cases = {MINUTE_REFUSAL: "minute", HOUR_REFUSAL: "hour", DAY_REFUSAL: "day",
                 "Monthly API request limit exceeded.": "month", "Too many requests": "minute", "": "minute"}
        for reason, period in cases.items():
            with self.subTest(reason=reason):
                self.assertEqual(refusal_period(reason), period)

    def test_when_a_longer_limit_may_clear(self):
        from api.weather import clears_at
        now = datetime(2026, 12, 31, 21, 17, 5, tzinfo=timezone.utc)
        self.assertEqual(clears_at("hour", now), datetime(2026, 12, 31, 22, tzinfo=timezone.utc))
        self.assertEqual(clears_at("day", now), datetime(2027, 1, 1, tzinfo=timezone.utc))
        self.assertEqual(clears_at("month", now), datetime(2027, 1, 1, tzinfo=timezone.utc))

    def need(self):
        start = datetime(2026, 12, 10, 13, tzinfo=timezone.utc)
        return [weather.Need((41.0, -93.0), start, start)]

    def test_minute_refusal_is_pending_until_the_reset(self):
        weather.reset_state()
        with FakeOpenMeteo(refuse=MINUTE_REFUSAL).patch(), fixed_now(2026, 12, 10, 12, 20):
            result = weather.fetch(self.need())
        self.assertEqual((len(result.pending), len(result.failed), result.cause), (1, 0, None))

    def test_hourly_refusal_fails_with_its_cause_and_stops_calling(self):
        weather.reset_state()
        fake = FakeOpenMeteo(refuse=HOUR_REFUSAL)
        with fake.patch(), fixed_now(2026, 12, 10, 12, 20):
            result = weather.fetch(self.need())
            again = weather.fetch(self.need())
        self.assertEqual((len(result.pending), len(result.failed)), (0, 1))
        self.assertEqual(result.cause, "allowance_hour")
        self.assertEqual(result.retry_after, datetime(2026, 12, 10, 13, tzinfo=timezone.utc))
        self.assertIn("hourly allowance", result.error)
        self.assertIn("13:00 UTC", result.error)
        self.assertEqual(len(fake.urls), 1)  # the second fetch made no call
        self.assertEqual((again.cause, len(again.failed)), ("allowance_hour", 1))

    def test_daily_refusal_fails_until_midnight_utc(self):
        weather.reset_state()
        with FakeOpenMeteo(refuse=DAY_REFUSAL).patch(), fixed_now(2026, 12, 10, 12, 20):
            result = weather.fetch(self.need())
        self.assertEqual(result.cause, "allowance_day")
        self.assertEqual(result.retry_after, datetime(2026, 12, 11, tzinfo=timezone.utc))
        self.assertIn("daily allowance", result.error)

    def test_calls_resume_once_the_block_may_have_cleared(self):
        weather.reset_state()
        with FakeOpenMeteo(refuse=HOUR_REFUSAL).patch(), fixed_now(2026, 12, 10, 12, 20):
            weather.fetch(self.need())
        fake = FakeOpenMeteo()
        with fake.patch(), fixed_now(2026, 12, 10, 13, 0, 1):
            result = weather.fetch(self.need())
        self.assertEqual((len(result.series), result.cause, len(fake.urls)), (1, None, 1))
