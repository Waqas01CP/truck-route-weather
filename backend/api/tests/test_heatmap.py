"""The heatmap call: 0.5 degree cells along the routes, 49 hours, explicit states."""
from datetime import datetime, timezone

from django.test import SimpleTestCase

from api import signing, weather
from api.heatmap import corridor_cells

from .support import FakeOpenMeteo, fixed_now

NOW = (2026, 12, 10, 12, 20)  # hours run from 12:00 UTC to 12:00 UTC two days later
RESET = datetime(2026, 12, 10, 12, 20, 40, tzinfo=timezone.utc)
LINE = [[41.6, -93.6], [41.3, -95.9]]  # Des Moines to Omaha, roughly
# Departing at the current hour: the window starts there.
BODY = {"lines": [LINE], "load_lb": 40000, "departure_utc": "2026-12-10T12:00:00Z",
        "signature": signing.sign("lines", [LINE])}


class HeatmapCase(SimpleTestCase):
    def setUp(self):
        weather.reset_state()

    def known_allowance(self, n):
        weather._record_allowance(float(n), RESET)
        return FakeOpenMeteo(allowance=float(n), reset_epoch=int(RESET.timestamp()))

    def heatmap(self, fake, body=BODY):
        with fake.patch(), fixed_now(*NOW):
            return self.client.post("/api/heatmap", body, content_type="application/json")


class Cells(SimpleTestCase):
    def test_cells_along_a_line_in_order(self):
        # 41.6 N is in row 83; -93.6 to -95.9 W crosses columns -188 to -192.
        cells = corridor_cells([LINE])
        self.assertEqual(cells[0], (83, -188))
        self.assertEqual(cells[-1], (82, -192))
        self.assertEqual(len(cells), len(set(cells)))
        for a, b in zip(cells, cells[1:]):
            self.assertLessEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 2)  # neighbours, no gaps


class Complete(HeatmapCase):
    def test_49_hours_from_the_current_utc_hour(self):
        body = self.heatmap(FakeOpenMeteo()).json()
        self.assertEqual(body["state"], "complete")
        self.assertEqual(len(body["hours"]), 49)
        self.assertEqual(body["hours"][0], "2026-12-10T12:00:00Z")
        self.assertEqual(body["hours"][-1], "2026-12-12T12:00:00Z")
        self.assertEqual(len(body["levels"]), 49)
        self.assertTrue(all(len(h) == body["total"] for h in body["levels"]))
        self.assertEqual(body["loaded"], body["total"])
        self.assertNotIn("held", body)

    def test_levels_use_the_load_rule(self):
        # 50 mph is Severe; with a load over 30,000 lb it is No Travel.
        windy = FakeOpenMeteo(weather=lambda lat, lon, h: (50.0, 0.0, 0.0, 0.0))
        self.assertEqual(set("".join(self.heatmap(windy).json()["levels"])), {"4"})
        weather.reset_state()
        windy = FakeOpenMeteo(weather=lambda lat, lon, h: (50.0, 0.0, 0.0, 0.0))
        light = self.heatmap(windy, {**BODY, "load_lb": 30000}).json()
        self.assertEqual(set("".join(light["levels"])), {"3"})

    def test_each_hour_has_its_own_level(self):
        # Rain 0.3 in/hr (High) only at 14:00 UTC, hour index 2.
        fake = FakeOpenMeteo(weather=lambda lat, lon, h: (5.0, 0.3 if h.hour == 14 else 0.0, 0.0, 0.0))
        levels = self.heatmap(fake).json()["levels"]
        self.assertEqual(set(levels[2]), {"2"})
        self.assertEqual(set(levels[1] + levels[3]), {"0"})


class Explicit(HeatmapCase):
    def test_pending_cells_are_marked_loading_with_when(self):
        body = self.heatmap(self.known_allowance(3)).json()
        self.assertEqual(body["state"], "pending")
        self.assertEqual(body["loaded"], 3)
        self.assertEqual(body["retry_at"], "2026-12-10T12:20:40Z")
        self.assertTrue(all(h[3:] == "-" * (body["total"] - 3) for h in body["levels"]))
        self.assertEqual(len(body["held"]["cells"]), 3)

    def test_retry_with_held_cells_pays_only_for_the_rest(self):
        first = self.heatmap(self.known_allowance(3)).json()
        weather.reset_state()
        fake = FakeOpenMeteo()
        second = self.heatmap(fake, {**BODY, "held": first["held"], "held_signature": first["held_signature"]}).json()
        self.assertEqual(second["state"], "complete")
        self.assertEqual(sum(fake.requests), first["total"] - 3)
        self.assertNotIn("-", "".join(second["levels"]))

    def test_reserve_leaves_the_allowance_to_checkpoints_first(self):
        fake = self.known_allowance(5)
        body = self.heatmap(fake, {**BODY, "reserve": 3}).json()
        self.assertEqual(sum(fake.requests), 2)  # 5 left, 3 kept for checkpoints
        self.assertEqual(body["loaded"], 2)
        self.assertEqual(body["state"], "pending")

    def test_reserve_with_an_unknown_allowance_probes_with_one_location(self):
        fake = FakeOpenMeteo(allowance=600.0)
        self.heatmap(fake, {**BODY, "reserve": 590})
        self.assertEqual(fake.requests[0], 1)
        self.assertLessEqual(sum(fake.requests), 10)

    def test_refused(self):
        body = self.heatmap(FakeOpenMeteo(refuse=True)).json()
        self.assertEqual(body["state"], "pending")
        self.assertEqual(set("".join(body["levels"])), {"-"})

    def test_failed(self):
        body = self.heatmap(FakeOpenMeteo(fail_status=500)).json()
        self.assertEqual(body["state"], "failed")
        self.assertIn("try again", body["message"])
        self.assertEqual(set("".join(body["levels"])), {"-"})

    def test_missing_values_are_marked_not_scored(self):
        body = self.heatmap(FakeOpenMeteo(nulls=True)).json()
        self.assertEqual(set("".join(body["levels"])), {"?"})
        self.assertEqual([n["code"] for n in body["notices"]], ["weather_missing"])

    def test_invalid_input_makes_no_call(self):
        fake = FakeOpenMeteo()
        for body in ({"lines": [], "load_lb": 1}, {"lines": [LINE], "load_lb": -1},
                     {"lines": [[[100, 0], [0, 0]]], "load_lb": 1}):
            with self.subTest(body=body):
                self.assertEqual(self.heatmap(fake, body).status_code, 400)
        self.assertEqual(fake.requests, [])


