"""The risk call: weather at every checkpoint, levels, route summaries and the
ranking for each spacing.

A spacing is scored only when every checkpoint of every route has its
weather; otherwise the spacing carries an explicit state (pending, failed,
beyond the forecast, or weather missing) and no levels at all, so a level is
never shown without the weather behind it.

Weather the client already holds from an earlier answer (the `weather`
field, returned while anything is pending) is reused, so a retry after the
allowance resets pays only for what is still missing.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from risk.bands import Level
from risk.forecast import ForecastUnavailable, precipitation_hour, wind_hour
from risk.geometry import Checkpoint
from risk.ranking import assess_checkpoints, rank_routes, ranking_key, summarize

from . import clock, signing, weather
from .timing import stage

SPACINGS = (10, 25, 50)
LEVEL_LABELS = [level.label for level in Level]


def _priority(selected: int) -> list[int]:
    return [selected] + [s for s in SPACINGS if s != selected]


def plan(routes: list[dict], departure: datetime, selected: int) -> list[weather.Need]:
    """Locations and hours needed, in priority order: the selected spacing first."""
    needs: dict = {}
    for spacing in _priority(selected):
        for route in routes:
            for c in route["checkpoints"][spacing]:
                eta = departure + timedelta(seconds=c["t"])
                hours = (precipitation_hour(eta), wind_hour(eta))
                loc = (c["lat"], c["lon"])
                need = needs.get(loc)
                if need is None:
                    needs[loc] = weather.Need(loc, min(hours), max(hours))
                else:
                    need.first, need.last = min(need.first, *hours), max(need.last, *hours)
    return list(needs.values())


def _route_checkpoints(route: dict, spacing: int) -> list[Checkpoint]:
    return [Checkpoint(index=i, lat=c["lat"], lon=c["lon"], mile=c["mile"], miles_counted=c["miles"],
                       travel_time_s=c["t"]) for i, c in enumerate(route["checkpoints"][spacing])]


REASON_KEYS = ("no_travel", "severe_miles", "high_miles", "average_risk", "travel_time")


def _values(s) -> tuple:
    return (s.has_no_travel, round(s.severe_miles, 3), round(s.high_miles, 3), round(s.average_risk, 4),
            s.travel_time_s)


def reasons(routes: list[dict], summaries: list, order: tuple) -> list[dict]:
    """Why the first route leads each other route, in ranking order.

    For every other route: `key` is the first of REASON_KEYS on which the two
    differ at the ranking's comparison steps, with both values; `tie` when they
    differ on none (the provider's order decides). One route: `only_route`."""
    if len(order) < 2:
        return [{"key": "only_route"}]
    best = summaries[order[0]]
    out = []
    for other_index in order[1:]:
        other = summaries[other_index]
        entry = {"key": "tie", "other_id": routes[other_index]["id"]}
        for name, a, b, va, vb in zip(REASON_KEYS, ranking_key(best), ranking_key(other),
                                      _values(best), _values(other)):
            if a != b:
                entry = {"key": name, "recommended": va, "other": vb, "other_id": routes[other_index]["id"]}
                break
        out.append(entry)
    return out


def _score(routes: list[dict], spacing: int, series: dict, departure: datetime, load_lb: float,
           forecasts_by_location: dict) -> dict:
    out_routes, summaries = [], []
    for route in routes:
        checkpoints = _route_checkpoints(route, spacing)
        forecasts = []
        for c in checkpoints:
            loc = (c.lat, c.lon)
            if loc not in forecasts_by_location:  # one forecast per location, shared by spacings
                forecasts_by_location[loc] = series[loc].forecast()
            forecasts.append(forecasts_by_location[loc])
        assessed = assess_checkpoints(checkpoints, forecasts, departure, load_lb)
        summary = summarize(assessed)
        summaries.append(summary)
        out_routes.append({
            "id": route["id"],
            "summary": {
                "distance_mi": round(summary.distance_mi, 3),
                "travel_time_s": summary.travel_time_s,
                "miles_by_level": [round(summary.miles_by_level[level], 3) for level in Level],
                "average_risk": round(summary.average_risk, 4),
                "no_travel": summary.has_no_travel,
            },
            "checkpoints": [{
                "mile": round(a.checkpoint.mile, 3),
                "eta": clock.iso(a.eta),
                "wind_mph": a.reading.wind_mph,
                "rain_in": a.reading.rain_in_per_hr,
                "snow_in": a.reading.snow_in_per_hr,
                "levels": [int(a.conditions.wind), int(a.conditions.rain), int(a.conditions.snow)],
                "level": int(a.level),
            } for a in assessed],
        })
    ranking = rank_routes(summaries)
    recommended = None if ranking.recommended is None else routes[ranking.recommended]["id"]
    result = {
        "state": "scored",
        "routes": out_routes,
        "ranking": {"order": [routes[i]["id"] for i in ranking.order], "recommended": recommended,
                    "reasons": None if recommended is None else reasons(routes, summaries, ranking.order)},
    }
    if recommended is None:
        result["notice"] = {"code": "all_no_travel",
                            "message": "No route is safe at this departure time: every route has a "
                                       "No Travel checkpoint."}
    return result


def _first_beyond(routes, spacing, departure, first_hour, last_hour):
    for route in routes:
        for c in route["checkpoints"][spacing]:
            eta = departure + timedelta(seconds=c["t"])
            if wind_hour(eta) < first_hour or precipitation_hour(eta) > last_hour:
                return c, eta
    return None


def assess(request, routes: list[dict], departure: datetime, load_lb: float, selected: int,
           held: dict) -> dict:
    """`held` maps location to weather.Series the client sent back."""
    now = clock.now_utc()
    first_hour, last_hour = weather.horizon(now)
    with stage(request, "plan"):
        # Hours outside the forecast are never asked for; the spacings whose
        # arrivals need them are reported as beyond the forecast below.
        needs = []
        for need in plan(routes, departure, selected):
            first, last = max(need.first, first_hour), min(need.last, last_hour)
            if first <= last:
                needs.append(weather.Need(need.location, first, last))
        series = {}
        to_fetch = []
        for need in needs:
            have = held.get(need.location)
            if have is not None and have.covers(need.first, need.last):
                series[need.location] = have
            else:
                to_fetch.append(need)
    with stage(request, "openmeteo"):
        fetched = weather.fetch(to_fetch)
    series.update(fetched.series)
    pending, failed = set(fetched.pending), set(fetched.failed)

    spacings, notices = {}, []
    forecasts_by_location: dict = {}
    with stage(request, "score"):
        for spacing in SPACINGS:
            locs = {(c["lat"], c["lon"]) for r in routes for c in r["checkpoints"][spacing]}
            outside = _first_beyond(routes, spacing, departure, first_hour, last_hour)
            if outside:
                c, eta = outside
                spacings[str(spacing)] = {
                    "state": "beyond_forecast",
                    "message": f"The arrival at mile {c['mile']:.0f} ({clock.iso(eta)}) is outside the "
                               f"{weather.FORECAST_DAYS}-day weather forecast, so this trip cannot be scored.",
                }
            elif locs & failed:
                spacings[str(spacing)] = {
                    "state": "failed",
                    "message": f"{fetched.error} Weather for this spacing is not available; try again.",
                    "missing": len(locs & failed),
                    **_cause(fetched),
                }
            elif locs & pending:
                spacings[str(spacing)] = {
                    "state": "pending",
                    "message": "More weather is loading; the weather service allows a limited "
                               "number of locations per minute.",
                    "missing": len(locs - set(series)),
                    "retry_at": clock.iso(fetched.retry_at),
                }
            elif not locs <= set(series):
                spacings[str(spacing)] = {
                    "state": "weather_missing",
                    "message": "Weather for part of this trip was not returned; try again.",
                    "missing": len(locs - set(series)),
                }
            else:
                try:
                    spacings[str(spacing)] = _score(routes, spacing, series, departure, load_lb,
                                                    forecasts_by_location)
                except ForecastUnavailable as exc:
                    spacings[str(spacing)] = {
                        "state": "weather_missing",
                        "message": f"The weather service has no value for part of this trip ({exc}).",
                    }

    if len(routes) < 3:
        notices.append({"code": "fewer_routes",
                        "message": f"Only {len(routes)} distinct truck route{'s' if len(routes) != 1 else ''} "
                                   "found for this trip."})
    if pending:
        notices.append({"code": "weather_pending",
                        "message": f"Weather for {len(pending)} more location{'s' if len(pending) != 1 else ''} "
                                   f"loads after {clock.iso(fetched.retry_at)}.",
                        "retry_at": clock.iso(fetched.retry_at)})
    if failed:
        notices.append({"code": "weather_failed", "message": fetched.error, **_cause(fetched)})

    body = {
        "levels": LEVEL_LABELS,
        "selected_spacing": selected,
        "spacings": spacings,
        "notices": notices,
        "weather_calls": fetched.calls,
    }
    body["outstanding"] = len(pending | failed)  # checkpoint locations still without weather
    if pending:
        body["retry_at"] = clock.iso(fetched.retry_at)
    if pending or failed:
        # What was fetched comes back, so a retry pays only for what is missing.
        body["weather"] = [_held_json(n, series[n.location]) for n in needs if n.location in series]
        body["weather_signature"] = signing.sign("weather", body["weather"])
    return body


def _cause(fetched: weather.FetchResult) -> dict:
    """The used-up allowance and when it may clear, when that is why weather failed."""
    if not fetched.cause:
        return {}
    return {"cause": fetched.cause, "retry_after": clock.iso(fetched.retry_after)}


def _held_json(need: weather.Need, s: weather.Series) -> dict:
    w = s.window(need.first, need.last)
    return {"lat": need.location[0], "lon": need.location[1], "start": clock.iso(w.start),
            "wind": w.wind, "rain": w.rain, "showers": w.showers, "snow": w.snow}
