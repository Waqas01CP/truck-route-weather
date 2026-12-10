// Runs a trip through the API in the order backend/API.md describes:
// routes; then risk and heatmap together when the weather plan fits one
// minute (the heatmap reserving the checkpoints' share), or heatmap after risk;
// whatever is pending is asked for again at the time the server gives, with the
// weather already held. Failures are shown and retried only when the driver asks.
import { useCallback, useEffect, useReducer, useRef } from "react";

import { api as defaultApi, ApiFailure, type Api } from "../api/client";
import type { HeatmapResponse, RiskResponse, RoutesResponse, Spacing, TripInput } from "../api/types";
import { initialTrip, tripReducer, type TripAction } from "./trip";

const RETRY_MARGIN_MS = 1000;

interface Run {
  id: number;
  input: TripInput;
  routes: RoutesResponse;
  risk?: RiskResponse;
  heat?: HeatmapResponse;
  heatStarted: boolean;
  riskTimer?: ReturnType<typeof setTimeout>;
  heatTimer?: ReturnType<typeof setTimeout>;
}

function failure(error: unknown): ApiFailure {
  return error instanceof ApiFailure
    ? error
    : new ApiFailure("unexpected", "Something went wrong in the page. Please try again.");
}

function delayUntil(iso: string | undefined): number {
  if (!iso) return RETRY_MARGIN_MS;
  return Math.max(RETRY_MARGIN_MS, Date.parse(iso) - Date.now() + RETRY_MARGIN_MS);
}

export function useTrip(apiClient: Api = defaultApi) {
  const [state, dispatch] = useReducer(tripReducer, initialTrip);
  const runRef = useRef<Run | null>(null);
  const counter = useRef(0);
  const spacingRef = useRef<Spacing>(state.spacing);
  spacingRef.current = state.spacing;

  const live = (run: Run) => runRef.current?.id === run.id;
  const send = (run: Run, action: TripAction) => {
    if (live(run)) dispatch(action);
  };

  const clearTimers = (run: Run | null) => {
    if (!run) return;
    if (run.riskTimer) clearTimeout(run.riskTimer);
    if (run.heatTimer) clearTimeout(run.heatTimer);
    run.riskTimer = run.heatTimer = undefined;
  };

  // Decide what to ask for next after any answer.
  const next = useCallback((run: Run) => {
    if (!live(run)) return;
    const { risk, heat } = run;
    if (risk?.retry_at && !run.riskTimer) {
      run.riskTimer = setTimeout(() => {
        run.riskTimer = undefined;
        void fetchRisk(run, run.risk?.weather);
      }, delayUntil(risk.retry_at));
    }
    if (!run.heatStarted && risk && risk.outstanding === 0) {
      void fetchHeat(run, 0);
    } else if (heat?.state === "pending" && !run.heatTimer) {
      run.heatTimer = setTimeout(() => {
        run.heatTimer = undefined;
        void fetchHeat(run, run.risk?.outstanding ?? 0, run.heat?.held);
      }, delayUntil(heat.retry_at));
    }
  }, []);

  const fetchRisk = async (run: Run, weather?: unknown[]) => {
    send(run, { type: "riskLoading" });
    try {
      const data = await apiClient.risk({
        departure_utc: run.routes.departure.utc,
        load_lb: run.input.loadLb,
        selected_spacing: spacingRef.current,
        routes: run.routes.routes.map((r) => ({ id: r.id, checkpoints: r.checkpoints })),
        ...(weather && weather.length ? { weather } : {}),
      });
      if (!live(run)) return;
      performance.mark("risk-received");
      run.risk = data;
      dispatch({ type: "risk", data });
      next(run);
    } catch (error) {
      send(run, { type: "riskError", error: failure(error) });
    }
  };

  const fetchHeat = async (run: Run, reserve: number, held?: HeatmapResponse["held"]) => {
    run.heatStarted = true;
    send(run, { type: "heatLoading" });
    try {
      const data = await apiClient.heatmap({
        lines: run.routes.routes.map((r) => r.line),
        load_lb: run.input.loadLb,
        reserve,
        ...(held ? { held } : {}),
      });
      if (!live(run)) return;
      run.heat = data;
      dispatch({ type: "heat", data });
      next(run);
    } catch (error) {
      send(run, { type: "heatError", error: failure(error) });
    }
  };

  const submit = useCallback(async (input: TripInput) => {
    clearTimers(runRef.current);
    const id = ++counter.current;
    runRef.current = null;
    dispatch({ type: "submit" });
    let routes: RoutesResponse;
    try {
      routes = await apiClient.routes(input);
      performance.mark("routes-received");
    } catch (error) {
      if (counter.current === id) dispatch({ type: "routesError", error: failure(error) });
      return;
    }
    if (counter.current !== id) return;
    const run: Run = { id, input, routes, heatStarted: false };
    runRef.current = run;
    dispatch({ type: "routes", data: routes });
    if (routes.weather_plan.heatmap_after_risk) {
      await fetchRisk(run);
    } else {
      await Promise.all([fetchRisk(run), fetchHeat(run, routes.weather_plan.checkpoint_locations)]);
    }
  }, []);

  /** The driver's "Try again" after a failure: asks again for whatever is missing. */
  const retryWeather = useCallback(() => {
    const run = runRef.current;
    if (!run) return;
    clearTimers(run);
    const riskNeeded = !run.risk || run.risk.outstanding > 0 ||
      Object.values(run.risk.spacings).some((s) => s.state !== "scored");
    if (riskNeeded) void fetchRisk(run, run.risk?.weather);
    if (!run.heat || run.heat.state !== "complete") {
      void fetchHeat(run, riskNeeded ? run.risk?.outstanding ?? 0 : 0, run.heat?.held);
    }
  }, []);

  useEffect(() => () => clearTimers(runRef.current), []);

  return { state, dispatch, submit, retryWeather };
}
