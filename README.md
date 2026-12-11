# Truck Route Weather

A web app that helps a truck driver choose the safest route for a trip. Enter
an origin, a destination, a departure time and the load; the app finds up to
three truck routes, forecasts the weather at checkpoints along each route for
the time the truck will be there, scores every checkpoint for wind, rain and
snow with the load rule, and recommends a route. A heatmap shows the risk
along the corridor for 48 hours from the departure.

Live app: https://truck-route-weather-mu.vercel.app (backend API at
https://truck-route-weather-api.vercel.app).

Walkthrough (video): https://www.loom.com/share/2abd6d78b612403083ffb2e8076c15cd

## Using it

1. Type the origin and destination and choose each from the suggestions (US
   places only; ambiguous names such as Springfield show a list).
2. Set the departure as the local time at the origin, and the load in pounds.
3. Plan trip. The routes appear first; the weather and risk follow.
4. Choose the checkpoint spacing (every 10, 25 or 50 miles). The
   recommendation follows the spacing you choose and says which one it is for.
5. Select a route card, or click a route on the map, to highlight it: the map
   shows the route's summary (distance, time, miles at each level, average
   risk, No Travel, recommended or not) and the card lists its checkpoints.
   Select a checkpoint on the map or in the table to see its arrival time,
   wind, rain, snow and levels.
6. Turn on the weather heatmap and move the slider through the 48 hours from
   the departure (from now, once the departure has passed).

Every time, including arrivals at the destination, is shown in the origin's
local time with its UTC offset, for example "Fri 09:57 (UTC−8)", so the whole
trip reads in one zone.

## How risk is computed

**Checkpoints.** Each route gets a checkpoint at the origin, every N miles
along the road (N = 10, 25 and 50, all computed at once so switching is
instant) and at the destination. Each checkpoint counts the miles nearest to
it: half the gap back to the previous checkpoint and half the gap forward to
the next (the origin and the destination count their one half gap), so the
counted miles add up to the route's length. Weather is known only at the
checkpoints, so miles at a level are estimates at the spacing's resolution:
where the weather changes between two checkpoints, the estimate can be off by
up to half a spacing. A finer spacing resolves more, which is why the
recommendation can differ between spacings. Distances follow the routing
service's own road distance.

**Arrival time.** Departure plus the driving time to the checkpoint,
interpolated by distance between the routing service's progress points. The
driving time is the routing service's, with traffic, and includes no stops:
rest breaks and hours-of-service limits are not modelled, so on a trip longer
than a driver's shift the later checkpoints are reached later than shown. The
app says so next to every arrival time.

**Weather at a checkpoint.** From the hourly forecast at the checkpoint's exact
position:

