"""Synthetic routes and forecasts for the tests."""
import math
from datetime import datetime, timedelta, timezone

from risk.forecast import HourlyForecast
from risk.geometry import ProgressEntry

MILE_M = 1609.344
# Along a meridian, one degree of latitude on a sphere of radius R is R * pi / 180.
M_PER_DEGREE = 6_371_008.8 * math.pi / 180
START_LAT, LON = 35.0, -100.0


def meridian_route(miles, step_mi=1.0, mph=60.0):
    """A straight north-south route of a known length, at a constant speed.

    Returns (points, progress) with progress entries only at the origin and
    the destination.
    """
    length_m = miles * MILE_M
    n = max(2, int(math.ceil(miles / step_mi)) + 1)
    points = [(START_LAT + (length_m * i / (n - 1)) / M_PER_DEGREE, LON) for i in range(n)]
    progress = [ProgressEntry(0, 0.0, 0.0),
                ProgressEntry(n - 1, length_m, miles / mph * 3600)]
    return points, progress


def lat_at_mile(mile):
    return START_LAT + mile * MILE_M / M_PER_DEGREE


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def forecast(start, hours, wind=0.0, rain=0.0, showers=0.0, snow=0.0):
    """Constant hourly forecast starting at `start` for `hours` hours."""
    times = [start + timedelta(hours=h) for h in range(hours)]
    return HourlyForecast(times=times, wind_mph=[wind] * hours, rain_in=[rain] * hours,
                          showers_in=[showers] * hours, snowfall_in=[snow] * hours)
