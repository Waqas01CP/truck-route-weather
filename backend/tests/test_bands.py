"""Risk bands, the load rule and the worst-of rule, checked against the risk table.

Bands are continuous: rain and snow boundary values belong to the lower band,
wind boundary values to the higher band. Expected levels are written out by
hand from the table, not computed.
"""
import math
import unittest

from risk.bands import (Level, assess_conditions, classify_rain, classify_snow, classify_wind,
                        wind_level_with_load)

L, M, H, S, N = Level.LOW, Level.MODERATE, Level.HIGH, Level.SEVERE, Level.NO_TRAVEL


class BandCase(unittest.TestCase):
    def check(self, classify, cases):
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(classify(value), expected)


class RainBands(BandCase):
    def test_boundaries_and_neighbours(self):
        self.check(classify_rain, [
            (0.0, L), (0.0999, L),
            (0.10, M), (0.1001, M),
            (0.2499, M), (0.25, M), (0.2501, H),
            (0.4999, H), (0.50, H), (0.5001, S),
            (0.9999, S), (1.00, S), (1.0001, N),
            (4.0, N),
        ])

    def test_gap_value_between_printed_bands(self):
        # 0.2505 lies between the table's "0.10-0.25" and "0.25-0.50": above 0.25 is High.
        self.check(classify_rain, [(0.2505, H)])


class SnowBands(BandCase):
    def test_boundaries_and_neighbours(self):
        self.check(classify_snow, [
            (0.0, L), (0.4999, L),
            (0.5, M), (0.5001, M),
            (0.9999, M), (1.0, M), (1.0001, H),
            (1.9999, H), (2.0, H), (2.0001, S),
            (2.9999, S), (3.0, S), (3.0001, N),
        ])

    def test_gap_value_between_printed_bands(self):
        self.check(classify_snow, [(1.005, H)])


class WindBands(BandCase):
    def test_boundaries_and_neighbours(self):
        self.check(classify_wind, [
            (0.0, L), (24.99, L),
            (25.0, M), (25.01, M),
            (34.99, M), (35.0, H), (35.01, H),
            (44.99, H), (45.0, S), (45.01, S),
            (54.99, S), (55.0, N), (55.01, N),
            (90.0, N),
        ])

    def test_gap_value_between_printed_bands(self):
        # 34.5 mph lies between the table's "25-34" and "35-44": below 35 is Moderate.
        self.check(classify_wind, [(34.5, M)])


class InvalidReadings(unittest.TestCase):
    def test_rejected(self):
        for classify in (classify_rain, classify_snow, classify_wind):
            for bad in (-0.01, math.nan, math.inf, None, "1", True):
                with self.subTest(classify=classify.__name__, value=bad):
                    with self.assertRaises(ValueError):
                        classify(bad)

    def test_negative_load_rejected(self):
        with self.assertRaises(ValueError):
            wind_level_with_load(40, -1)


class LoadRule(unittest.TestCase):
    LOADS = (0, 29_999, 30_000, 30_001, 39_999, 40_000, 40_001)
    # wind mph -> expected wind level for each load above, in order.
    EXPECTED = {
        34.99: (M, M, M, M, M, M, M),
        35.0: (H, H, H, H, H, H, S),
        44.99: (H, H, H, H, H, H, S),
        45.0: (S, S, S, N, N, N, N),
        54.99: (S, S, S, N, N, N, N),
        55.0: (N, N, N, N, N, N, N),
    }

    def test_every_wind_and_weight_combination(self):
        for wind, row in self.EXPECTED.items():
            for load, expected in zip(self.LOADS, row):
                with self.subTest(wind=wind, load=load):
                    self.assertEqual(wind_level_with_load(wind, load), expected)

    def test_load_rule_does_not_touch_rain_or_snow(self):
        c = assess_conditions(wind_mph=10, rain_in_per_hr=0.3, snow_in_per_hr=0.6, load_lb=80_000)
        self.assertEqual((c.wind, c.rain, c.snow), (L, H, M))


class WorstOfConditions(unittest.TestCase):
    CASES = [
        # wind, rain, snow, load, expected overall
        (10, 0.0, 0.0, 0, L),
        (10, 0.30, 0.6, 0, H),       # rain High beats snow Moderate
        (40, 0.05, 0.0, 45_000, S),  # wind High raised to Severe by load
        (50, 0.0, 0.0, 35_000, N),   # wind Severe raised to No Travel by load
        (26, 0.60, 2.5, 0, S),       # wind Moderate, rain Severe, snow Severe
        (0, 1.20, 0.0, 0, N),        # rain alone
        (0, 0.0, 3.5, 0, N),         # snow alone
    ]

    def test_overall_is_the_worst_level(self):
        for wind, rain, snow, load, expected in self.CASES:
            with self.subTest(wind=wind, rain=rain, snow=snow, load=load):
                self.assertEqual(assess_conditions(wind, rain, snow, load).overall, expected)


if __name__ == "__main__":
    unittest.main()
