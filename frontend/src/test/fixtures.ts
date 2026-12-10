// Recorded backend responses (the short trip, Des Moines to Omaha) and states
// produced by the backend's own code from the same routes. See fixtures/.
import type { HeatmapResponse, Place, RiskResponse, RoutesResponse } from "../api/types";
import heatComplete from "./fixtures/heatmap-complete.json";
import heatFailed from "./fixtures/heatmap-failed.json";
import heatPending from "./fixtures/heatmap-pending.json";
import places from "./fixtures/places.json";
import riskBeyond from "./fixtures/risk-beyond.json";
import riskFailed from "./fixtures/risk-failed.json";
import riskMissing from "./fixtures/risk-missing.json";
import riskNoTravel from "./fixtures/risk-no-travel.json";
import riskPending from "./fixtures/risk-pending.json";
import riskScored from "./fixtures/risk-scored.json";
import routes from "./fixtures/routes.json";
import routesTwo from "./fixtures/routes-two.json";

const clone = <T,>(x: unknown): T => JSON.parse(JSON.stringify(x)) as T;

export const fx = {
  routes: () => clone<RoutesResponse>(routes),
  routesTwo: () => clone<RoutesResponse>(routesTwo),
  riskScored: () => clone<RiskResponse>(riskScored),
  riskPending: () => clone<RiskResponse>(riskPending),
  riskFailed: () => clone<RiskResponse>(riskFailed),
  riskBeyond: () => clone<RiskResponse>(riskBeyond),
  riskMissing: () => clone<RiskResponse>(riskMissing),
  riskNoTravel: () => clone<RiskResponse>(riskNoTravel),
  heatComplete: () => clone<HeatmapResponse>(heatComplete),
  heatPending: () => clone<HeatmapResponse>(heatPending),
  heatFailed: () => clone<HeatmapResponse>(heatFailed),
  places: () => clone<{ places: Place[] }>(places).places,
};
