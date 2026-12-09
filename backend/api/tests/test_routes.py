"""The routes call, against trimmed real TomTom responses."""
import urllib.error
from datetime import datetime, timedelta

from django.test import SimpleTestCase, override_settings

from .support import FakeTomTom, fixed_now, fixture, fixture_bytes, http_error

DES_MOINES = {"lat": 41.5868, "lon": -93.6250}
OMAHA = {"lat": 41.2565, "lon": -95.9345}
LOS_ANGELES = {"lat": 34.0522, "lon": -118.2437}
DENVER = {"lat": 39.7392, "lon": -104.9903}
# The fixtures depart 2026-12-09 19:00 Central (01:00 UTC on the 10th) and
# 17:00 Pacific (01:00 UTC on the 10th).
NOW = (2026, 12, 9, 12, 0)
MILE_M = 1609.344


@override_settings(TOMTOM_API_KEY="test-key")
class RoutesCase(SimpleTestCase):
    def post(self, fake, origin=DES_MOINES, destination=OMAHA, departure="2026-12-09T19:00",
             load_lb=40_000, now=NOW):
        with fake.patch(), fixed_now(*now):
            return self.client.post("/api/routes", {"origin": origin, "destination": destination,
                                                    "departure": departure, "load_lb": load_lb},
                                    content_type="application/json")


class ThreeRoutes(RoutesCase):
    def setUp(self):
        self.fake = FakeTomTom(fixture_bytes("routes_three.json"))
        self.response = self.post(self.fake)
        self.body = self.response.json()
        self.source = fixture("routes_three.json")["routes"]

    def test_ok_with_three_routes_and_no_extra_request(self):
        self.assertEqual(self.response.status_code, 200)
        self.assertEqual(len(self.body["routes"]), 3)
        self.assertEqual(len(self.fake.urls), 1)
        self.assertEqual(self.body["notices"], [])
        self.assertEqual([r["source"] for r in self.body["routes"]], ["primary", "alternative", "alternative"])

    def test_truck_request_parameters(self):
        p = self.fake.params()
        self.assertEqual(p["travelMode"], "truck")
        self.assertEqual(p["vehicleCommercial"], "true")
        self.assertEqual(p["maxAlternatives"], "2")
        self.assertEqual(p["routeType"], "fastest")
        self.assertEqual(p["departAt"], "2026-12-09T19:00:00")  # local time, no offset
        self.assertEqual(sorted(p["extendedRouteRepresentation"]), ["distance", "travelTime"])
        # (40,000 lb load + 30,800 lb empty tractor-trailer) x 0.45359237 = 32,114.3 kg
        self.assertEqual(p["vehicleWeight"], "32114")
        self.assertEqual(self.body["vehicle_weight_kg"], 32114)

    def test_departure_in_the_origin_zone_and_utc(self):
        self.assertEqual(self.body["departure"], {"local": "2026-12-09T19:00:00-06:00",
                                                  "utc": "2026-12-10T01:00:00Z",
                                                  "utc_offset_minutes": -360})

    def test_summaries_come_from_the_response(self):
        for out, src in zip(self.body["routes"], self.source):
            with self.subTest(route=out["id"]):
                self.assertEqual(out["distance_mi"], round(src["summary"]["lengthInMeters"] / MILE_M, 3))
                self.assertEqual(out["travel_time_s"], src["summary"]["travelTimeInSeconds"])
                self.assertEqual(out["arrival"], src["summary"]["arrivalTime"])

    def test_checkpoints_for_every_spacing(self):
        r0 = self.body["routes"][0]
        self.assertEqual(sorted(r0["checkpoints"]), ["10", "25", "50"])
        miles = self.source[0]["summary"]["lengthInMeters"] / MILE_M  # 134.79 mi
        # Origin, every N miles, destination.
        expected = {"10": 15, "25": 7, "50": 4}
        for spacing, count in expected.items():
            with self.subTest(spacing=spacing):
                cps = r0["checkpoints"][spacing]
                self.assertEqual(len(cps), count)
                self.assertEqual(cps[0]["miles"], 0.0)
                self.assertAlmostEqual(sum(c["miles"] for c in cps), miles, delta=0.01)
                self.assertAlmostEqual(cps[-1]["mile"], miles, places=5)
                self.assertEqual(cps[-1]["t"], self.source[0]["summary"]["travelTimeInSeconds"])

    def test_eta_is_departure_plus_travel_time(self):
        last = self.body["routes"][0]["checkpoints"]["10"][-1]
        expected = datetime(2026, 12, 10, 1, 0) + timedelta(seconds=last["t"])
        self.assertEqual(last["eta"], expected.isoformat() + "Z")

    def test_drawing_line_is_thinned_and_keeps_the_ends(self):
        src_points = self.source[0]["legs"][0]["points"]
        line = self.body["routes"][0]["line"]
        self.assertLess(len(line), len(src_points))
        self.assertEqual(line[0], [round(src_points[0]["latitude"], 5), round(src_points[0]["longitude"], 5)])
        self.assertEqual(line[-1], [round(src_points[-1]["latitude"], 5), round(src_points[-1]["longitude"], 5)])

    def test_stage_timings_header(self):
        header = self.response["Server-Timing"]
        for name in ("validate", "tomtom", "parse", "checkpoints", "total"):
            self.assertIn(f"{name};dur=", header)


