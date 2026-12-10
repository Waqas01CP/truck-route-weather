"""Checkpoint placement, route distances and travel-time interpolation."""
import unittest

from risk.geometry import (
    ProgressEntry,
    RouteDataError,
    build_checkpoints,
    build_checkpoints_by_spacing,
    cumulative_distances_m,
    haversine_m,
    travel_time_at,
)
from tests.support import LON, M_PER_DEGREE, MILE_M, lat_at_mile, meridian_route


class Haversine(unittest.TestCase):
    def test_one_degree_of_latitude(self):
        self.assertAlmostEqual(haversine_m((10.0, 20.0), (11.0, 20.0)), M_PER_DEGREE, places=3)

    def test_one_degree_of_longitude_on_the_equator(self):
        self.assertAlmostEqual(haversine_m((0.0, 20.0), (0.0, 21.0)), M_PER_DEGREE, places=3)


class Placement(unittest.TestCase):
    def miles(self, route_miles, spacing):
        points, progress = meridian_route(route_miles)
        cps = build_checkpoints(points, progress, spacing)
        return ([round(c.mile, 6) for c in cps], [round(c.miles_counted, 6) for c in cps])

    def test_120_miles_every_10(self):
        at, counted = self.miles(120, 10)
        self.assertEqual(at, [float(m) for m in range(0, 121, 10)])
        # Each checkpoint counts half of each neighbouring gap.
        self.assertEqual(counted, [5.0] + [10.0] * 11 + [5.0])

    def test_120_miles_every_25(self):
        at, counted = self.miles(120, 25)
        self.assertEqual(at, [0.0, 25.0, 50.0, 75.0, 100.0, 120.0])
        self.assertEqual(counted, [12.5, 25.0, 25.0, 25.0, 22.5, 10.0])

    def test_120_miles_every_50(self):
        at, counted = self.miles(120, 50)
        self.assertEqual(at, [0.0, 50.0, 100.0, 120.0])
        self.assertEqual(counted, [25.0, 50.0, 35.0, 10.0])

    def test_route_shorter_than_the_spacing(self):
        for spacing in (10, 25, 50):
            with self.subTest(spacing=spacing):
                self.assertEqual(self.miles(7, spacing), ([0.0, 7.0], [3.5, 3.5]))

    def test_destination_not_repeated_on_an_exact_multiple(self):
        self.assertEqual(self.miles(100, 50), ([0.0, 50.0, 100.0], [25.0, 50.0, 25.0]))

    def test_positions_lie_on_the_route_at_their_mile(self):
        points, progress = meridian_route(120)
        for c in build_checkpoints(points, progress, 25):
            with self.subTest(mile=c.mile):
                self.assertAlmostEqual(c.lat, lat_at_mile(c.mile), places=7)
                self.assertAlmostEqual(c.lon, LON, places=9)

    def test_first_and_last_are_origin_and_destination(self):
        points, progress = meridian_route(73)
        cps = build_checkpoints(points, progress, 25)
        self.assertEqual((cps[0].lat, cps[0].lon), points[0])
        self.assertAlmostEqual(cps[-1].lat, points[-1][0], places=9)
        self.assertTrue(cps[0].is_origin)
        self.assertAlmostEqual(cps[0].miles_counted, 12.5, places=9)  # half the first gap

    def test_counted_miles_sum_to_route_length(self):
        for route_miles in (0.4, 7, 49.99, 120, 1234.5):
            for spacing in (10, 25, 50):
                with self.subTest(route=route_miles, spacing=spacing):
                    points, progress = meridian_route(route_miles, step_mi=0.37)
                    total = sum(c.miles_counted for c in build_checkpoints(points, progress, spacing))
                    self.assertAlmostEqual(total, route_miles, delta=0.01)


    def test_every_spacing_at_once_matches_one_at_a_time(self):
        points, progress = meridian_route(134.7, step_mi=0.37)
        together = build_checkpoints_by_spacing(points, progress, (10, 25, 50))
        for spacing in (10, 25, 50):
            with self.subTest(spacing=spacing):
                self.assertEqual(together[spacing], build_checkpoints(points, progress, spacing))


