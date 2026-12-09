"""Input checks: every invalid request is refused before any routing call."""
from django.test import SimpleTestCase, override_settings

from .support import FakeTomTom, fixed_now

VALID = {
    "origin": {"lat": 41.5868, "lon": -93.6250},
    "destination": {"lat": 41.2565, "lon": -95.9345},
    "departure": "2026-12-09T19:00",
    "load_lb": 40_000,
}


@override_settings(TOMTOM_API_KEY="test-key")
class Refused(SimpleTestCase):
    def refused(self, body, field=None, raw=None):
        fake = FakeTomTom()
        with fake.patch(), fixed_now(2026, 12, 9, 12, 0):
            if raw is not None:
                response = self.client.post("/api/routes", raw, content_type="application/json")
            else:
                response = self.client.post("/api/routes", body, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        error = response.json()["error"]
        self.assertEqual(error["code"], "invalid_input")
        self.assertTrue(error["message"])
        if field:
            self.assertIn(field, error["fields"])
        self.assertEqual(fake.urls, [])  # no routing call was made
        return error

    def with_(self, **changes):
        return {**VALID, **changes}

    def test_origin_outside_the_us(self):
        error = self.refused(self.with_(origin={"lat": 43.65, "lon": -79.38}), "origin")  # Toronto
        self.assertIn("outside the United States", error["message"])

    def test_destination_outside_the_us(self):
        self.refused(self.with_(destination={"lat": 32.51, "lon": -117.04}), "destination")  # Tijuana

    def test_coordinates_out_of_range(self):
        self.refused(self.with_(origin={"lat": 91, "lon": 0}), "origin")

    def test_load_must_be_a_positive_number(self):
        for load in (0, -5, "heavy", None):
            with self.subTest(load=load):
                self.refused(self.with_(load_lb=load), "load_lb")

    def test_load_not_a_number_token(self):
        raw = ('{"origin": {"lat": 41.5868, "lon": -93.625}, "destination": {"lat": 41.2565, '
               '"lon": -95.9345}, "departure": "2026-12-09T19:00", "load_lb": NaN}')
        self.refused(None, raw=raw)

    def test_missing_fields(self):
        for name in VALID:
            with self.subTest(missing=name):
                body = {k: v for k, v in VALID.items() if k != name}
                self.refused(body, name)

    def test_departure_format(self):
        for value in ("12/09/2026 7pm", "2026-12-09T19:00-06:00", "tomorrow"):
            with self.subTest(value=value):
                self.refused(self.with_(departure=value), "departure")

    def test_departure_in_the_past_everywhere_in_the_us(self):
        # Now is 12:00 UTC: 00:59 local is past in every US zone (UTC-10 or east).
        self.refused(self.with_(departure="2026-12-09T00:59"), "departure")

    def test_departure_beyond_the_forecast(self):
        self.refused(self.with_(departure="2026-12-26T12:00"), "departure")

    def test_same_origin_and_destination(self):
        self.refused(self.with_(destination=VALID["origin"]))


@override_settings(TOMTOM_API_KEY="test-key")
class Accepted(SimpleTestCase):
    def test_departure_formats_with_and_without_seconds(self):
        from api.serializers import parse_local_departure
        self.assertEqual(parse_local_departure("2026-12-09T19:00").minute, 0)
        self.assertEqual(parse_local_departure("2026-12-09T19:00:30").second, 30)
