// Runs a trip through the API in the order backend/API.md describes:
// routes; then risk and heatmap together when the weather plan fits one
// minute (the heatmap reserving the checkpoints' share), or heatmap after risk;
// whatever is pending is asked for again at the time the server gives, with the
// weather already held. Failures are shown and retried only when the driver asks.
// Automatic retries stop after MAX_IDLE_RETRIES tries in a row that load
// nothing new, and that is shown as a failure saying why. A new plan cancels
// the previous plan's calls and timers.
import { useCallback, useEffect, useReducer, useRef } from "react";

import { api as defaultApi, ApiFailure, isAbort, type Api } from "../api/client";
import type { HeatmapResponse, RiskResponse, RoutesResponse, Spacing, TripInput } from "../api/types";
import { initialTrip, tripReducer, type TripAction } from "./trip";

const RETRY_MARGIN_MS = 1000;
export const MAX_IDLE_RETRIES = 3;

export const STALLED_MESSAGE =
  `Weather has not loaded after ${MAX_IDLE_RETRIES} automatic tries: the weather service keeps refusing ` +
  "this server's requests, most likely because its allowance is used up for now. Try again in a few minutes.";

interface Run {
  id: number;
  input: TripInput;
  routes: RoutesResponse;
  risk?: RiskResponse;
  heat?: HeatmapResponse;
  heatStarted: boolean;
  riskTimer?: ReturnType<typeof setTimeout>;
  heatTimer?: ReturnType<typeof setTimeout>;
  controller: AbortController;
  riskIdle: number; // automatic risk retries in a row that loaded nothing new
  heatIdle: number;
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
  const planController = useRef<AbortController | null>(null);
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
      if (run.riskIdle >= MAX_IDLE_RETRIES) {
        send(run, { type: "riskError", error: new ApiFailure("weather_stalled", STALLED_MESSAGE) });
      } else {
        run.riskTimer = setTimeout(() => {
          run.riskTimer = undefined;
          void fetchRisk(run, true);
        }, delayUntil(risk.retry_at));
      }
    }
    if (!run.heatStarted && risk && risk.outstanding === 0) {
      void fetchHeat(run, 0);
    } else if (heat?.state === "pending" && !run.heatTimer) {
      if (run.heatIdle >= MAX_IDLE_RETRIES) {
        send(run, { type: "heatError", error: new ApiFailure("weather_stalled", STALLED_MESSAGE) });
      } else {
        run.heatTimer = setTimeout(() => {
          run.heatTimer = undefined;
          void fetchHeat(run, run.risk?.outstanding ?? 0, true);
        }, delayUntil(heat.retry_at));
      }
    }
  }, []);

  // `again`: a retry that sends back the weather already held (with its signature).
  const fetchRisk = async (run: Run, again = false, automatic = again) => {
    send(run, { type: "riskLoading" });
    const before = run.risk?.outstanding;
    const held = again ? run.risk : undefined;
    try {
      const data = await apiClient.risk({
        departure_utc: run.routes.departure.utc,
        load_lb: run.input.loadLb,
        selected_spacing: spacingRef.current,
        routes: run.routes.routes.map((r) => ({ id: r.id, checkpoints: r.checkpoints })),
        signature: run.routes.signatures.checkpoints,
        ...(held?.weather && held.weather.length
          ? { weather: held.weather, weather_signature: held.weather_signature } : {}),
      }, run.controller.signal);
      if (!live(run)) return;
      performance.mark("risk-received");
      run.riskIdle = automatic && before !== undefined && data.outstanding >= before ? run.riskIdle + 1 : 0;
      run.risk = data;
      dispatch({ type: "risk", data });
      next(run);
    } catch (error) {
      if (!isAbort(error)) send(run, { type: "riskError", error: failure(error) });
    }
  };

  // `again`: a retry that sends back the cells already held (with their signature).
  const fetchHeat = async (run: Run, reserve: number, again = false, automatic = again) => {
    run.heatStarted = true;
    send(run, { type: "heatLoading" });
    const before = run.heat?.loaded;
    const held = again ? run.heat : undefined;
    try {
      const data = await apiClient.heatmap({
        lines: run.routes.routes.map((r) => r.line),
        signature: run.routes.signatures.lines,
        departure_utc: run.routes.departure.utc,
        load_lb: run.input.loadLb,
        reserve,
        ...(held?.held ? { held: held.held, held_signature: held.held_signature } : {}),
      }, run.controller.signal);
      if (!live(run)) return;
      run.heatIdle = automatic && before !== undefined && data.loaded <= before ? run.heatIdle + 1 : 0;
      run.heat = data;
      dispatch({ type: "heat", data });
      next(run);
    } catch (error) {
      if (!isAbort(error)) send(run, { type: "heatError", error: failure(error) });
    }
  };

  const submit = useCallback(async (input: TripInput) => {
    clearTimers(runRef.current);
    planController.current?.abort(); // the previous plan's calls stop here
    const controller = new AbortController();
    planController.current = controller;
    const id = ++counter.current;
    runRef.current = null;
    dispatch({ type: "submit" });
    let routes: RoutesResponse;
    try {
      routes = await apiClient.routes(input, controller.signal);
      performance.mark("routes-received");
    } catch (error) {
      if (counter.current === id && !isAbort(error)) dispatch({ type: "routesError", error: failure(error) });
      return;
    }
    if (counter.current !== id) return;
    const run: Run = { id, input, routes, heatStarted: false, controller, riskIdle: 0, heatIdle: 0 };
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
    run.riskIdle = run.heatIdle = 0;
    const riskNeeded = !run.risk || run.risk.outstanding > 0 ||
      Object.values(run.risk.spacings).some((s) => s.state !== "scored");
    if (riskNeeded) void fetchRisk(run, Boolean(run.risk), false);
    if (!run.heat || run.heat.state !== "complete") {
      void fetchHeat(run, riskNeeded ? run.risk?.outstanding ?? 0 : 0, Boolean(run.heat), false);
    }
  }, []);

  useEffect(() => () => {
    clearTimers(runRef.current);
    planController.current?.abort();
  }, []);

  return { state, dispatch, submit, retryWeather };
}
