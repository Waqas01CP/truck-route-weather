"""The risk call: every state is explicit, and no level is shown without its weather."""
import json
import time
from datetime import datetime, timezone
from unittest import mock

from django.test import SimpleTestCase, override_settings

from api import signing, weather

from .support import DAY_REFUSAL, HOUR_REFUSAL, FakeOpenMeteo, FakeTomTom, fixed_now, fixture_bytes

NOW = (2026, 12, 9, 12, 0)  # fixtures depart 2026-12-10 01:00 UTC
RESET = datetime(2026, 12, 9, 12, 0, 40, tzinfo=timezone.utc)  # end of the current window


@override_settings(TOMTOM_API_KEY="test-key")
class RiskCase(SimpleTestCase):
    routes_fixture = "routes_three.json"

    def setUp(self):
        weather.reset_state()
        with FakeTomTom(fixture_bytes(self.routes_fixture)).patch(), fixed_now(*NOW):
            self.routes = self.client.post("/api/routes", {
                "origin": {"lat": 41.5868, "lon": -93.625}, "destination": {"lat": 41.2565, "lon": -95.9345},
                "departure": "2026-12-09T19:00", "load_lb": 40000}, content_type="application/json").json()

    def request(self, spacing=10, load=40000, held=None):
        """`held` is an earlier answer whose weather is sent back, with its signature."""
        body = {"departure_utc": self.routes["departure"]["utc"], "load_lb": load, "selected_spacing": spacing,
                "routes": [{"id": r["id"], "checkpoints": r["checkpoints"]} for r in self.routes["routes"]],
                "signature": self.routes["signatures"]["checkpoints"]}
        if held is not None:
            body["weather"] = held["weather"]
            body["weather_signature"] = held["weather_signature"]
        return body

    def risk(self, fake, body, now=NOW):
        with fake.patch(), fixed_now(*now):
            return self.client.post("/api/risk", body, content_type="application/json")

    def known_allowance(self, n):
        """As a warm server would know it from its last answer."""
        weather._record_allowance(float(n), RESET)
        return FakeOpenMeteo(allowance=float(n), reset_epoch=int(RESET.timestamp()))

    def locations(self, spacing):
        return {(c["lat"], c["lon"]) for r in self.routes["routes"] for c in r["checkpoints"][str(spacing)]}

    def all_locations(self):
        return set().union(*(self.locations(s) for s in (10, 25, 50)))

    def assert_no_level_without_weather(self, body):
        for spacing, result in body["spacings"].items():
            if result["state"] != "scored":
                self.assertNotIn("routes", result, spacing)
                continue
            for route in result["routes"]:
                for c in route["checkpoints"]:
                    for name in ("wind_mph", "rain_in", "snow_in"):
                        self.assertIsInstance(c[name], float, (spacing, route["id"], c["mile"], name))
                    self.assertEqual(c["level"], max(c["levels"]))


