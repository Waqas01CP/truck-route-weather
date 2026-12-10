// Every state the backend can report is rendered in plain words.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useReducer } from "react";

import { ApiFailure } from "../api/client";
import type { HeatmapResponse, RiskResponse, RoutesResponse } from "../api/types";
import { LEVELS } from "../levels";
import { initialTrip, tripReducer, type TripState } from "../state/trip";
import { fx } from "../test/fixtures";
import { HeatControls } from "./HeatControls";
import { Recommendation } from "./Recommendation";
import { RouteCards } from "./RouteCards";
import { SpacingSwitch } from "./SpacingSwitch";
import { StatusPanel } from "./StatusPanel";

function trip(routes: RoutesResponse, risk?: RiskResponse, extra: Partial<TripState> = {}): TripState {
  return {
    ...initialTrip,
    routes: { status: "done", data: routes },
    risk: risk ? { status: "done", data: risk } : { status: "loading" },
    ...extra,
  };
}

function Panel({ state, onRetry = () => {} }: { state: TripState; onRetry?: () => void }) {
  return (
    <>
      <StatusPanel state={state} onRetry={onRetry} />
      <Recommendation state={state} />
      <RouteCards state={state} onSelect={() => {}} onSelectCheckpoint={() => {}} />
    </>
  );
}

describe("routes", () => {
  it("while routes load", () => {
    render(<Panel state={{ ...initialTrip, routes: { status: "loading" } }} />);
    expect(screen.getByText("Finding truck routes…")).toBeInTheDocument();
  });

  it("a routes failure in plain words", () => {
    const error = new ApiFailure("no_route", "No truck route was found between these places.");
    render(<Panel state={{ ...initialTrip, routes: { status: "error", error } }} />);
    expect(screen.getByText("The trip could not be planned")).toBeInTheDocument();
    expect(screen.getByText("No truck route was found between these places.")).toBeInTheDocument();
  });

  it("an input error points to the highlighted field instead of repeating it", () => {
    const error = new ApiFailure("invalid_input", "departure: The departure time is in the past.",
      { departure: ["The departure time is in the past."] });
    render(<Panel state={{ ...initialTrip, routes: { status: "error", error } }} />);
    expect(screen.getByText("The trip could not be planned")).toBeInTheDocument();
    expect(screen.getByText("Check the highlighted field.")).toBeInTheDocument();
    expect(screen.queryByText(/departure:/)).not.toBeInTheDocument();
  });

  it("an input error on something the form does not show keeps its message", () => {
    const error = new ApiFailure("invalid_input", "routes: At least one route is needed.",
      { routes: ["At least one route is needed."] });
    render(<Panel state={{ ...initialTrip, routes: { status: "error", error } }} />);
    expect(screen.getByText("routes: At least one route is needed.")).toBeInTheDocument();
    expect(screen.queryByText("Check the highlighted field.")).not.toBeInTheDocument();
  });

  it("routes drawn while weather loads", () => {
    render(<Panel state={trip(fx.routes())} />);
    expect(screen.getByText(/Getting the weather at every checkpoint/)).toBeInTheDocument();
    expect(screen.getAllByText("Scoring weather…")).toHaveLength(3);
    expect(screen.getByText("Route A")).toBeInTheDocument();
  });

  it("fewer than three routes", () => {
    render(<Panel state={trip(fx.routesTwo())} />);
    expect(screen.getByText("Only 2 distinct truck routes found for this trip.")).toBeInTheDocument();
  });
});