class ProviderDistances(unittest.TestCase):
    """Distances agree with the provider's progress entries, not only the straight-line geometry."""

    def setUp(self):
        # A 10-mile straight polyline that the provider says is 11 miles of road,
        # 4 miles of it by the midpoint (index 5 of 11 points).
        self.points = [(lat_at_mile(i), LON) for i in range(11)]
        self.progress = [ProgressEntry(0, 0.0, 0.0),
                         ProgressEntry(5, 4 * MILE_M, 240.0),
                         ProgressEntry(10, 11 * MILE_M, 900.0)]

    def test_cumulative_matches_each_progress_entry(self):
        d = cumulative_distances_m(self.points, self.progress)
        self.assertEqual(d[0], 0.0)
        self.assertEqual(d[5], 4 * MILE_M)
        self.assertEqual(d[10], 11 * MILE_M)
        # Between entries the 5 equal geometry steps share the 4 provider miles equally.
        self.assertAlmostEqual(d[1], 0.8 * MILE_M, places=6)
        # After the midpoint 5 equal steps share 7 miles.
        self.assertAlmostEqual(d[6], 5.4 * MILE_M, places=6)

    def test_checkpoints_use_provider_miles(self):
        cps = build_checkpoints(self.points, self.progress, 5)
        self.assertEqual([round(c.mile, 6) for c in cps], [0.0, 5.0, 10.0, 11.0])
        # Mile 5 of road lies between points 5 (4 mi) and 6 (5.4 mi): 1/1.4 of the way.
        self.assertAlmostEqual(cps[1].lat, lat_at_mile(5 + 1 / 1.4), places=7)


class TravelTime(unittest.TestCase):
    # Hand-computed: 0-10,000 m takes 600 s; 10,000-30,000 m takes 1,200 s.
    PROGRESS = [ProgressEntry(0, 0.0, 0.0), ProgressEntry(100, 10_000.0, 600.0),
                ProgressEntry(200, 30_000.0, 1_800.0)]

    def test_interpolated_by_distance(self):
        for distance, expected in ((0.0, 0.0), (5_000.0, 300.0), (20_000.0, 1_200.0),
                                   (25_000.0, 1_500.0), (30_000.0, 1_800.0)):
            with self.subTest(distance=distance):
                self.assertAlmostEqual(travel_time_at(distance, self.PROGRESS), expected, places=9)

    def test_exactly_on_a_progress_entry(self):
        self.assertEqual(travel_time_at(10_000.0, self.PROGRESS), 600.0)

    def test_outside_the_route(self):
        for distance in (-1.0, 30_000.5):
            with self.subTest(distance=distance):
                with self.assertRaises(RouteDataError):
                    travel_time_at(distance, self.PROGRESS)

    def test_checkpoint_times_at_constant_speed(self):
        points, progress = meridian_route(120, mph=60)
        cps = build_checkpoints(points, progress, 25)
        # 60 mph: one minute per mile.
        self.assertEqual([round(c.travel_time_s, 6) for c in cps],
                         [0.0, 1500.0, 3000.0, 4500.0, 6000.0, 7200.0])


class BadRouteData(unittest.TestCase):
    def setUp(self):
        self.points = [(lat_at_mile(i), LON) for i in range(5)]

    def check(self, progress):
        with self.assertRaises(RouteDataError):
            build_checkpoints(self.points, progress, 10)

    def test_first_entry_not_the_origin(self):
        self.check([ProgressEntry(1, 0.0, 0.0), ProgressEntry(4, 4 * MILE_M, 240.0)])

    def test_last_entry_not_the_destination(self):
        self.check([ProgressEntry(0, 0.0, 0.0), ProgressEntry(3, 4 * MILE_M, 240.0)])

    def test_decreasing_distance(self):
        self.check([ProgressEntry(0, 0.0, 0.0), ProgressEntry(2, 3 * MILE_M, 100.0),
                    ProgressEntry(4, 2 * MILE_M, 240.0)])

    def test_zero_length(self):
        self.check([ProgressEntry(0, 0.0, 0.0), ProgressEntry(4, 0.0, 0.0)])


if __name__ == "__main__":
    unittest.main()