class Scored(RiskCase):
    def test_every_spacing_scored_and_ranked(self):
        response = self.risk(FakeOpenMeteo(), self.request())
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["levels"], ["Low", "Moderate", "High", "Severe", "No Travel"])
        for spacing in ("10", "25", "50"):
            result = body["spacings"][spacing]
            self.assertEqual(result["state"], "scored")
            self.assertEqual(len(result["routes"]), 3)
            self.assertEqual(result["ranking"]["recommended"], result["ranking"]["order"][0])
            for r, src in zip(result["routes"], self.routes["routes"]):
                self.assertEqual(len(r["checkpoints"]), len(src["checkpoints"][spacing]))
                self.assertAlmostEqual(sum(r["summary"]["miles_by_level"]), src["distance_mi"], delta=0.01)
        self.assertNotIn("weather", body)  # nothing pending, nothing to send back
        self.assertEqual(body["weather_calls"], len(self.all_locations()))
        self.assert_no_level_without_weather(body)

    def test_levels_follow_the_weather_and_the_load(self):
        # 40 mph everywhere: High alone, Severe with a load over 40,000 lb.
        windy = FakeOpenMeteo(weather=lambda lat, lon, h: (40.0, 0.0, 0.0, 0.0))
        body = self.risk(windy, self.request(load=40001)).json()
        cp = body["spacings"]["10"]["routes"][0]["checkpoints"][1]
        self.assertEqual((cp["wind_mph"], cp["levels"], cp["level"]), (40.0, [3, 0, 0], 3))
        weather.reset_state()
        body = self.risk(FakeOpenMeteo(weather=lambda lat, lon, h: (40.0, 0.0, 0.0, 0.0)),
                         self.request(load=40000)).json()
        self.assertEqual(body["spacings"]["10"]["routes"][0]["checkpoints"][1]["level"], 2)

    def test_rain_is_rain_plus_showers(self):
        fake = FakeOpenMeteo(weather=lambda lat, lon, h: (5.0, 0.07, 0.03, 0.0))
        cp = self.risk(fake, self.request()).json()["spacings"]["10"]["routes"][0]["checkpoints"][1]
        self.assertEqual((cp["rain_in"], cp["level"]), (0.1, 1))

    def test_reasons_name_the_deciding_key_against_every_other_route(self):
        # Rain 0.3 in/hr (High) north of 41.45 N: the routes differ in High miles.
        wet = FakeOpenMeteo(weather=lambda lat, lon, h: (5.0, 0.3 if lat > 41.45 else 0.0, 0.0, 0.0))
        result = self.risk(wet, self.request()).json()["spacings"]["10"]
        order, why = result["ranking"]["order"], result["ranking"]["reasons"]
        by_id = {r["id"]: r["summary"] for r in result["routes"]}
        best = by_id[order[0]]
        self.assertEqual([w["other_id"] for w in why], order[1:])  # one entry per other route
        for entry in why:
            other = by_id[entry["other_id"]]
            expected = next(k for k, a, b in (
                ("no_travel", best["no_travel"], other["no_travel"]),
                ("severe_miles", best["miles_by_level"][3], other["miles_by_level"][3]),
                ("high_miles", best["miles_by_level"][2], other["miles_by_level"][2]),
                ("average_risk", best["average_risk"], other["average_risk"]),
                ("travel_time", best["travel_time_s"], other["travel_time_s"])) if a != b)
            with self.subTest(other=entry["other_id"]):
                self.assertEqual(entry["key"], expected)
                self.assertNotEqual(entry["recommended"], entry["other"])

    def test_reasons_when_risk_ties_are_travel_time(self):
        result = self.risk(FakeOpenMeteo(), self.request()).json()["spacings"]["10"]
        for entry in result["ranking"]["reasons"]:
            self.assertEqual(entry["key"], "travel_time")
            self.assertLess(entry["recommended"], entry["other"])

    def test_every_route_no_travel_recommends_none_with_a_notice(self):
        storm = FakeOpenMeteo(weather=lambda lat, lon, h: (60.0, 0.0, 0.0, 0.0))
        result = self.risk(storm, self.request()).json()["spacings"]["10"]
        self.assertEqual(result["state"], "scored")
        self.assertIsNone(result["ranking"]["recommended"])
        self.assertIsNone(result["ranking"]["reasons"])
        self.assertEqual(result["notice"]["code"], "all_no_travel")
        self.assertTrue(all(r["summary"]["no_travel"] for r in result["routes"]))


class Pending(RiskCase):
    def test_selected_spacing_first_the_rest_pending_with_when(self):
        fake = self.known_allowance(len(self.locations(25)))
        body = self.risk(fake, self.request(spacing=25)).json()
        self.assertEqual(sum(fake.requests), len(self.locations(25)))
        self.assertEqual(body["spacings"]["25"]["state"], "scored")
        for spacing in ("10", "50"):
            with self.subTest(spacing=spacing):
                result = body["spacings"][spacing]
                if self.locations(int(spacing)) <= self.locations(25):
                    self.assertEqual(result["state"], "scored")
                else:
                    self.assertEqual(result["state"], "pending")
                    self.assertEqual(result["retry_at"], "2026-12-09T12:00:40Z")
                    self.assertGreater(result["missing"], 0)
        self.assertEqual(body["retry_at"], "2026-12-09T12:00:40Z")
        self.assertIn("weather_pending", [n["code"] for n in body["notices"]])
        self.assertTrue(body["weather"])  # what was fetched comes back for the retry
        self.assert_no_level_without_weather(body)

    def test_retry_with_held_weather_pays_only_for_what_is_missing(self):
        first = self.risk(self.known_allowance(len(self.locations(10))), self.request()).json()
        self.assertEqual(first["spacings"]["10"]["state"], "scored")
        self.assertEqual(first["spacings"]["25"]["state"], "pending")
        weather.reset_state()  # a different server instance: no cache, no known allowance
        fake = FakeOpenMeteo()
        second = self.risk(fake, self.request(held=first)).json()
        self.assertTrue(all(s["state"] == "scored" for s in second["spacings"].values()))
        self.assertEqual(sum(fake.requests), len(self.all_locations() - self.locations(10)))
        self.assert_no_level_without_weather(second)

    def test_refused_by_the_weather_service(self):
        body = self.risk(FakeOpenMeteo(refuse=True), self.request()).json()
        self.assertTrue(all(s["state"] == "pending" for s in body["spacings"].values()))
        self.assertEqual(body["weather"], [])
        self.assert_no_level_without_weather(body)


