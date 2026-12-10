# Backend API

JSON over HTTPS. Every call is stateless: the server keeps nothing between
requests. Times are ISO 8601; the server works in UTC and returns the origin's
UTC offset so the client can show local times.

The client calls `routes` first and draws the routes as soon as they arrive,
then `risk` and `heatmap` (see "Calling order" below). Weather comes from a
service that allows a fixed number of locations per minute; when that runs
out, the answer says what is still loading and when to ask again. Nothing is
ever dropped silently: every part of an answer is either complete or carries
an explicit state.

Every response carries a `Server-Timing` header with the time spent in each
stage, for example `tomtom;dur=4281.5, parse;dur=7.2, checkpoints;dur=171.3,
total;dur=4466.3` (milliseconds).

## Errors

Every error has one shape, with a message written to be shown to the driver:

```json
{"error": {"code": "invalid_input", "message": "origin: This place is outside the United States.",
           "fields": {"origin": {"non_field_errors": ["This place is outside the United States."]}}}}
```

| HTTP | code | When |
|---|---|---|
| 400 | `invalid_input` | A field is missing or invalid, or the body is not JSON (`fields` lists the fields) |
| 400 | `departure_in_past` | The departure is in the past at the origin |
| 422 | `no_route` | No truck route exists between the two places |
| 500 | `not_configured` | The server has no routing key |
| 502 | `provider_error`, `provider_unreachable` | The routing or place service failed or could not be reached |
| 503 | `provider_busy` | The routing or place service is rate limiting; try again in a minute |
| 504 | `provider_timeout` | The routing or place service did not answer in time |

## GET /api/places?q=

Suggestions for the origin and destination fields, for type-ahead input: up
to 6 US places a route can start or end at (cities, neighbourhoods, postal
areas, addresses, streets). Cross streets, states, counties and the country
are left out. `q` is 2 to 120 characters.

```json
{"places": [
  {"label": "Denver, CO", "lat": 39.73845, "lon": -104.98485, "kind": "Municipality"},
  {"label": "Denver, NC", "lat": 35.53195, "lon": -81.03036, "kind": "Municipality"}
]}
```

## POST /api/routes

Request:

```json
{
  "origin": {"lat": 41.5868, "lon": -93.625},
  "destination": {"lat": 41.2565, "lon": -95.9345},
  "departure": "2026-12-09T19:00",
  "load_lb": 40000
}
```

| Field | Rule |
|---|---|
| `origin`, `destination` | Inside the United States (a simplified outline; places within a few kilometres of a land border can be misjudged); not the same point |
| `departure` | The origin's local date and time, `YYYY-MM-DDTHH:MM` or with `:SS`, no time zone. It must not be in the past at the origin and must be within 16 days (the weather forecast's reach) |
| `load_lb` | Cargo weight in pounds, a positive number |

The server asks the routing provider for truck routes (commercial vehicle,
weight = load + 30,800 lb empty tractor-trailer, up to 2 alternatives). When
fewer than 3 routes come back, it makes one more request for an
economy-optimised route and keeps it only if at most 90% of its length lies
within 100 m of the routes already found.

Response (abridged: one route, two checkpoints, two line points):

```json
{
  "departure": {"local": "2026-12-09T19:00:00-06:00", "utc": "2026-12-10T01:00:00Z",
                "utc_offset_minutes": -360},
  "vehicle_weight_kg": 32114,
  "spacings_mi": [10, 25, 50],
  "routes": [
    {
      "id": "r0",
      "source": "primary",
      "distance_mi": 134.793,
      "travel_time_s": 7173,
      "traffic_delay_s": 0,
      "arrival": "2026-12-09T20:59:33-06:00",
      "line": [[41.58681, -93.62497], [41.59623, -93.62567]],
      "checkpoints": {
        "10": [
          {"lat": 41.58681, "lon": -93.62497, "mile": 0.0, "miles": 0.0, "t": 0,
           "eta": "2026-12-10T01:00:00Z"},
          {"lat": 41.59209, "lon": -93.80462, "mile": 10.0, "miles": 10.0, "t": 708.921,
           "eta": "2026-12-10T01:11:48Z"}
        ],
        "25": [],
        "50": []
      }
    }
  ],
  "notices": [{"code": "fewer_routes", "message": "Only 2 distinct truck routes found for this trip."}]
}
```

