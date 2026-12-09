"""US outline, line thinning and route overlap."""
import math
import unittest

from api.geo import in_us, overlap_share, simplify

INSIDE = {
    "Seattle": (47.61, -122.33), "Blaine WA": (48.99, -122.75), "Detroit": (42.33, -83.05),
    "Buffalo": (42.89, -78.88), "Port Huron": (42.97, -82.43), "Sault Ste Marie MI": (46.49, -84.35),
    "Niagara Falls NY": (43.09, -79.05), "Massena NY": (44.93, -74.89), "Ogdensburg NY": (44.69, -75.49),
    "Houlton ME": (46.13, -67.84), "Eastport ME": (44.90, -66.99), "El Paso": (31.76, -106.49),
    "Laredo": (27.53, -99.49), "Brownsville": (25.90, -97.50), "Hidalgo TX": (26.10, -98.26),
    "San Ysidro": (32.55, -117.04), "Nogales AZ": (31.34, -110.94), "Calexico": (32.68, -115.50),
    "Key West": (24.55, -81.78), "Miami": (25.76, -80.19), "Boston": (42.36, -71.06),
    "New York": (40.71, -74.01), "International Falls": (48.60, -93.41), "Chicago": (41.88, -87.63),
    "Denver": (39.74, -104.99), "Los Angeles": (34.05, -118.24), "Anchorage": (61.22, -149.90),
    "Juneau": (58.30, -134.42), "Ketchikan": (55.34, -131.64), "Fairbanks": (64.84, -147.72),
    "Honolulu": (21.31, -157.86), "Hilo": (19.72, -155.08), "Grand Portage MN": (47.96, -89.68),
    "Galveston": (29.30, -94.80), "Port Angeles": (48.12, -123.43), "New Orleans": (29.95, -90.07),
}
OUTSIDE = {
    "Toronto": (43.65, -79.38), "Montreal": (45.50, -73.57), "Vancouver": (49.28, -123.12),
    "Victoria BC": (48.43, -123.37), "Winnipeg": (49.90, -97.14), "Thunder Bay": (48.38, -89.25),
    "Sault Ste Marie ON": (46.52, -84.33), "Kingston ON": (44.23, -76.49), "Sarnia": (42.97, -82.40),
    "Niagara Falls ON": (43.09, -79.08), "Cornwall ON": (45.02, -74.73), "Prescott ON": (44.71, -75.52),
    "Campobello NB": (44.88, -66.93), "Yarmouth NS": (43.84, -66.12), "Halifax": (44.65, -63.57),
    "Whitehorse": (60.72, -135.06), "Prince Rupert": (54.31, -130.32), "Tijuana": (32.51, -117.04),
    "Ciudad Juarez": (31.69, -106.42), "Nuevo Laredo": (27.48, -99.52), "Matamoros": (25.87, -97.50),
    "Reynosa": (26.08, -98.30), "Mexicali": (32.62, -115.45), "Monterrey": (25.69, -100.32),
    "Havana": (23.11, -82.37), "Nassau": (25.05, -77.35), "London": (51.51, -0.13),
}


class UsOutline(unittest.TestCase):
    def test_us_places_including_border_towns(self):
        for name, (lat, lon) in INSIDE.items():
            with self.subTest(place=name):
                self.assertTrue(in_us(lat, lon))

    def test_places_across_the_borders(self):
        for name, (lat, lon) in OUTSIDE.items():
            with self.subTest(place=name):
                self.assertFalse(in_us(lat, lon))


M_PER_DEG = 6_371_008.8 * math.pi / 180


class Simplify(unittest.TestCase):
    def test_straight_line_keeps_only_its_ends(self):
        line = [(40.0 + i * 0.001, -100.0) for i in range(100)]
        self.assertEqual(simplify(line, 50), [line[0], line[-1]])

    def test_a_bend_beyond_the_tolerance_is_kept(self):
        # A 1 km detour east halfway along a 10 km north-south line.
        line = [(40.0, -100.0), (40.045, -100.0 + 1000 / (M_PER_DEG * math.cos(math.radians(40.045)))),
                (40.09, -100.0)]
        self.assertEqual(len(simplify(line, 50)), 3)
        self.assertEqual(len(simplify(line, 2000)), 2)


class Overlap(unittest.TestCase):
    def setUp(self):
        self.base = [(40.0 + i * 0.001, -100.0) for i in range(101)]  # about 11 km north

    def test_identical_route_overlaps_fully(self):
        self.assertAlmostEqual(overlap_share(self.base, [self.base], 100), 1.0)

    def test_parallel_route_5_km_away_does_not_overlap(self):
        shift = 5000 / (M_PER_DEG * math.cos(math.radians(40.05)))
        other = [(lat, lon + shift) for lat, lon in self.base]
        self.assertEqual(overlap_share(other, [self.base], 100), 0.0)

    def test_route_sharing_its_first_half(self):
        shift = 5000 / (M_PER_DEG * math.cos(math.radians(40.05)))
        half = self.base[:51] + [(lat, lon + shift) for lat, lon in self.base[51:]]
        # Shared: 50 steps of 0.001 degrees north. Not shared: a 5 km jump east
        # (about 5.0 km long) and 50 more steps. Share = shared / total length.
        step = 0.001 * M_PER_DEG
        jump = math.hypot(5000, step)
        expected = 50 * step / (50 * step + jump + 49 * step)
        self.assertAlmostEqual(overlap_share(half, [self.base], 100), expected, delta=0.01)

    def test_identical_route_with_long_straight_segments(self):
        # Points 5 km apart: each segment crosses several lookup cells.
        sparse = [(40.0 + i * 0.045, -100.0 + i * 0.03) for i in range(20)]
        self.assertAlmostEqual(overlap_share(sparse, [sparse], 100), 1.0)
