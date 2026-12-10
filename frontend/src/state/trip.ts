// The trip's state: what the driver asked for, what the server has answered,
// and what is selected. Every server answer is stored as it came, so each
// state it describes (pending, failed, beyond the forecast, ...) can be shown.
import type { ApiFailure } from "../api/client";
import type { HeatmapResponse, RiskResponse, RoutesResponse, Spacing } from "../api/types";

export type CallStatus = "idle" | "loading" | "done" | "error";

export interface CallState<T> {
  status: CallStatus;
  data?: T;
  error?: ApiFailure;
}

export interface TripState {
  routes: CallState<RoutesResponse>;
  risk: CallState<RiskResponse>;
  heat: CallState<HeatmapResponse>;
  spacing: Spacing;
  selectedRoute: string | null;
  selectedCheckpoint: { routeId: string; index: number } | null;
  heatOn: boolean;
  hour: number;
}

export const initialTrip: TripState = {
  routes: { status: "idle" },
  risk: { status: "idle" },
  heat: { status: "idle" },
  spacing: 10,
  selectedRoute: null,
  selectedCheckpoint: null,
  heatOn: false,
  hour: 0,
};

export type TripAction =
  | { type: "submit" }
  | { type: "routes"; data: RoutesResponse }
  | { type: "routesError"; error: ApiFailure }
  | { type: "riskLoading" }
  | { type: "risk"; data: RiskResponse }
  | { type: "riskError"; error: ApiFailure }
  | { type: "heatLoading" }
  | { type: "heat"; data: HeatmapResponse }
  | { type: "heatError"; error: ApiFailure }
  | { type: "spacing"; spacing: Spacing }
  | { type: "selectRoute"; id: string | null }
  | { type: "selectCheckpoint"; checkpoint: { routeId: string; index: number } | null }
  | { type: "heatOn"; on: boolean }
  | { type: "hour"; hour: number };

export function tripReducer(state: TripState, action: TripAction): TripState {
  switch (action.type) {
    case "submit":
      return { ...initialTrip, spacing: state.spacing, heatOn: state.heatOn, routes: { status: "loading" } };
    case "routes":
      return { ...state, routes: { status: "done", data: action.data }, selectedRoute: null };
    case "routesError":
      return { ...state, routes: { status: "error", error: action.error } };
    case "riskLoading":
      return { ...state, risk: { ...state.risk, status: "loading", error: undefined } };
    case "risk":
      return { ...state, risk: { status: "done", data: action.data } };
    case "riskError":
      return { ...state, risk: { ...state.risk, status: "error", error: action.error } };
    case "heatLoading":
      return { ...state, heat: { ...state.heat, status: "loading", error: undefined } };
    case "heat":
      return { ...state, heat: { status: "done", data: action.data } };
    case "heatError":
      return { ...state, heat: { ...state.heat, status: "error", error: action.error } };
    case "spacing":
      return { ...state, spacing: action.spacing, selectedCheckpoint: null };
    case "selectRoute":
      return { ...state, selectedRoute: action.id, selectedCheckpoint: null };
    case "selectCheckpoint":
      return { ...state, selectedCheckpoint: action.checkpoint };
    case "heatOn":
      return { ...state, heatOn: action.on };
    case "hour":
      return { ...state, hour: action.hour };
  }
}