| Field | Meaning |
|---|---|
| `departure.utc_offset_minutes` | The origin's offset at departure; show every time in this offset with the origin's zone |
| `routes` | 1 to 3 routes, in the provider's order; `source` is `primary`, `alternative` or `eco` |
| `line` | The route thinned for drawing: no dropped point lies more than 50 m from the line |
| `checkpoints[spacing]` | For 10, 25 and 50 miles: the origin, a checkpoint every N miles, and the destination |
| `mile` | Distance from the origin, in the provider's road miles |
| `miles` | Miles since the previous checkpoint (0 at the origin); they sum to the route's length |
| `t` | Seconds from departure, interpolated between the provider's progress points |
| `eta` | Departure plus `t`, in UTC |
| `notices` | `fewer_routes` when fewer than 3 distinct routes exist |
| `weather_plan` | How many weather locations the next two calls need; see "Calling order" |

```json
"weather_plan": {"checkpoint_locations": 44, "heatmap_cells": 11,
                 "allowance_per_minute": 600, "heatmap_after_risk": false}
```

Send the checkpoints back unchanged to `risk`; its scoring uses `mile`,
`miles` and `t` at full precision.

## Calling order

1. `routes`; draw the routes.
2. If `weather_plan.heatmap_after_risk` is false, call `risk` and `heatmap`
   together, sending `reserve: weather_plan.checkpoint_locations` with the
   heatmap so it leaves the allowance to checkpoints first. If it is true,
   call `risk` first and `heatmap` (with `reserve: 0`) once `risk` has nothing
   outstanding.
3. While anything is `pending`, show it as loading with its `retry_at`; at
   that time call again with the same body plus what the previous answer
   returned (`weather` for risk, `held` for heatmap, and for the heatmap
   `reserve: <risk.outstanding>`). Only the missing part is fetched.

## POST /api/risk

Weather at every checkpoint, levels, route summaries, and the ranking and
recommendation for each spacing. Request:

```json
{
  "departure_utc": "2026-12-10T01:00:00Z",
  "load_lb": 40000,
  "selected_spacing": 10,
  "routes": [{"id": "r0", "checkpoints": {"10": [], "25": [], "50": []}}],
  "weather": []
}
```

| Field | Rule |
|---|---|
| `departure_utc` | `departure.utc` from `routes` |
| `load_lb` | The load, a positive number of pounds (the load rule uses it) |
| `selected_spacing` | 10, 25 or 50: its checkpoints get weather first |
| `routes` | 1 to 3 routes: `id` and `checkpoints` exactly as `routes` returned them (2 to 1,500 per spacing) |
| `weather` | Optional: the `weather` array of the previous answer, on a retry |

Response (values from a test with a known allowance and synthetic weather;
abridged to one route and two checkpoints):

```json
{
  "levels": ["Low", "Moderate", "High", "Severe", "No Travel"],
  "selected_spacing": 10,
  "spacings": {
    "10": {
      "state": "scored",
      "routes": [{
        "id": "r0",
        "summary": {"distance_mi": 134.793, "travel_time_s": 7173.0,
                    "miles_by_level": [134.793, 0.0, 0.0, 0.0, 0.0],
                    "average_risk": 0.0, "no_travel": false},
        "checkpoints": [
          {"mile": 0.0, "eta": "2026-12-10T01:00:00Z", "wind_mph": 12.0, "rain_in": 0.02,
           "snow_in": 0.0, "levels": [0, 0, 0], "level": 0},
          {"mile": 10.0, "eta": "2026-12-10T01:11:48Z", "wind_mph": 12.0, "rain_in": 0.02,
           "snow_in": 0.0, "levels": [0, 0, 0], "level": 0}
        ]
      }],
      "ranking": {"order": ["r0", "r1", "r2"], "recommended": "r0",
                  "reasons": [{"key": "travel_time", "recommended": 7173.0, "other": 7458.0, "other_id": "r1"},
                              {"key": "travel_time", "recommended": 7173.0, "other": 11327.0, "other_id": "r2"}]}
    },
    "25": {"state": "pending", "missing": 8, "retry_at": "2026-12-09T12:00:40Z",
           "message": "More weather is loading; the weather service allows a limited number of locations per minute."},
    "50": {"state": "scored"}
  },
  "notices": [{"code": "weather_pending", "retry_at": "2026-12-09T12:00:40Z",
               "message": "Weather for 8 more locations loads after 2026-12-09T12:00:40Z."}],
  "weather_calls": 36,
  "outstanding": 8,
  "retry_at": "2026-12-09T12:00:40Z",
  "weather": [{"lat": 41.58681, "lon": -93.62497, "start": "2026-12-10T01:00:00Z",
               "wind": [12.0], "rain": [0.02], "showers": [0.0], "snow": [0.0]}]
}
```

