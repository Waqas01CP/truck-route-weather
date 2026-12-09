"""Route weather risk: classification, checkpoints, scoring and ranking.

Plain Python with no web framework or network access: it takes route
geometry, progress entries and hourly forecasts, and returns plain data.
"""
from .bands import Conditions, Level, assess_conditions, classify_rain, classify_snow, \
    classify_wind, wind_level_with_load

__all__ = [
    "Conditions", "Level", "assess_conditions", "classify_rain", "classify_snow",
    "classify_wind", "wind_level_with_load",
]
