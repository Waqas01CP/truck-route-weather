"""Route weather risk: classification, checkpoints, scoring and ranking.

Plain Python with no web framework or network access: it takes route
geometry, progress entries and hourly forecasts, and returns plain data.
"""
from .bands import (
    Conditions,
    Level,
    assess_conditions,
    classify_rain,
    classify_snow,
    classify_wind,
    wind_level_with_load,
)
from .forecast import ForecastUnavailable, HourlyForecast, Reading, precipitation_hour, reading_at, wind_hour
from .geometry import (
    Checkpoint,
    ProgressEntry,
    RouteDataError,
    build_checkpoints,
    checkpoint_distances_m,
    cumulative_distances_m,
    haversine_m,
    travel_time_at,
)
from .ranking import AssessedCheckpoint, Ranking, RouteSummary, assess_checkpoints, rank_routes, ranking_key, summarize

__all__ = [
    "AssessedCheckpoint", "Checkpoint", "Conditions", "ForecastUnavailable", "HourlyForecast",
    "Level", "ProgressEntry", "Ranking", "Reading", "RouteDataError", "RouteSummary",
    "assess_checkpoints", "assess_conditions", "build_checkpoints", "checkpoint_distances_m",
    "classify_rain", "classify_snow", "classify_wind", "cumulative_distances_m", "haversine_m",
    "precipitation_hour", "rank_routes", "ranking_key", "reading_at", "summarize",
    "travel_time_at", "wind_hour", "wind_level_with_load",
]