describe("weather", () => {
  it("scored: the recommendation, which spacing it is for, and why", () => {
    const state = trip(fx.routes(), fx.riskScored());
    render(<Panel state={state} />);
    const rec = screen.getByLabelText("Recommendation");
    expect(within(rec).getByText("Recommended for 10-mile checkpoints")).toBeInTheDocument();
    const ranking = (fx.riskScored().spacings["10"] as { ranking: { recommended: string } }).ranking;
    const letter = "ABC"[fx.routes().routes.findIndex((r) => r.id === ranking.recommended)];
    expect(within(rec).getByText(`Route ${letter}`)).toBeInTheDocument();
    expect(screen.getByText(`Recommended (10 mi)`)).toBeInTheDocument();
  });

  it("pending: what waits and that it is retried automatically, with when", () => {
    const risk = fx.riskPending();
    render(<Panel state={trip(fx.routes(), risk, { spacing: 25 })} />);
    expect(screen.getByText("More weather is loading for the 25-mile checkpoints")).toBeInTheDocument();
    expect(screen.getByText(/retrying automatically at/)).toBeInTheDocument();
    expect(screen.getAllByText("Waiting for weather")).toHaveLength(3);
  });

  it("other spacings still pending while the selected one is scored", () => {
    render(<Panel state={trip(fx.routes(), fx.riskPending(), { spacing: 10 })} />);
    expect(screen.getByText(/checkpoints is still loading; retrying automatically/)).toBeInTheDocument();
  });

  it("failed: the reason and Try again", () => {
    const onRetry = vi.fn();
    render(<Panel state={trip(fx.routes(), fx.riskFailed())} onRetry={onRetry} />);
    expect(screen.getByText("Weather for the 10-mile checkpoints failed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("a request that failed outright", () => {
    const error = new ApiFailure("network", "The server could not be reached. Check the connection and try again.");
    render(<Panel state={{ ...trip(fx.routes()), risk: { status: "error", error } }} />);
    expect(screen.getByText("Weather could not be loaded")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });

  it("beyond the forecast", () => {
    render(<Panel state={trip(fx.routes(), fx.riskBeyond())} />);
    expect(screen.getByText("Beyond the weather forecast")).toBeInTheDocument();
    expect(screen.getByText(/16-day weather forecast/)).toBeInTheDocument();
  });

  it("missing values", () => {
    render(<Panel state={trip(fx.routes(), fx.riskMissing())} />);
    expect(screen.getByText("Weather is incomplete for the 10-mile checkpoints")).toBeInTheDocument();
  });

  it("every route No Travel: no recommendation, each route marked, all still shown", () => {
    render(<Panel state={trip(fx.routes(), fx.riskNoTravel())} />);
    expect(screen.getByText("No route is safe at this departure time")).toBeInTheDocument();
    expect(screen.getAllByText("Do not take this route")).toHaveLength(3);
    expect(screen.queryByLabelText("Recommendation")).toBeNull();
    expect(screen.getAllByText(/^Route [ABC]$/)).toHaveLength(3);
  });

  it("the selected route lists its checkpoints with levels named, not only coloured", () => {
    const routes = fx.routes();
    render(<Panel state={trip(routes, fx.riskScored(), { selectedRoute: routes.routes[0].id })} />);
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(routes.routes[0].checkpoints["10"].length + 1);
    expect(within(table).getAllByText(/Low|Moderate|High|Severe|No Travel/).length).toBeGreaterThan(0);
  });
});

describe("spacing switch", () => {
  it("changes the shown spacing and recommendation without any request", () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    function Harness() {
      const [state, dispatch] = useReducer(tripReducer, trip(fx.routes(), fx.riskScored()));
      return (
        <>
          <SpacingSwitch value={state.spacing} onChange={(spacing) => dispatch({ type: "spacing", spacing })} />
          <Recommendation state={state} />
        </>
      );
    }
    render(<Harness />);
    expect(screen.getByText("Recommended for 10-mile checkpoints")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "50 mi" }));
    expect(screen.getByText("Recommended for 50-mile checkpoints")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "25 mi" }));
    expect(screen.getByText("Recommended for 25-mile checkpoints")).toBeInTheDocument();
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});