class WindowFollowsTheDeparture(HeatmapCase):
    """The 49 hours start at the later of the current hour and the departure's hour."""

    def body(self, departure):
        return self.heatmap(FakeOpenMeteo(), {**BODY, "departure_utc": departure}).json()

    def test_a_later_departure_starts_the_window(self):
        fake = FakeOpenMeteo()
        body = self.heatmap(fake, {**BODY, "departure_utc": "2026-12-13T16:30:00Z"}).json()
        self.assertEqual((body["anchor"], body["start"]), ("departure", "2026-12-13T16:00:00Z"))
        self.assertEqual(body["hours"][-1], "2026-12-15T16:00:00Z")
        self.assertEqual(fake.query(0)["start_hour"], "2026-12-13T16:00")

    def test_a_departure_now_or_past_starts_at_the_current_hour(self):
        for departure in ("2026-12-10T12:05:00Z", "2026-12-10T09:00:00Z"):
            with self.subTest(departure=departure):
                weather.reset_state()
                body = self.body(departure)
                self.assertEqual(body["start"], "2026-12-10T12:00:00Z")
                self.assertEqual(body["anchor"], "departure" if departure.startswith("2026-12-10T12") else "now")

    def test_reviewer_case_seattle_to_minneapolis(self):
        # Departs Sat 08:00 at UTC-8 (16:00 UTC), driving 23 h 55 min: arrives Sun 15:55 UTC.
        # From the current hour the window would end Sat 12:00 UTC, before the trip starts.
        body = self.body("2026-12-12T16:00:00Z")
        self.assertLessEqual(body["hours"][0], "2026-12-12T16:00:00Z")
        self.assertGreaterEqual(body["hours"][-1], "2026-12-13T15:55:00Z")

    def test_hours_beyond_the_forecast_show_no_data(self):
        # The forecast ends 2026-12-25 23:00 UTC (16 days from the start of today).
        fake = FakeOpenMeteo()
        body = self.heatmap(fake, {**BODY, "departure_utc": "2026-12-25T12:00:00Z"}).json()
        self.assertEqual(body["state"], "complete")
        self.assertEqual(fake.query(0)["end_hour"], "2026-12-25T23:00")
        self.assertTrue(all("?" not in h for h in body["levels"][:12]))
        self.assertTrue(all(set(h) == {"?"} for h in body["levels"][12:]))
        self.assertEqual([n["code"] for n in body["notices"]], ["beyond_forecast"])
        self.assertEqual(body["notices"][0]["from"], "2026-12-26T00:00:00Z")

    def test_a_window_wholly_beyond_the_forecast_makes_no_call(self):
        fake = FakeOpenMeteo()
        body = self.heatmap(fake, {**BODY, "departure_utc": "2026-12-26T06:00:00Z"}).json()
        self.assertEqual(fake.urls, [])
        self.assertTrue(all(set(h) == {"?"} for h in body["levels"]))
        self.assertEqual(body["notices"][0]["code"], "beyond_forecast")

    def test_departure_is_required(self):
        body = {k: v for k, v in BODY.items() if k != "departure_utc"}
        response = self.heatmap(FakeOpenMeteo(), body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("departure_utc", response.json()["error"]["fields"])


class SignedLines(HeatmapCase):
    def refused(self, body):
        fake = FakeOpenMeteo()
        response = self.heatmap(fake, body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "unsigned_plan")
        self.assertEqual(fake.urls, [])

    def test_unsigned_or_changed_lines(self):
        self.refused({k: v for k, v in BODY.items() if k != "signature"})
        self.refused({**BODY, "lines": [[[41.6, -93.6], [41.3, -95.0]]]})

    def test_held_cells_must_be_the_servers(self):
        first = self.heatmap(self.known_allowance(2), BODY).json()
        self.assertEqual(first["state"], "pending")
        held = {"start": first["held"]["start"], "cells": {k: "4" * 49 for k in first["held"]["cells"]}}
        self.refused({**BODY, "held": held, "held_signature": first["held_signature"]})

    def test_lines_outside_the_us_region(self):
        far = [[51.5, -0.1], [48.9, 2.3]]
        response = self.heatmap(FakeOpenMeteo(), {**BODY, "lines": [far], "signature": signing.sign("lines", [far])})
        self.assertEqual(response.status_code, 400)
        self.assertIn("lines[0]", response.json()["error"]["fields"])

    def test_hourly_refusal_fails_with_its_cause(self):
        from .support import HOUR_REFUSAL
        body = self.heatmap(FakeOpenMeteo(refuse=HOUR_REFUSAL)).json()
        self.assertEqual((body["state"], body["cause"], body["retry_after"]),
                         ("failed", "allowance_hour", "2026-12-10T13:00:00Z"))
