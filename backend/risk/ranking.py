"""Scoring a route's checkpoints, summarising the route, and ranking routes.

Ranking follows the assessment's order of preference, strictly:

1. any route with a No Travel checkpoint ranks below every route without one;
2. fewest Severe miles;
3. fewest High miles;
4. lowest average risk (Low 0 to No Travel 4, weighted by miles);
5. shortest travel time.

Each value is compared after rounding to the step below, so floating-point
noise cannot decide between two routes. Routes that tie on everything keep
the provider's order. A route with a No Travel checkpoint is never
recommended; if every route has one, none is.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

from .bands import Conditions, Level, assess_conditions
from .forecast import ForecastUnavailable, HourlyForecast, Reading, reading_at
from .geometry import Checkpoint

# Comparison steps for ranking: values equal to within a step tie, and the
# next preference decides.
MILES_STEP = 0.001
AVERAGE_RISK_STEP = 0.0001
TRAVEL_TIME_STEP_S = 0.1


@dataclass(frozen=True)
class AssessedCheckpoint:
    checkpoint: Checkpoint
    eta: datetime
    reading: Reading
    conditions: Conditions

    @property
    def level(self) -> Level:
        return self.conditions.overall


def assess_checkpoints(checkpoints: Sequence[Checkpoint], forecasts: Sequence[HourlyForecast],
                       departure: datetime, load_lb: float) -> list[AssessedCheckpoint]:
    """Score each checkpoint on the forecast for its location at its arrival time.

    forecasts[i] is the forecast at checkpoints[i]. Raises ForecastUnavailable
    when an arrival time falls outside the forecast.
    """
    if len(checkpoints) != len(forecasts):
        raise ValueError("one forecast is needed per checkpoint")
    if departure.tzinfo is None or departure.utcoffset() is None:
        raise ValueError("departure must carry a time zone")
    departure = departure.astimezone(timezone.utc)
    assessed = []
    for checkpoint, forecast in zip(checkpoints, forecasts):
        eta = departure + timedelta(seconds=checkpoint.travel_time_s)
        try:
            reading = reading_at(forecast, eta)
        except ForecastUnavailable as exc:
            raise ForecastUnavailable(
                f"the forecast does not cover the arrival at mile {checkpoint.mile:.1f} "
                f"({eta.isoformat(timespec='minutes')}): {exc}") from exc
        conditions = assess_conditions(reading.wind_mph, reading.rain_in_per_hr,
                                       reading.snow_in_per_hr, load_lb)
        assessed.append(AssessedCheckpoint(checkpoint, eta, reading, conditions))
    return assessed


@dataclass(frozen=True)
class RouteSummary:
    distance_mi: float
    travel_time_s: float
    miles_by_level: dict
    average_risk: float
    has_no_travel: bool

    @property
    def severe_miles(self) -> float:
        return self.miles_by_level[Level.SEVERE]

    @property
    def high_miles(self) -> float:
        return self.miles_by_level[Level.HIGH]


def summarize(assessed: Sequence[AssessedCheckpoint]) -> RouteSummary:
    if not assessed:
        raise ValueError("a route needs checkpoints")
    miles_by_level = {level: 0.0 for level in Level}
    for item in assessed:
        miles_by_level[item.level] += item.checkpoint.miles_counted
    distance = sum(item.checkpoint.miles_counted for item in assessed)
    if distance <= 0:
        raise ValueError("a route needs a length")
    weighted = sum(item.level.value * item.checkpoint.miles_counted for item in assessed)
    return RouteSummary(
        distance_mi=distance,
        travel_time_s=assessed[-1].checkpoint.travel_time_s,
        miles_by_level=miles_by_level,
        average_risk=weighted / distance,
        has_no_travel=any(item.level == Level.NO_TRAVEL for item in assessed),
    )


def _step(value: float, step: float) -> int:
    return round(value / step)


def ranking_key(summary: RouteSummary) -> tuple:
    return (
        summary.has_no_travel,
        _step(summary.severe_miles, MILES_STEP),
        _step(summary.high_miles, MILES_STEP),
        _step(summary.average_risk, AVERAGE_RISK_STEP),
        _step(summary.travel_time_s, TRAVEL_TIME_STEP_S),
    )


@dataclass(frozen=True)
class Ranking:
    order: tuple  # route indexes, best first
    recommended: Optional[int]  # None when every route has a No Travel checkpoint


def rank_routes(summaries: Sequence[RouteSummary]) -> Ranking:
    if not summaries:
        raise ValueError("there are no routes to rank")
    order = tuple(sorted(range(len(summaries)), key=lambda i: ranking_key(summaries[i])))
    best = order[0]
    recommended = None if summaries[best].has_no_travel else best
    return Ranking(order=order, recommended=recommended)