A spacing has exactly one `state`:

| state | Meaning | Fields |
|---|---|---|
| `scored` | Every checkpoint of every route has its weather | `routes`, `ranking`, and `notice` `all_no_travel` when every route has a No Travel checkpoint (then `recommended` is null) |
| `pending` | Some checkpoints wait for the weather allowance | `missing`, `retry_at`, `message` |
| `failed` | The weather service failed | `missing`, `message` |
| `beyond_forecast` | An arrival lies outside the 16-day forecast | `message` |
| `weather_missing` | The weather service returned no value for a needed hour | `message` |

Only `scored` spacings carry levels, so a level never appears without the
weather behind it.

| Field | Meaning |
|---|---|
| `levels` | Labels for level numbers 0 to 4 |
| checkpoint `wind_mph`, `rain_in`, `snow_in` | Sustained wind at the hour nearest the arrival; rain plus showers and snowfall (inches of snow) of the hour containing the arrival |
| checkpoint `levels` | Wind (after the load rule), rain and snow levels; `level` is the worst |
| `summary.miles_by_level` | Miles at Low, Moderate, High, Severe, No Travel (each checkpoint counts the miles since the previous one) |
| `summary.average_risk` | Mile-weighted mean of the levels (0 to 4) |
| `ranking.order` | Route ids, best first: no No Travel, fewest Severe miles, fewest High miles, lowest average, shortest time |
| `ranking.recommended` | The first route, or null when every route has a No Travel checkpoint |
| `ranking.reasons` | Why the recommended route leads each other route, in ranking order: `key` is the first preference on which they differ (`no_travel`, `severe_miles`, `high_miles`, `average_risk`, `travel_time`), with the values `recommended` and `other` and the other route's `other_id`; `tie` when they differ on none (the routing service's order decides); one entry `only_route` for one route; null when nothing is recommended |
| `outstanding` | Checkpoint locations still without weather |
| `retry_at`, `weather` | `retry_at` while anything is pending: when to ask again. `weather` while anything is pending or failed: what to send back, so a retry pays only for what is missing |
| `notices` | `fewer_routes`, `weather_pending` (with `retry_at`), `weather_failed` |

## POST /api/heatmap

The combined risk level, with the load rule, on 0.5 degree cells the routes
pass through, for each hour from the current UTC hour to 48 hours later.
Request:

```json
{"lines": [[[41.58681, -93.62497], [41.59623, -93.62567]]], "load_lb": 40000, "reserve": 44, "held": {}}
```

| Field | Rule |
|---|---|
| `lines` | The routes' `line` arrays from `routes` (1 to 3) |
| `load_lb` | As for `risk` |
| `reserve` | Checkpoint locations still to fetch; the heatmap uses only the allowance above it |
| `held` | Optional: the `held` object of the previous answer, on a retry |

Response (from a test with an allowance of 3 locations; arrays abridged):

```json
{
  "levels_legend": ["Low", "Moderate", "High", "Severe", "No Travel"],
  "cell_deg": 0.5,
  "cells": [[41.75, -93.75], [41.75, -94.25]],
  "start": "2026-12-09T12:00:00Z",
  "hours": ["2026-12-09T12:00:00Z", "2026-12-09T13:00:00Z"],
  "levels": ["000--------", "000--------"],
  "loaded": 3,
  "total": 11,
  "weather_calls": 3,
  "state": "pending",
  "retry_at": "2026-12-09T12:00:40Z",
  "message": "Weather for 8 more areas loads after 2026-12-09T12:00:40Z.",
  "held": {"start": "2026-12-09T12:00:00Z", "cells": {"83,-188": "0000000000000000000000000000000000000000000000000"}}
}
```

| Field | Meaning |
|---|---|
| `cells` | Cell centres, in order along the routes |
| `hours` | 49 UTC hours; show them in the origin's local time using `departure.utc_offset_minutes` |
| `levels[h]` | One character per cell for hour `h`: `0` to `4` for Low to No Travel, `-` still loading, `?` no value from the weather service |
| `state` | `complete`, `pending` (with `retry_at`, `message`) or `failed` (with `message`) |
| `notice` | `weather_missing` when any cell-hour is `?` |

The level at hour T uses the wind at T and the rain, showers and snowfall of
the hour ending at T.