- Rain rate is rain plus showers for the hour that contains the arrival (the
  forecast's rain excludes convective showers). An arrival exactly on the hour
  uses the hour ending then.
- Snow rate is snowfall in inches of snow for the same hour.
- Wind is the sustained wind at 10 m for the hour nearest the arrival (exactly
  half past takes the later hour). Gusts are not scored: the risk table names
  wind only.

**Levels.** The assessment's table, made continuous so every reading falls in
exactly one level. Rain and snow boundary values belong to the lower level
(matching the table's ">1.00" and ">3.0"); wind boundary values to the higher
(matching its "≥55").

| | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Rain (in/hr) | below 0.10 | 0.10 to 0.25 | above 0.25 to 0.50 | above 0.50 to 1.00 | above 1.00 |
| Snow (in/hr) | below 0.5 | 0.5 to 1.0 | above 1.0 to 2.0 | above 2.0 to 3.0 | above 3.0 |
| Wind (mph) | below 25 | 25 to below 35 | 35 to below 45 | 45 to below 55 | 55 and above |

**Load rule** (raises the wind level only): 45 to below 55 mph with a load over
30,000 lb is No Travel; 35 to below 45 mph with a load over 40,000 lb is
Severe; 55 mph and above is No Travel for any load. A load of exactly 30,000 or
40,000 lb does not trigger the rule. The load is the cargo weight entered.

**Checkpoint level.** The worst of its wind, rain and snow levels. Conditions
do not add up. Values are shown as scored (wind to at least 0.1 mph, rain and
snow to at least 0.001 in/hr, more digits when a value has them), so a shown
value never sits across a boundary from its level.

**Route summary.** Miles at each level (each checkpoint's counted miles), and
the average risk: Low 0, Moderate 1, High 2, Severe 3, No Travel 4, weighted by
miles.

**Ranking and recommendation.** Any route with a No Travel checkpoint ranks
below every route without one; then fewest Severe miles, fewest High miles,
lowest average risk, shortest travel time, strictly in that order. Miles are
compared to 0.001 mile, average risk to 0.0001 and time to 0.1 s, so
floating-point noise never decides; there is no wider tolerance, because it
would turn "no Severe miles" against "a few Severe miles" into a tie. The
reason shows its numbers with enough digits that two values which decided
never read as equal. A route with a No Travel checkpoint is marked "Do not
take this route" and is never recommended; if every route has one, nothing is
recommended and the app says no route is safe at that departure time, still
showing all routes. The reason shown names, for every other route, the first
preference on which the recommended route leads it, with both numbers.

## Assumptions and their sources

- **Vehicle weight sent to the routing service** is the load plus 30,800 lb,
  the empty weight of a five-axle tractor with a dry van semitrailer (3-S2)
  in the FHWA Comprehensive Truck Size and Weight Limits Study, Modal Shift
  Comparative Analysis report, chapter 3, table 4. The risk rules use the
  load alone, as the assessment says.
- **Time zones.** The departure is the origin's local time, because dispatch
  plans in local time; the routing service reads it in the origin's zone and
  reports the offset. Everything is computed in UTC and shown in the origin's
  local time.
- **Wind** is sustained wind, not gusts (above).
- **Driving time without stops** (above): the brief asks for the truck's
  estimated arrival, and the routing service gives driving time; rest breaks
  are not modelled.
- **Default departure** is tomorrow at 08:00 by the browser's calendar, in the
  field labelled as the origin's local time; change it as needed.
- **Load** has no upper limit, as the assessment sets none; the load rule
  applies above 30,000 and 40,000 lb. A load above 49,200 lb, with the
  assumed empty weight, exceeds the 80,000 lb federal gross limit, and the app
  does not warn about that.
- **Fewer than three routes.** When the routing service returns fewer than
  three truck routes, one more request asks for an economy route, kept only if
  at most 90% of its length lies within 100 m of the routes already found (the
  routing service's own alternatives overlapped by at most 85.7% in 48
  measured cases). Otherwise the app shows the routes that exist with a notice.
- **US only.** Places and routes are limited to the United States.

## Architecture

| Part | Choice | Why |
|---|---|---|
| Frontend | React 19, TypeScript, Vite, Material UI | The brief's stack; typed contract with the API |
| Map | MapLibre GL JS with OpenFreeMap tiles (OpenStreetMap data) | Drawn on the GPU, so the heatmap slider changes paint only; free tiles with no key |
| Backend | Django REST Framework, no database | Every request is answered from its inputs; nothing to store |
| Routing and places | TomTom Routing (truck mode) and Search | Truck routing with alternatives and progress points |
| Weather | Open-Meteo hourly forecast | Free, hourly, many locations per request |

The browser calls the backend in this order:

1. `POST /api/routes`: up to three truck routes, each with a line for drawing
   and checkpoints with arrival times for all three spacings. Routes are drawn
   as soon as this answers.
2. `POST /api/risk` and `POST /api/heatmap`: weather, levels, summaries and the
   ranking for every spacing; and the corridor heatmap, 49 hours from the
   departure's hour (or the current hour, once the departure has passed) on
   0.5 degree cells. Both run at once when they fit the weather allowance
   together; otherwise the heatmap waits for the checkpoints.

The routes call signs the checkpoints and lines it issues with the server's
secret key, and the two weather calls accept only those (and weather they
returned themselves for a retry), with sizes capped at about twice the
largest real plan. So a scripted request cannot spend the shared weather
allowance on made-up locations; it can still replay a real plan, which a
per-address rate limit would only partly stop on serverless hosting (each
instance keeps its own count). A plan's signature lasts 12 hours. A new plan
cancels the previous plan's requests, and every request has a time limit
with its own message.

`GET /api/places` suggests places as you type. The full contract, with every
field and state, is in [backend/API.md](backend/API.md).

## Weather allowance and pending weather

Open-Meteo's free service charges one call per location in a request and
allows 600 a minute, 5,000 an hour and 10,000 a day per address (its response
headers report the cost and what is left). A long trip needs up to about 650
checkpoint locations and up to about 200 heatmap cells.

The backend asks for the selected spacing's checkpoints first, then the other
spacings, then the heatmap, reading the allowance left from every response.
What cannot be fetched now is returned as pending with the time the allowance
resets. The page shows what is still loading and when, asks again at that
time by itself, and sends back the weather it already has so only the rest is
fetched. A spacing is scored only when every checkpoint on every route has its
weather, so a level is never shown without weather behind it. Failures,
arrivals beyond the 16-day forecast and missing values are shown as such, with
Try again where it can help.

The response headers report only the minute. When a refusal names the hourly,
daily or monthly limit, the weather is shown as failed with that cause and the
earliest time it may clear (the next hour, the next day in UTC, or the next
month), and the server stops asking until then. Automatic retries stop after
three tries in a row that load nothing new, and the page says why.

## Measured performance

Measured on 2026-12-10 in Microsoft Edge 158 on a laptop with Intel UHD
graphics, against the production build. Server timings come from each
response's `Server-Timing` header.

| Measure | Result | How |
|---|---|---|
| Routes visible, first scored spacing, everything (all three spacings scored and the heatmap complete); short trip, Des Moines to Omaha, 135 mi | 1.7 s, 3.8 s, 3.5 s | Browser automation, local backend, live services |
| Same, medium trip (Chicago to Kansas City, 533 mi) | 5.2 s, 6.6 s, 6.8 s | as above |
| Same, long trip (Los Angeles to Denver, 1,017 mi) | 10.3 s, 14.2 s, 14.1 s | as above |
| Share of server time in this app's own code | 0.3% to 8.7% per call; the rest is the routing and weather services | `Server-Timing` stages |
| Heatmap slider, 48 hour changes | 4.5 to 7.2 ms mean per change (max 14 ms), three runs; no network requests while sliding | Browser performance marks; request log |
| Spacing switch | map redraw 4 to 19 ms over three runs of six switches; no network requests | as above |
| Base map on first load | first drawn about 1.0 s, complete about 2.6 s after opening the page | MapLibre render and idle events |
| JavaScript and CSS, gzip | 180 KB app, 297 KB map (loaded separately), 151 KB map worker, 10 KB CSS | Production build output |

"Everything" means all three spacings scored and the heatmap complete; in
each of these runs the heatmap completed within the same allowance minute.
("First scored" can trail "everything" because the measurement noticed the
text slightly after the response arrived.)

The deployed app, measured on 2026-12-10 at 22:20 and 22:25 UTC from the same
laptop with the same browser automation, each run in a fresh browser with
nothing cached. Both parts run on Vercel; the backend's functions run in the
iad1 region (Washington, D.C.).

| Measure | Result |
|---|---|
| Base map on first load | first drawn 2.4 to 4.0 s, complete 3.8 to 5.9 s, over four runs on 2026-12-10 |
| Routes visible, first scored spacing, everything (all three spacings scored and the heatmap complete); short trip | 1.4 s, 2.4 s, 2.4 s |
| Same, medium trip | 5.5 s, 7.0 s, 6.6 s |
| Same, long trip | 8.5 s, 10.4 s, 10.1 s |
| Heatmap slider, 48 hour changes | 4.7 to 5.7 ms mean per change (max 14 ms), four runs; no network requests |
| Spacing switch | map redraw 4.7 to 21.9 ms over four runs; no network requests |
| First request after a fresh deployment (cold start) | 0.91 s, against 0.49 to 0.77 s for the next two |

The trip times are from the 22:20 run, whose weather was fetched fresh: the
weather stage of each call took 0.09 to 0.35 s, and the routing service took
most of the time to routes (0.4 s to 6.2 s). In the 22:25 run the server
answered most weather from its 10-minute cache. In both runs the heatmap
completed within the same allowance minute as the checkpoints.

That is not always so on a long trip. In a separate check on 2026-12-10 at
about 22:48 UTC (the deployed app at this commit's code, in a browser, times
read from the page's performance resource timings, with a fresh allowance),
Los Angeles to Denver showed its routes after 9.4 s and all three spacings
scored 4.3 s later; the heatmap then showed "43 of 141 areas loaded; the rest
load automatically ... in 21 s" and completed in the next allowance minute,
about 50 s later. The checkpoints of all three spacings had used most of the
600-location minute. So on long trips, even with a fresh allowance, the
heatmap can complete about one minute after the route risk; the page shows
how much has loaded with a countdown and loads the rest automatically.

An earlier run the same day (about 19:00 UTC) took 61.9 s to score the long
trip: the weather stage took 6.0 s, 11.6 s and 51.3 s on the three trips'
risk calls. Two later runs of the long trip, alone and with every weather
request timed, found each request to the weather service answered in 64 to
139 ms to its first byte, with a full allowance and no request waiting for it;
the trip scored in 14.2 and 14.5 s. The app's own batching and allowance
handling did not cause the slow run: no call was pending (a spent allowance
shows as pending weather, not as a slow answer), and the first and smallest
trip of that run (66 locations) was already slow. The extra time was spent
inside the requests to the weather service.

## Known limitations

- **First trip of a page.** While the map zooms to the first trip, frames can
  stall for up to about 200 ms (measured 166 to 201 ms) as map content is drawn
  for the first time; later trips stay under 50 ms per frame.
- **Heatmap on long trips.** The checkpoints come first in the weather
  allowance, so on a long trip, even with a fresh allowance, the heatmap can
  complete about one minute after the route risk is scored (measured 2026-12-10:
  43 of 141 areas at first, the rest about 50 s later). The page shows how
  many areas have loaded with a countdown and loads the rest automatically.
- **Weather service response time varies.** In one run the weather service
  answered slowly and the long trip took about a minute to score instead of
  about 10 to 15 seconds (see Measured performance). The app waits for slow
  answers (up to 30 seconds per request, with one retry) and shows that the
  weather is loading meanwhile; the hosting time limit is 300 seconds.
- **Fewer than three routes.** Some trips have only one or two distinct truck
  routes; the app shows those with a notice.
- **Forecast horizon.** Weather reaches 16 days ahead; a departure or arrival
  beyond that cannot be scored and is refused with a message.
- **Free tiers.** Open-Meteo's allowance is shared by everyone using the app
  from the same server address; a busy minute shows as pending weather that
  loads after the reset, and a used-up hourly or daily allowance as failed
  weather with when it may clear. TomTom's free tier allows 2,500 requests a
  day.
- **Rest breaks.** Arrival times are driving time without stops (see
  Arrival time).
- **Miles at a level** are estimates at the checkpoint spacing (see
  Checkpoints).
- **One time zone for the whole trip.** Times use the origin's UTC offset at
  departure, including at the destination and after a daylight-saving change
  during the trip.
- **Load weight** is not limited above (see Assumptions).
- **US borders.** The US check uses a simplified outline; places within a few
  kilometres of a land border can be misjudged.

## Running locally

Requirements: Python 3.12 or later, Node.js 22.13 or later (or 24), and a TomTom API key
(free at developer.tomtom.com).

Backend:

```sh
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # macOS/Linux: .venv/bin/python
DJANGO_DEBUG=1 CORS_ALLOWED_ORIGINS=http://localhost:5173 TOMTOM_API_KEY=your-key \
  .venv/Scripts/python manage.py runserver 8000
```

| Variable | Meaning |
|---|---|
| `TOMTOM_API_KEY` | TomTom key for routing and place search |
| `DJANGO_SECRET_KEY` | Required unless `DJANGO_DEBUG=1` |
| `DJANGO_DEBUG` | `1` for local development only |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated host names of the backend |
| `CORS_ALLOWED_ORIGINS` | Comma-separated origins allowed to call the API (the frontend's address) |

A `.env` file in `backend/` or the repository root is read for local runs
(see `.env.example`); real environment variables take precedence.

Frontend:

```sh
cd frontend
npm install
VITE_API_URL=http://localhost:8000 npm run dev
```

`VITE_API_URL` is the backend's address, without a trailing slash.

## Deployment

The frontend and the backend are two Vercel projects deployed from
`frontend/` and `backend/`; each folder's `vercel.json` names its framework,
and `backend/.python-version` selects Python 3.12. The backend needs
`TOMTOM_API_KEY`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS` (its own host
name) and `CORS_ALLOWED_ORIGINS` (the frontend's address); the frontend needs
`VITE_API_URL` (the backend's address) at build time.

## Tests

```sh
cd backend && DJANGO_DEBUG=1 .venv/Scripts/python manage.py test   # 172 tests, no network
cd backend && .venv/Scripts/python -m ruff check .                  # lint (pip install -r requirements-dev.txt)
cd frontend && npm test                                              # 70 tests, no network
cd frontend && npm run typecheck                                     # strict, no unused code
```

The same checks run on every push (`.github/workflows/ci.yml`).

The backend tests cover every risk boundary, the load rule, checkpoint
placement, arrival times, forecast-hour selection, ranking, the weather
allowance and every pending or failed state, using recorded service
responses, the plan signatures and every refusal of the weather service. The
frontend tests cover the calling order, automatic retries and where they
stop, cancelling an older plan, request time limits, every state the API can
report, the shown values against their levels, the route summary on the map,
and the spacing switch.

## Decisions

- United States only; miles, mph, pounds.
- TomTom truck routing with two alternatives requested; an extra economy route
  only when fewer than three come back, kept only if distinct.
- Open-Meteo forecasts fetched by the backend, so the rules live in one place.
- Continuous thresholds with the boundary convention above; rain plus showers;
  sustained wind; the load rule on wind only; worst condition wins.
- Checkpoints at the origin, every N miles and the destination, for all three
  spacings at once; the recommendation follows the spacing chosen.
- Average risk on a 0 to 4 scale weighted by miles; ranking strictly in the
  assessment's order, compared at fixed precision.
- No Travel routes are never recommended; if all are No Travel, none is.
- Heatmap: one combined-risk layer on 0.5 degree cells, 0 to 48 hours from the
  departure (or now, once it has passed), all hours loaded at once so the
  slider needs no requests.
- Each checkpoint counts the miles nearest it; no tie tolerance beyond the
  comparison steps.
- Driving time without rest breaks, stated wherever arrival times appear.
- The weather calls accept only signed plans from the routes call.
- Exact weather at every checkpoint (no snapping to a grid), fetched in
  priority order within the allowance, with explicit pending states.
- Departure in the origin's local time; display in the origin's local time.
- Colours: Low green, Moderate amber, High orange, Severe red, No Travel black,
  with lightness falling at every step; levels always also carry a letter and
  a name, for colour-blind readers. Routes use blue, magenta and light blue,
  each labelled with its letter.
