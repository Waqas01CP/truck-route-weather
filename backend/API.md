# Backend API

JSON over HTTPS. Every call is stateless: the server keeps nothing between
requests. Times are ISO 8601; the server works in UTC and returns the origin's
UTC offset so the client can show local times.

The client calls `routes` first and draws the routes as soon as they arrive,
then calls `risk` and `heatmap` in parallel. `risk` and `heatmap` are not
built yet; their contract will be added here.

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

Send the checkpoints back unchanged to `risk`; its scoring uses `mile`,
`miles` and `t` at full precision.