class Failures(RiskCase):
    def test_weather_service_error(self):
        body = self.risk(FakeOpenMeteo(fail_status=502), self.request()).json()
        for result in body["spacings"].values():
            self.assertEqual(result["state"], "failed")
            self.assertIn("try again", result["message"])
        self.assertIn("weather_failed", [n["code"] for n in body["notices"]])
        self.assertIn("weather", body)  # held weather comes back for the driver's retry
        self.assert_no_level_without_weather(body)

    def test_missing_values_are_never_scored(self):
        body = self.risk(FakeOpenMeteo(nulls=True), self.request()).json()
        for result in body["spacings"].values():
            self.assertEqual(result["state"], "weather_missing")
        self.assert_no_level_without_weather(body)

    def test_arrival_beyond_the_forecast(self):
        # Seen from 17 days before departure, the trip lies beyond the 16-day forecast.
        fake = FakeOpenMeteo()
        body = self.risk(fake, self.request(), now=(2026, 11, 23, 0, 0)).json()
        for result in body["spacings"].values():
            self.assertEqual(result["state"], "beyond_forecast")
            self.assertIn("16-day", result["message"])
        self.assertEqual(fake.requests, [])  # hours outside the forecast are never asked for
        self.assert_no_level_without_weather(body)


class FewerRoutes(RiskCase):
    routes_fixture = "routes_two.json"

    def setUp(self):
        weather.reset_state()
        fake = FakeTomTom(fixture_bytes("routes_two.json"), fixture_bytes("route_eco_duplicate.json"))
        with fake.patch(), fixed_now(*NOW):
            self.routes = self.client.post("/api/routes", {
                "origin": {"lat": 34.0522, "lon": -118.2437}, "destination": {"lat": 39.7392, "lon": -104.9903},
                "departure": "2026-12-09T17:00", "load_lb": 40000}, content_type="application/json").json()

    def test_two_routes_are_ranked_with_a_notice(self):
        body = self.risk(FakeOpenMeteo(), self.request()).json()
        self.assertEqual(len(body["spacings"]["10"]["ranking"]["order"]), 2)
        self.assertIn(body["spacings"]["10"]["ranking"]["reasons"][0]["key"], ("travel_time", "tie"))
        self.assertIn("fewer_routes", [n["code"] for n in body["notices"]])


class Invalid(RiskCase):
    def refused(self, body, field):
        fake = FakeOpenMeteo()
        response = self.risk(fake, body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "invalid_input")
        self.assertTrue(any(k.startswith(field) for k in response.json()["error"]["fields"]))
        self.assertEqual(fake.requests, [])

    def test_bad_inputs_make_no_weather_call(self):
        good = self.request()
        cases = [
            ("selected_spacing", {**good, "selected_spacing": 20}),
            ("load_lb", {**good, "load_lb": 0}),
            ("departure_utc", {**good, "departure_utc": "2026-12-10T01:00"}),
            ("routes", {**good, "routes": []}),
            ("routes[0].checkpoints", {**good, "routes": [{"id": "r0", "checkpoints": {"10": []}}]}),
            ("routes[0].checkpoints.10[0].t", {**good, "routes": [{"id": "r0", "checkpoints": {
                "10": [{"lat": 41, "lon": -93, "mile": 0, "miles": 0, "t": -1}] * 2,
                "25": good["routes"][0]["checkpoints"]["25"], "50": good["routes"][0]["checkpoints"]["50"]}}]}),
            ("weather[0]", {**good, "weather": [{"lat": 41, "lon": -93, "start": "2026-12-10T01:00:00Z",
                                                 "wind": [1, 2], "rain": [0], "showers": [0], "snow": [0]}]}),
        ]
        for field, body in cases:
            with self.subTest(field=field):
                self.refused(body, field)


