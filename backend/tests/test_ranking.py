"""Route summaries and ranking, checked against the order of preference:
no No Travel, fewest Severe miles, fewest High miles, lowest average risk,
shortest travel time."""
import unittest

from risk.bands import Level
from risk.geometry import build_checkpoints
from risk.ranking import RouteSummary, assess_checkpoints, rank_routes, summarize
from tests.support import forecast, meridian_route, utc


def route(severe=0.0, high=0.0, average=0.0, time_s=3600.0, no_travel=False, distance=100.0):
    miles = {level: 0.0 for level in Level}
    miles[Level.SEVERE] = severe
    miles[Level.HIGH] = high
    miles[Level.LOW] = distance - severe - high
    return RouteSummary(distance_mi=distance, travel_time_s=time_s, miles_by_level=miles,
                        average_risk=average, has_no_travel=no_travel)


class EachKeyDecides(unittest.TestCase):
    def test_no_travel_decides_before_everything(self):
        a = route(no_travel=True)
        b = route(severe=50, high=40, average=2.5, time_s=9000)
        r = rank_routes([a, b])
        self.assertEqual((r.order, r.recommended), ((1, 0), 1))

    def test_severe_miles_decide(self):
        a = route(severe=10, high=0, average=0.5, time_s=100)
        b = route(severe=5, high=40, average=2.0, time_s=9000)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_high_miles_decide_when_severe_ties(self):
        a = route(severe=5, high=20, average=0.5, time_s=100)
        b = route(severe=5, high=10, average=2.0, time_s=9000)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_average_decides_when_severe_and_high_tie(self):
        a = route(severe=5, high=10, average=1.20, time_s=100)
        b = route(severe=5, high=10, average=1.10, time_s=9000)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_time_decides_when_all_risk_ties(self):
        a = route(severe=5, high=10, average=1.1, time_s=3600)
        b = route(severe=5, high=10, average=1.1, time_s=3500)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))


class TiesFallThrough(unittest.TestCase):
    """Comparison precision: miles to 0.001, average risk to 0.0001, travel time to 0.1 s."""

    def test_severe_miles_equal_to_the_thousandth_fall_through_to_high(self):
        # 10.0004 and 10.0001 are the same to 0.001 mile; High miles then decide.
        a = route(severe=10.0004, high=1)
        b = route(severe=10.0001, high=2)
        self.assertEqual(rank_routes([a, b]).order, (0, 1))

    def test_severe_miles_differing_by_a_thousandth_decide(self):
        a = route(severe=10.002, high=1)
        b = route(severe=10.001, high=2)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_high_miles_equal_to_the_thousandth_fall_through_to_average(self):
        a = route(high=5.0004, average=0.5)
        b = route(high=5.0001, average=0.6)
        self.assertEqual(rank_routes([a, b]).order, (0, 1))

    def test_average_equal_to_the_ten_thousandth_falls_through_to_time(self):
        a = route(average=1.00004, time_s=3000)
        b = route(average=1.00001, time_s=3500)
        self.assertEqual(rank_routes([a, b]).order, (0, 1))

    def test_average_differing_by_a_ten_thousandth_decides(self):
        a = route(average=1.0002, time_s=3000)
        b = route(average=1.0001, time_s=3500)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_travel_time_equal_to_the_tenth_of_a_second_keeps_provider_order(self):
        a = route(time_s=3600.04)
        b = route(time_s=3600.01)
        self.assertEqual(rank_routes([a, b]).order, (0, 1))

    def test_travel_time_differing_by_a_tenth_of_a_second_decides(self):
        a = route(time_s=3600.2)
        b = route(time_s=3600.1)
        self.assertEqual(rank_routes([a, b]).order, (1, 0))

    def test_complete_tie_keeps_provider_order(self):
        self.assertEqual(rank_routes([route(), route(), route()]).order, (0, 1, 2))


class RouteCounts(unittest.TestCase):
    def test_three_routes(self):
        r = rank_routes([route(severe=0, high=10), route(severe=0, high=5), route(severe=2, high=0)])
        self.assertEqual((r.order, r.recommended), ((1, 0, 2), 1))

    def test_two_routes(self):
        r = rank_routes([route(severe=3), route(severe=1)])
        self.assertEqual((r.order, r.recommended), ((1, 0), 1))

    def test_one_route(self):
        r = rank_routes([route(severe=30, high=20, average=2.0)])
        self.assertEqual((r.order, r.recommended), ((0,), 0))

    def test_one_route_with_no_travel_recommends_none(self):
        r = rank_routes([route(no_travel=True)])
        self.assertEqual((r.order, r.recommended), ((0,), None))

    def test_no_routes(self):
        with self.assertRaises(ValueError):
            rank_routes([])

    def test_every_route_no_travel_recommends_none(self):
        r = rank_routes([route(no_travel=True, severe=9), route(no_travel=True, severe=1)])
        self.assertEqual((r.order, r.recommended), ((1, 0), None))


