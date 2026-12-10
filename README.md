# Truck Route Weather

A web app that helps a truck driver choose the safest route for a trip. Enter
an origin, a destination, a departure time and the load; the app finds up to
three truck routes, forecasts the weather at checkpoints along each route for
the time the truck will be there, scores every checkpoint for wind, rain and
snow with the load rule, and recommends a route. A heatmap shows the risk
along the corridor for the next 48 hours.

Live app: https://truck-route-weather-mu.vercel.app (backend API at
https://truck-route-weather-api.vercel.app).

## Using it

1. Type the origin and destination and choose each from the suggestions (US
   places only; ambiguous names such as Springfield show a list).
2. Set the departure as the local time at the origin, and the load in pounds.
3. Plan trip. The routes appear first; the weather and risk follow.
4. Choose the checkpoint spacing (every 10, 25 or 50 miles). The
   recommendation follows the spacing you choose and says which one it is for.
5. Select a route card to highlight it and list its checkpoints; select a
   checkpoint on the map or in the table to see its arrival time, wind, rain,
   snow and levels.
6. Turn on the weather heatmap and move the slider through the next 48 hours.

Times are shown in the origin's local time with its UTC offset, for example
"Fri 09:57 (UTC−8)".

## How risk is computed

**Checkpoints.** Each route gets a checkpoint at the origin, every N miles
along the road (N = 10, 25 and 50, all computed at once so switching is
instant) and at the destination. Each checkpoint counts the miles since the
previous one; the origin counts 0 miles. Distances follow the routing
service's own road distance.

**Arrival time.** Departure plus the travel time to the checkpoint,
interpolated by distance between the routing service's progress points.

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
do not add up.

**Route summary.** Miles at each level (each checkpoint's counted miles), and
the average risk: Low 0, Moderate 1, High 2, Severe 3, No Travel 4, weighted by
miles.

**Ranking and recommendation.** Any route with a No Travel checkpoint ranks
below every route without one; then fewest Severe miles, fewest High miles,
lowest average risk, shortest travel time, strictly in that order. Miles are
compared to 0.001 mile, average risk to 0.0001 and time to 0.1 s, so rounding
noise never decides. A route with a No Travel checkpoint is marked "Do not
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
   ranking for every spacing; and the corridor heatmap, 49 hours on 0.5 degree
   cells. Both run at once when they fit the weather allowance together;
   otherwise the heatmap waits for the checkpoints.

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

## Measured performance

Measured on 2026-12-10 in Microsoft Edge 158 on a laptop with Intel UHD
graphics, against the production build. Server timings come from each
response's `Server-Timing` header.

| Measure | Result | How |
|---|---|---|
| Routes visible, first scored spacing, everything (short trip, Des Moines to Omaha, 135 mi) | 1.7 s, 3.8 s, 3.5 s | Browser automation, local backend, live services |
| Same, medium trip (Chicago to Kansas City, 533 mi) | 5.2 s, 6.6 s, 6.8 s | as above |
| Same, long trip (Los Angeles to Denver, 1,017 mi) | 10.3 s, 14.2 s, 14.1 s | as above |
| Share of server time in this app's own code | 0.3% to 8.7% per call; the rest is the routing and weather services | `Server-Timing` stages |
| Heatmap slider, 48 hour changes | 4.5 to 7.2 ms mean per change (max 14 ms), three runs; no network requests while sliding | Browser performance marks; request log |
| Spacing switch | map redraw 4 to 19 ms over three runs of six switches; no network requests | as above |
| Base map on first load | first drawn about 1.0 s, complete about 2.6 s after opening the page | MapLibre render and idle events |
| JavaScript and CSS, gzip | 180 KB app, 297 KB map (loaded separately), 151 KB map worker, 10 KB CSS | Production build output |

("First scored" can trail "everything" because the measurement noticed the
text slightly after the response arrived.)

The deployed app, measured on 2026-12-10 at 20:15 UTC from the same laptop
with the same browser automation. Both parts run on Vercel; the backend's
functions run in the iad1 region (Washington, D.C.).

| Measure | Result |
|---|---|
| Base map on first load | first drawn 2.4 to 3.9 s, complete 3.8 to 5.6 s, two runs (the slower one was the first visit after a new deployment) |
| Routes visible, first scored spacing, everything (short trip) | 0.9 s, 2.4 s, 2.2 s |
| Same, medium trip | 4.8 s, 6.1 s, 6.1 s |
| Same, long trip | 8.2 s, 10.7 s, 10.1 s |
| Heatmap slider, 48 hour changes | 4.7 to 4.9 ms mean per change (max 14 ms), two runs; no network requests |
| Spacing switch | map redraw 4.7 to 11.7 ms over two runs; no network requests |
| First request after a fresh deployment (cold start) | 0.91 s, against 0.49 to 0.77 s for the next two |

On the deployed app the weather stage of each call took 0.08 to 0.32 s; the
routing service took most of the time to routes (0.3 s to 6.1 s).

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
  loads after the reset. TomTom's free tier allows 2,500 requests a day.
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
cd backend && DJANGO_DEBUG=1 .venv/Scripts/python manage.py test   # 141 tests, no network
cd frontend && npm test                                              # 43 tests, no network
```

The backend tests cover every risk boundary, the load rule, checkpoint
placement, arrival times, forecast-hour selection, ranking, the weather
allowance and every pending or failed state, using recorded service
responses. The frontend tests cover the calling order, automatic retries,
every state the API can report, and the spacing switch.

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
  current hour, all hours loaded at once so the slider needs no requests.
- Exact weather at every checkpoint (no snapping to a grid), fetched in
  priority order within the allowance, with explicit pending states.
- Departure in the origin's local time; display in the origin's local time.
- Colours: Low green, Moderate amber, High orange, Severe red, No Travel black,
  with lightness falling at every step; levels always also carry a letter and
  a name, for colour-blind readers. Routes use blue, magenta and light blue,
  each labelled with its letter.