class Signed(RiskCase):
    """Only checkpoints and weather this server issued are accepted; nothing is fetched otherwise."""

    def refused(self, body, code="unsigned_plan"):
        fake = FakeOpenMeteo()
        response = self.risk(fake, body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], code)
        self.assertEqual(fake.urls, [])

    def test_without_the_signature(self):
        body = self.request()
        del body["signature"]
        self.refused(body)

    def test_a_moved_checkpoint(self):
        body = json.loads(json.dumps(self.request()))
        body["routes"][0]["checkpoints"]["10"][3]["lat"] += 0.01
        self.refused(body)

    def test_an_added_checkpoint(self):
        body = json.loads(json.dumps(self.request()))
        cps = body["routes"][0]["checkpoints"]["10"]
        cps.insert(1, dict(cps[1], lat=cps[1]["lat"] + 0.2))
        self.refused(body)

    def test_another_plans_signature(self):
        body = self.request()
        body["signature"] = signing.sign("checkpoints", [["r0", [[], [], []]]])
        self.refused(body)

    def test_the_lines_signature_does_not_sign_checkpoints(self):
        body = self.request()
        body["signature"] = self.routes["signatures"]["lines"]
        self.refused(body)

    def test_a_plan_older_than_twelve_hours(self):
        body = self.request()
        later = time.time() + signing.MAX_AGE_S + 60
        with mock.patch("django.core.signing.time.time", return_value=later):
            self.refused(body, code="plan_expired")

    def test_values_as_a_browser_sends_them_back(self):
        # JSON in the browser writes 0.0 as 0; the signature still matches.
        body = json.loads(json.dumps(self.request()).replace(".0,", ",").replace(".0}", "}"))
        self.assertEqual(self.risk(FakeOpenMeteo(), body).status_code, 200)

    def test_weather_sent_back_must_be_the_servers(self):
        first = self.risk(self.known_allowance(len(self.locations(10))), self.request()).json()
        body = self.request(held=first)
        body["weather"][0]["wind"][0] = 1.0 if body["weather"][0]["wind"][0] != 1.0 else 2.0
        self.refused(body)
        body = self.request(held=first)
        del body["weather_signature"]
        self.refused(body)

    def test_checkpoints_outside_the_us_region(self):
        body = self.request()
        body["routes"][0]["checkpoints"]["10"][0]["lat"] = 51.5  # London
        body["routes"][0]["checkpoints"]["10"][0]["lon"] = -0.1
        response = self.risk(FakeOpenMeteo(), body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("routes[0].checkpoints.10[0]", response.json()["error"]["fields"])

    def test_more_checkpoints_than_any_real_plan(self):
        from api.payloads import MAX_CHECKPOINTS
        body = self.request()
        cps = body["routes"][0]["checkpoints"]["10"]
        body["routes"][0]["checkpoints"]["10"] = (cps * (MAX_CHECKPOINTS // len(cps) + 1))[:MAX_CHECKPOINTS + 1]
        response = self.risk(FakeOpenMeteo(), body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("routes[0].checkpoints.10", response.json()["error"]["fields"])


class AllowanceUsedUp(RiskCase):
    """An hourly or daily refusal fails with its cause and when it may clear, never pending."""

    def test_hourly_refusal(self):
        body = self.risk(FakeOpenMeteo(refuse=HOUR_REFUSAL), self.request()).json()
        for result in body["spacings"].values():
            self.assertEqual(result["state"], "failed")
            self.assertEqual(result["cause"], "allowance_hour")
            self.assertEqual(result["retry_after"], "2026-12-09T13:00:00Z")
            self.assertIn("hourly allowance", result["message"])
        self.assertNotIn("retry_at", body)  # nothing for the page to retry automatically
        notice = [n for n in body["notices"] if n["code"] == "weather_failed"][0]
        self.assertEqual(notice["cause"], "allowance_hour")

    def test_daily_refusal(self):
        body = self.risk(FakeOpenMeteo(refuse=DAY_REFUSAL), self.request()).json()
        self.assertEqual({r["cause"] for r in body["spacings"].values()}, {"allowance_day"})
        self.assertEqual({r["retry_after"] for r in body["spacings"].values()}, {"2026-12-10T00:00:00Z"})
