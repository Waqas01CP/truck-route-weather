"""The heatmap call: 0.5 degree cells along the routes, 49 hours, explicit states."""
from datetime import datetime, timezone

from django.test import SimpleTestCase

from api import weather
from api.heatmap import corridor_cells
from .support import FakeOpenMeteo, fixed_now

NOW = (2026, 12, 10, 12, 20)  # hours run from 12:00 UTC to 12:00 UTC two days later
RESET = datetime(2026, 12, 10, 12, 20, 40, tzinfo=timezone.utc)
LINE = [[41.6, -93.6], [41.3, -95.9]]  # Des Moines to Omaha, roughly
BODY = {"lines": [LINE], "load_lb": 40000}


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
        light = self.heatmap(windy, {"lines": [LINE], "load_lb": 30000}).json()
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
        second = self.heatmap(fake, {**BODY, "held": first["held"]}).json()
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
        self.assertEqual(body["notice"]["code"], "weather_missing")

    def test_invalid_input_makes_no_call(self):
        fake = FakeOpenMeteo()
        for body in ({"lines": [], "load_lb": 1}, {"lines": [LINE], "load_lb": -1},
                     {"lines": [[[100, 0], [0, 0]]], "load_lb": 1}):
            with self.subTest(body=body):
                self.assertEqual(self.heatmap(fake, body).status_code, 400)
        self.assertEqual(fake.requests, [])
