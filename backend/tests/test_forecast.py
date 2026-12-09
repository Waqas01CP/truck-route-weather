"""Forecast hour selection, rain plus showers, and the forecast horizon."""
import unittest
from datetime import datetime, timedelta, timezone

from risk.bands import Level, classify_rain
from risk.forecast import (ForecastUnavailable, HourlyForecast, precipitation_hour, reading_at,
                           wind_hour)
from risk.geometry import build_checkpoints
from risk.ranking import assess_checkpoints
from tests.support import forecast, meridian_route, utc


class HourSelection(unittest.TestCase):
    """Precipitation at hour T covers (T-1h, T]; wind at T is instantaneous."""

    CASES = [
        # ETA, precipitation record, wind record
        (utc(2026, 12, 11, 14, 0), utc(2026, 12, 11, 14), utc(2026, 12, 11, 14)),
        (utc(2026, 12, 11, 14, 0, 0, 1), utc(2026, 12, 11, 15), utc(2026, 12, 11, 14)),
        (utc(2026, 12, 11, 14, 29, 59), utc(2026, 12, 11, 15), utc(2026, 12, 11, 14)),
        (utc(2026, 12, 11, 14, 30), utc(2026, 12, 11, 15), utc(2026, 12, 11, 15)),
        (utc(2026, 12, 11, 14, 59), utc(2026, 12, 11, 15), utc(2026, 12, 11, 15)),
        (utc(2026, 12, 11, 23, 59), utc(2026, 12, 12, 0), utc(2026, 12, 12, 0)),
    ]

    def test_hours(self):
        for eta, precip, wind in self.CASES:
            with self.subTest(eta=eta.isoformat()):
                self.assertEqual(precipitation_hour(eta), precip)
                self.assertEqual(wind_hour(eta), wind)

    def test_other_time_zones_are_converted_to_utc(self):
        eta = datetime(2026, 12, 11, 8, 30, tzinfo=timezone(timedelta(hours=-6)))  # 14:30 UTC
        self.assertEqual(precipitation_hour(eta), utc(2026, 12, 11, 15))
        self.assertEqual(wind_hour(eta), utc(2026, 12, 11, 15))

    def test_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            precipitation_hour(datetime(2026, 12, 11, 14, 30))


class Reading(unittest.TestCase):
    def setUp(self):
        start = utc(2026, 12, 11, 12)
        hours = [start + timedelta(hours=h) for h in range(5)]  # 12:00 to 16:00
        self.fc = HourlyForecast(
            times=hours,
            wind_mph=[10.0, 20.0, 30.0, 40.0, 50.0],
            rain_in=[0.01, 0.02, 0.03, 0.04, 0.05],
            showers_in=[0.0, 0.0, 0.0, 0.10, 0.0],
            snowfall_in=[0.1, 0.2, 0.3, 0.4, 0.5],
        )

    def test_values_come_from_the_selected_hours(self):
        r = reading_at(self.fc, utc(2026, 12, 11, 14, 30))
        # Precipitation and wind both from 15:00 (index 3).
        self.assertEqual((r.wind_mph, r.rain_in_per_hr, r.snow_in_per_hr), (40.0, 0.14, 0.4))
        r = reading_at(self.fc, utc(2026, 12, 11, 14, 10))
        # Precipitation from 15:00, wind from 14:00 (index 2).
        self.assertEqual((r.wind_mph, r.rain_in_per_hr, r.snow_in_per_hr), (30.0, 0.14, 0.4))
        r = reading_at(self.fc, utc(2026, 12, 11, 14, 0))
        # Exactly on the hour: both from 14:00.
        self.assertEqual((r.wind_mph, r.rain_in_per_hr, r.snow_in_per_hr), (30.0, 0.03, 0.3))

    def test_rain_plus_showers_reaches_the_boundary_exactly(self):
        fc = forecast(utc(2026, 12, 11, 12), 3, rain=0.07, showers=0.03)
        r = reading_at(fc, utc(2026, 12, 11, 13))
        self.assertEqual(r.rain_in_per_hr, 0.10)
        self.assertEqual(classify_rain(r.rain_in_per_hr), Level.MODERATE)

    def test_last_covered_arrival(self):
        reading_at(self.fc, utc(2026, 12, 11, 16, 0))  # no error

    def test_arrival_beyond_the_forecast(self):
        for eta in (utc(2026, 12, 11, 16, 1), utc(2026, 12, 11, 18)):
            with self.subTest(eta=eta.isoformat()):
                with self.assertRaises(ForecastUnavailable):
                    reading_at(self.fc, eta)

    def test_arrival_before_the_forecast(self):
        with self.assertRaises(ForecastUnavailable):
            reading_at(self.fc, utc(2026, 12, 11, 11, 10))  # wind needs 11:00

    def test_missing_value(self):
        fc = HourlyForecast(times=[utc(2026, 12, 11, 12)], wind_mph=[None], rain_in=[0.0],
                            showers_in=[0.0], snowfall_in=[0.0])
        with self.assertRaises(ForecastUnavailable):
            reading_at(fc, utc(2026, 12, 11, 12))


class Horizon(unittest.TestCase):
    def test_route_arriving_after_the_forecast_ends_is_refused(self):
        points, progress = meridian_route(120, mph=60)  # 2 hours
        cps = build_checkpoints(points, progress, 50)
        departure = utc(2026, 12, 11, 12)
        fcs = [forecast(utc(2026, 12, 11, 12), 2)] * len(cps)  # 12:00 and 13:00 only
        with self.assertRaises(ForecastUnavailable) as caught:
            assess_checkpoints(cps, fcs, departure, 0)
        # Mile 50 arrives 12:50 (needs 13:00, covered); mile 100 arrives 13:40 and needs 14:00.
        self.assertIn("mile 100.0", str(caught.exception))

    def test_route_inside_the_forecast_is_scored(self):
        points, progress = meridian_route(120, mph=60)
        cps = build_checkpoints(points, progress, 50)
        fcs = [forecast(utc(2026, 12, 11, 12), 3)] * len(cps)  # to 14:00, the arrival
        assessed = assess_checkpoints(cps, fcs, utc(2026, 12, 11, 12), 0)
        self.assertEqual([a.eta for a in assessed],
                         [utc(2026, 12, 11, 12), utc(2026, 12, 11, 12, 50),
                          utc(2026, 12, 11, 13, 40), utc(2026, 12, 11, 14)])


if __name__ == "__main__":
    unittest.main()