describe("heatmap controls", () => {
  const base = {
    hasRoutes: true, waitingForRisk: false, riskFailed: false, on: true, hour: 0, offsetMinutes: -360,
    onToggle: () => {}, onHour: () => {}, onRetry: () => {},
  };
  const heat = (data: HeatmapResponse) => ({ status: "done" as const, data });

  it("complete: the hour in origin time, the slider and a legend naming every level", () => {
    const data = fx.heatComplete();
    render(<HeatControls {...base} heat={heat(data)} />);
    expect(screen.getByRole("slider", { name: "Forecast hour" })).toBeInTheDocument();
    expect(screen.getByText(/\+0 h from now, origin time/)).toBeInTheDocument();
    const legend = screen.getByRole("list", { name: "Heatmap legend" });
    for (const level of LEVELS) expect(within(legend).getByText(level)).toBeInTheDocument();
    expect(within(legend).getByText("Loading")).toBeInTheDocument();
  });

  it("pending: how much has loaded and when the rest follows", () => {
    render(<HeatControls {...base} heat={heat(fx.heatPending())} />);
    expect(screen.getByText(/4 of 11 areas loaded; the rest load automatically at/)).toBeInTheDocument();
  });

  it("failed: the reason and Try again", () => {
    const onRetry = vi.fn();
    render(<HeatControls {...base} onRetry={onRetry} heat={heat(fx.heatFailed())} />);
    expect(screen.getByText(/Part of the heatmap is not available/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(onRetry).toHaveBeenCalled();
  });

  it("waiting for the checkpoints first", () => {
    render(<HeatControls {...base} waitingForRisk heat={{ status: "idle" }} />);
    expect(screen.getByText(/loads after the checkpoints' weather/)).toBeInTheDocument();
  });

  it("waiting for checkpoints whose weather failed says so", () => {
    render(<HeatControls {...base} waitingForRisk riskFailed heat={{ status: "idle" }} />);
    expect(screen.getByText(/waits for the checkpoints' weather, which could not be/)).toBeInTheDocument();
    expect(screen.queryByText(/loads after the checkpoints' weather/)).not.toBeInTheDocument();
  });

  it("hours count from the departure when the window starts there", () => {
    const data = fx.heatComplete();
    data.anchor = "departure";
    render(<HeatControls {...base} heat={heat(data)} />);
    expect(screen.getByText(/\+0 h from departure, origin time/)).toBeInTheDocument();
  });

  it("a failure shows even with the heatmap switched off", () => {
    render(<HeatControls {...base} on={false} heat={heat(fx.heatFailed())} />);
    expect(screen.getByText(/Part of the heatmap is not available/)).toBeInTheDocument();
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();
  });

  it("a stopped retry shows even with the heatmap switched off", () => {
    const error = new ApiFailure("weather_stalled", "Weather has not loaded after 3 automatic tries.");
    render(<HeatControls {...base} on={false} heat={{ status: "error", error }} />);
    expect(screen.getByText("Weather has not loaded after 3 automatic tries.")).toBeInTheDocument();
  });
});

describe("arrival times", () => {
  it("say that rest breaks are not included", () => {
    render(<Panel state={trip(fx.routes(), fx.riskScored())} />);
    expect(screen.getAllByText("Driving time without stops: rest breaks are not included.")).toHaveLength(3);
  });
});

describe("weather that stopped retrying", () => {
  it("is not described as retrying", () => {
    const state = trip(fx.routes(), fx.riskPending());
    state.risk = { ...state.risk, status: "error", error: new ApiFailure("weather_stalled", "Stopped.") };
    render(<Panel state={state} />);
    expect(screen.getByText("Stopped.")).toBeInTheDocument();
    expect(screen.queryByText(/retrying automatically/)).not.toBeInTheDocument();
  });

  it("an hourly allowance used up names the cause", () => {
    const risk = fx.riskFailed();
    const message = "The weather service's hourly allowance for this server is used up, so weather cannot load now.";
    for (const s of Object.values(risk.spacings)) Object.assign(s, { message, cause: "allowance_hour" });
    render(<Panel state={trip(fx.routes(), risk)} />);
    expect(screen.getByText(message)).toBeInTheDocument();
  });
});