class Summary(unittest.TestCase):
    """120 miles at 60 mph, checkpoints every 50 miles: 0, 50, 100, 120.

    Departure 12:00 UTC; arrivals 12:00, 12:50, 13:40, 14:00. Forecasts are
    chosen so the checkpoints read Low, High (rain 0.30), Severe (wind 40 mph
    with a 45,000 lb load) and Moderate (snow 0.6 in).
    """

    def assess(self, origin_wind=0.0):
        points, progress = meridian_route(120, mph=60)
        cps = build_checkpoints(points, progress, 50)
        start = utc(2026, 12, 11, 11)
        fcs = [forecast(start, 6, wind=origin_wind),
               forecast(start, 6, rain=0.30),
               forecast(start, 6, wind=40.0),
               forecast(start, 6, snow=0.6)]
        return assess_checkpoints(cps, fcs, utc(2026, 12, 11, 12), 45_000)

    def test_levels_miles_and_average(self):
        assessed = self.assess()
        self.assertEqual([a.level for a in assessed],
                         [Level.LOW, Level.HIGH, Level.SEVERE, Level.MODERATE])
        s = summarize(assessed)
        # Half of each neighbouring gap: 0 mi counts 25, 50 mi counts 25 + 25,
        # 100 mi counts 25 + 10, 120 mi counts 10.
        expected_miles = {Level.LOW: 25.0, Level.MODERATE: 10.0, Level.HIGH: 50.0,
                          Level.SEVERE: 35.0, Level.NO_TRAVEL: 0.0}
        for level, miles in expected_miles.items():
            with self.subTest(level=level.label):
                self.assertAlmostEqual(s.miles_by_level[level], miles, places=6)
        # (0*25 + 2*50 + 3*35 + 1*10) / 120 = 215 / 120
        self.assertAlmostEqual(s.average_risk, 215 / 120, places=9)
        self.assertAlmostEqual(s.distance_mi, 120.0, delta=0.01)
        self.assertAlmostEqual(sum(s.miles_by_level.values()), s.distance_mi, delta=0.01)
        self.assertEqual(s.travel_time_s, 7200.0)
        self.assertFalse(s.has_no_travel)

    def test_a_single_scored_route_is_summarised_and_recommended(self):
        r = rank_routes([summarize(self.assess())])
        self.assertEqual((r.order, r.recommended), ((0,), 0))

    def test_no_travel_at_the_origin_marks_the_route(self):
        s = summarize(self.assess(origin_wind=60.0))
        self.assertTrue(s.has_no_travel)
        self.assertAlmostEqual(s.miles_by_level[Level.NO_TRAVEL], 25.0, places=6)  # half the first gap
        self.assertIsNone(rank_routes([s]).recommended)



class ReviewerCaseStormAtTheDestination(unittest.TestCase):
    """The independent review's case: route A is 134.7 mi in 1 h 57 min, route B
    140.4 mi in 2 h 02 min, and both drive their last 15 mi in Severe wind
    (50 mph). Each checkpoint counts half of each neighbouring gap, so a
    route's Severe miles are within half a spacing of the true 15 mi at each
    end of the storm; the comparison stays at the sampling resolution.

    Expected Severe miles, worked from the rule:
      10 mi: A 120 (10) + 130 (5 + 2.35) + 134.7 (2.35) = 19.7;
             B 130 (10) + 140 (5 + 0.2) + 140.4 (0.2) = 15.4.
      25 mi: A 125 (12.5 + 4.85) + 134.7 (4.85) = 22.2; B 140.4 (7.7) = 7.7.
      50 mi: A 134.7 (17.35) = 17.35; B 140.4 (20.2) = 20.2.
    """

    def summary(self, length_mi, travel_s, spacing):
        points, progress = meridian_route(length_mi, step_mi=0.1, mph=length_mi / travel_s * 3600)
        cps = build_checkpoints(points, progress, spacing)
        start = utc(2026, 12, 11, 11)
        fcs = [forecast(start, 6, wind=50.0 if c.mile >= length_mi - 15 else 0.0) for c in cps]
        return summarize(assess_checkpoints(cps, fcs, utc(2026, 12, 11, 12), 30_000))

    def test_reviewer_case_134_7_against_140_4(self):
        expected = {10: (19.7, 15.4, 1), 25: (22.2, 7.7, 1), 50: (17.35, 20.2, 0)}
        for spacing, (a_severe, b_severe, recommended) in expected.items():
            with self.subTest(spacing=spacing):
                a = self.summary(134.7, 7020, spacing)
                b = self.summary(140.4, 7320, spacing)
                self.assertAlmostEqual(a.severe_miles, a_severe, delta=0.001)
                self.assertAlmostEqual(b.severe_miles, b_severe, delta=0.001)
                self.assertEqual(rank_routes([a, b]).recommended, recommended)

    def test_severe_miles_within_half_a_spacing_of_the_storm(self):
        for spacing in (10, 25, 50):
            for length in (134.7, 140.4):
                with self.subTest(spacing=spacing, length=length):
                    s = self.summary(length, 7200, spacing)
                    self.assertLessEqual(abs(s.severe_miles - 15.0), spacing / 2 + 0.001)


if __name__ == "__main__":
    unittest.main()
