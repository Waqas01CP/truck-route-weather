"""Choosing the forecast hour for a checkpoint's arrival time.

Hourly forecasts are stamped on the hour in UTC. Rain, showers and snowfall
at hour T are totals over the preceding hour, (T - 1 h, T]; wind at hour T is
the speed at that instant. So for an arrival time (ETA):

* precipitation comes from the record whose preceding hour contains the ETA:
  the ETA rounded up to the hour (an ETA exactly on the hour uses that hour);
* wind comes from the hour nearest the ETA (exactly half past goes to the
  later hour).

Rain rate is rain plus showers, since rain alone excludes convective showers.
Snow rate is snowfall in inches of snow.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

HOUR = timedelta(hours=1)

# Forecast values carry 3 decimals; rounding the rain + showers sum removes
# binary floating-point error (0.07 + 0.03 would otherwise fall below 0.10).
RATE_DECIMALS = 6


class ForecastUnavailable(ValueError):
    """The forecast does not cover a checkpoint's arrival time."""


def _utc(moment: datetime, name: str) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError(f"{name} must carry a time zone")
    return moment.astimezone(timezone.utc)


def _floor_hour(moment: datetime) -> datetime:
    return moment.replace(minute=0, second=0, microsecond=0)


def precipitation_hour(eta: datetime) -> datetime:
    eta = _utc(eta, "arrival time")
    floor = _floor_hour(eta)
    return floor if eta == floor else floor + HOUR


def wind_hour(eta: datetime) -> datetime:
    eta = _utc(eta, "arrival time")
    floor = _floor_hour(eta)
    return floor + HOUR if eta - floor >= HOUR / 2 else floor


@dataclass(frozen=True)
class HourlyForecast:
    """One location's hourly forecast: wind in mph, precipitation in inches."""

    times: Sequence[datetime]
    wind_mph: Sequence[Optional[float]]
    rain_in: Sequence[Optional[float]]
    showers_in: Sequence[Optional[float]]
    snowfall_in: Sequence[Optional[float]]
    _index: dict = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        n = len(self.times)
        if not all(len(s) == n for s in (self.wind_mph, self.rain_in, self.showers_in,
                                          self.snowfall_in)):
            raise ValueError("every hourly series must have one value per time")
        index = {}
        for i, t in enumerate(self.times):
            t = _utc(t, "forecast time")
            if t != _floor_hour(t):
                raise ValueError(f"forecast time {t.isoformat()} is not on the hour")
            index[t] = i
        object.__setattr__(self, "_index", index)

    def value(self, series: Sequence[Optional[float]], hour: datetime, name: str) -> float:
        i = self._index.get(hour)
        value = None if i is None else series[i]
        if value is None:
            raise ForecastUnavailable(f"no {name} forecast for {hour.isoformat()}")
        return value


@dataclass(frozen=True)
class Reading:
    """The weather a checkpoint is scored on, and the forecast hours it came from."""

    wind_mph: float
    rain_in_per_hr: float
    snow_in_per_hr: float
    precipitation_hour: datetime
    wind_hour: datetime


def reading_at(forecast: HourlyForecast, eta: datetime) -> Reading:
    p_hour = precipitation_hour(eta)
    w_hour = wind_hour(eta)
    rain = forecast.value(forecast.rain_in, p_hour, "rain")
    showers = forecast.value(forecast.showers_in, p_hour, "showers")
    return Reading(
        wind_mph=forecast.value(forecast.wind_mph, w_hour, "wind"),
        rain_in_per_hr=round(rain + showers, RATE_DECIMALS),
        snow_in_per_hr=forecast.value(forecast.snowfall_in, p_hour, "snowfall"),
        precipitation_hour=p_hour,
        wind_hour=w_hour,
    )
