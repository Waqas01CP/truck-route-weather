import type { RouteRisk, ScoredSpacing, SpacingKey, SpacingResult } from "../api/types";
import { routeLetter } from "../levels";
import type { TripState } from "./trip";

export function spacingKey(state: TripState): SpacingKey {
  return String(state.spacing) as SpacingKey;
}

export function currentResult(state: TripState): SpacingResult | undefined {
  return state.risk.data?.spacings[spacingKey(state)];
}

export function scored(result: SpacingResult | undefined): ScoredSpacing | undefined {
  return result?.state === "scored" ? result : undefined;
}

export function letterOf(state: TripState): (id: string) => string {
  const ids = state.routes.data?.routes.map((r) => r.id) ?? [];
  return (id) => routeLetter(ids.indexOf(id));
}

export function riskFor(state: TripState, routeId: string): RouteRisk | undefined {
  return scored(currentResult(state))?.routes.find((r) => r.id === routeId);
}

export function offsetMinutes(state: TripState): number {
  return state.routes.data?.departure.utc_offset_minutes ?? 0;
}
