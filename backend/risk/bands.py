"""Risk levels and the classification rules of the assessment's risk table.

The table's printed bands share boundary values (rain 0.25, snow 1.0, ...)
and leave gaps for decimal wind readings (34 to 35 mph). Here every possible
reading falls in exactly one band:

* Rain and snow: a boundary value belongs to the lower band, matching the
  table's ">1.00" and ">3.0" for No Travel.
* Wind: a boundary value belongs to the higher band, matching the table's
  ">=55 mph" for No Travel.

The load rule raises only the wind level. A checkpoint's level is the worst
of its wind, rain and snow levels; conditions do not compound.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum


class Level(IntEnum):
    """Risk level. The integer value is the score used for average risk."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return _LABELS[self]


_LABELS = {
    Level.LOW: "Low",
    Level.MODERATE: "Moderate",
    Level.HIGH: "High",
    Level.SEVERE: "Severe",
    Level.NO_TRAVEL: "No Travel",
}

# Rain, inches per hour. Low below 0.10; each other band includes its upper bound.
RAIN_MODERATE_FROM_IN = 0.10
RAIN_MODERATE_TO_IN = 0.25
RAIN_HIGH_TO_IN = 0.50
RAIN_SEVERE_TO_IN = 1.00

# Snow, inches of snow per hour. Low below 0.5; each other band includes its upper bound.
SNOW_MODERATE_FROM_IN = 0.5
SNOW_MODERATE_TO_IN = 1.0
SNOW_HIGH_TO_IN = 2.0
SNOW_SEVERE_TO_IN = 3.0

# Wind, mph. Each band includes its lower bound.
WIND_MODERATE_FROM_MPH = 25.0
WIND_HIGH_FROM_MPH = 35.0
WIND_SEVERE_FROM_MPH = 45.0
WIND_NO_TRAVEL_FROM_MPH = 55.0

# Load rule, cargo weight in pounds. Strictly greater than: a load of exactly
# 30,000 or 40,000 lb does not trigger the rule.
LOAD_NO_TRAVEL_ABOVE_LB = 30_000
LOAD_SEVERE_ABOVE_LB = 40_000


def _reading(value: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number, got {value!r}")
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    if value < 0:
        raise ValueError(f"{name} cannot be negative, got {value!r}")
    return float(value)


def classify_rain(rate_in_per_hr: float) -> Level:
    rate = _reading(rate_in_per_hr, "rain rate")
    if rate < RAIN_MODERATE_FROM_IN:
        return Level.LOW
    if rate <= RAIN_MODERATE_TO_IN:
        return Level.MODERATE
    if rate <= RAIN_HIGH_TO_IN:
        return Level.HIGH
    if rate <= RAIN_SEVERE_TO_IN:
        return Level.SEVERE
    return Level.NO_TRAVEL


def classify_snow(rate_in_per_hr: float) -> Level:
    rate = _reading(rate_in_per_hr, "snow rate")
    if rate < SNOW_MODERATE_FROM_IN:
        return Level.LOW
    if rate <= SNOW_MODERATE_TO_IN:
        return Level.MODERATE
    if rate <= SNOW_HIGH_TO_IN:
        return Level.HIGH
    if rate <= SNOW_SEVERE_TO_IN:
        return Level.SEVERE
    return Level.NO_TRAVEL


def classify_wind(speed_mph: float) -> Level:
    speed = _reading(speed_mph, "wind speed")
    if speed < WIND_MODERATE_FROM_MPH:
        return Level.LOW
    if speed < WIND_HIGH_FROM_MPH:
        return Level.MODERATE
    if speed < WIND_SEVERE_FROM_MPH:
        return Level.HIGH
    if speed < WIND_NO_TRAVEL_FROM_MPH:
        return Level.SEVERE
    return Level.NO_TRAVEL


def wind_level_with_load(speed_mph: float, load_lb: float) -> Level:
    """Wind level after the load rule.

    45 to <55 mph with a load over 30,000 lb is No Travel; 35 to <45 mph with
    a load over 40,000 lb is Severe; 55 mph and above is No Travel for any load
    (already true of the wind level itself).
    """
    load = _reading(load_lb, "load weight")
    level = classify_wind(speed_mph)
    if level == Level.SEVERE and load > LOAD_NO_TRAVEL_ABOVE_LB:
        return Level.NO_TRAVEL
    if level == Level.HIGH and load > LOAD_SEVERE_ABOVE_LB:
        return Level.SEVERE
    return level


@dataclass(frozen=True)
class Conditions:
    """Levels at one checkpoint: each condition, and the overall (worst) level."""

    wind: Level
    rain: Level
    snow: Level

    @property
    def overall(self) -> Level:
        return max(self.wind, self.rain, self.snow)


def assess_conditions(wind_mph: float, rain_in_per_hr: float, snow_in_per_hr: float,
                      load_lb: float) -> Conditions:
    return Conditions(
        wind=wind_level_with_load(wind_mph, load_lb),
        rain=classify_rain(rain_in_per_hr),
        snow=classify_snow(snow_in_per_hr),
    )