class CheckpointsMatchTheRiskPackage(SimpleTestCase):
    """The routes call places checkpoints with one distance pass per route; the
    result must equal risk.geometry.build_checkpoints exactly."""

    def test_same_checkpoints_as_build_checkpoints(self):
        from api.routes import checkpoints_all_spacings
        from risk.geometry import ProgressEntry, build_checkpoints
        for name in ("routes_three.json", "routes_two.json", "route_eco_distinct.json"):
            for r in fixture(name)["routes"]:
                points = [(p["latitude"], p["longitude"]) for leg in r["legs"] for p in leg["points"]]
                progress = [ProgressEntry(p["pointIndex"], p["distanceInMeters"], p["travelTimeInSeconds"])
                            for p in r["progress"]]
                fast = checkpoints_all_spacings(points, progress)
                for spacing in (10, 25, 50):
                    with self.subTest(fixture=name, spacing=spacing):
                        expected = [(c.lat, c.lon, c.mile, c.miles_counted, c.travel_time_s)
                                    for c in build_checkpoints(points, progress, spacing)]
                        self.assertEqual(fast[spacing], expected)


class FewerThanThree(RoutesCase):
    def test_distinct_eco_route_is_added(self):
        fake = FakeTomTom(fixture_bytes("routes_two.json"), fixture_bytes("route_eco_distinct.json"))
        body = self.post(fake, LOS_ANGELES, DENVER, "2026-12-09T17:00").json()
        self.assertEqual([r["source"] for r in body["routes"]], ["primary", "alternative", "eco"])
        self.assertEqual(body["notices"], [])
        self.assertEqual(len(fake.urls), 2)
        self.assertEqual(fake.params(1)["routeType"], "eco")
        self.assertEqual(fake.params(1)["maxAlternatives"], "0")

    def test_duplicate_eco_route_is_dropped_with_a_notice(self):
        fake = FakeTomTom(fixture_bytes("routes_two.json"), fixture_bytes("route_eco_duplicate.json"))
        body = self.post(fake, LOS_ANGELES, DENVER, "2026-12-09T17:00").json()
        self.assertEqual(len(body["routes"]), 2)
        self.assertEqual(body["notices"], [{"code": "fewer_routes",
                                            "message": "Only 2 distinct truck routes found for this trip."}])

    def test_failed_eco_request_keeps_the_routes_found(self):
        fake = FakeTomTom(fixture_bytes("routes_two.json"), http_error(500))
        response = self.post(fake, LOS_ANGELES, DENVER, "2026-12-09T17:00")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["routes"]), 2)
        self.assertEqual(response.json()["notices"][0]["code"], "fewer_routes")


class ProviderFailures(RoutesCase):
    def check(self, fake, status, code):
        response = self.post(fake)
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json()["error"]["code"], code)
        self.assertNotIn("test-key", response.content.decode())

    def test_no_route(self):
        self.check(FakeTomTom(http_error(400)), 422, "no_route")

    def test_rate_limited(self):
        self.check(FakeTomTom(http_error(429)), 503, "provider_busy")

    def test_server_error(self):
        self.check(FakeTomTom(http_error(500)), 502, "provider_error")

    def test_one_connection_failure_is_retried(self):
        fake = FakeTomTom(urllib.error.URLError(ConnectionResetError()), fixture_bytes("routes_three.json"))
        self.assertEqual(self.post(fake).status_code, 200)
        self.assertEqual(len(fake.urls), 2)

    def test_two_connection_failures_are_not_retried_again(self):
        fake = FakeTomTom(urllib.error.URLError(ConnectionResetError()),
                          urllib.error.URLError(ConnectionResetError()), fixture_bytes("routes_three.json"))
        self.check(fake, 502, "provider_unreachable")
        self.assertEqual(len(fake.urls), 2)

    @override_settings(TOMTOM_API_KEY="")
    def test_missing_key(self):
        self.check(FakeTomTom(), 500, "not_configured")


class DepartureAtTheOrigin(RoutesCase):
    def test_past_in_the_origin_zone_is_refused_after_routing(self):
        # 19:00 local passes the zone-free check, but TomTom places it at 01:00 UTC,
        # an hour before "now".
        response = self.post(FakeTomTom(fixture_bytes("routes_three.json")), now=(2026, 12, 10, 2, 0))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "departure_in_past")
