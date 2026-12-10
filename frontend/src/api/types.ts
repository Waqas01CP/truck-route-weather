// Shapes of the backend API, as documented in backend/API.md.

export type Spacing = 10 | 25 | 50;
export type SpacingKey = "10" | "25" | "50";
export const SPACINGS: Spacing[] = [10, 25, 50];

export interface Place {
  label: string;
  lat: number;
  lon: number;
  kind: string;
}

export interface RouteCheckpoint {
  lat: number;
  lon: number;
  mile: number;
  miles: number;
  t: number;
  eta: string;
}

export interface Route {
  id: string;
  source: "primary" | "alternative" | "eco";
  distance_mi: number;
  travel_time_s: number;
  traffic_delay_s: number;
  arrival: string;
  line: [number, number][];
  checkpoints: Record<SpacingKey, RouteCheckpoint[]>;
}

export type AllowanceCause = "allowance_hour" | "allowance_day" | "allowance_month";

export interface Notice {
  code: string;
  message: string;
  retry_at?: string;
  from?: string;
  cause?: AllowanceCause;
  retry_after?: string;
}

export interface WeatherPlan {
  checkpoint_locations: number;
  heatmap_cells: number;
  allowance_per_minute: number;
  heatmap_after_risk: boolean;
}

export interface RoutesResponse {
  departure: { local: string; utc: string; utc_offset_minutes: number };
  vehicle_weight_kg: number;
  spacings_mi: number[];
  routes: Route[];
  notices: Notice[];
  weather_plan: WeatherPlan;
  signatures: { checkpoints: string; lines: string };
}

export interface ScoredCheckpoint {
  mile: number;
  eta: string;
  wind_mph: number;
  rain_in: number;
  snow_in: number;
  levels: [number, number, number];
  level: number;
}

export interface RouteSummary {
  distance_mi: number;
  travel_time_s: number;
  miles_by_level: number[];
  average_risk: number;
  no_travel: boolean;
}

export interface RouteRisk {
  id: string;
  summary: RouteSummary;
  checkpoints: ScoredCheckpoint[];
}

export type ReasonKey =
  | "no_travel"
  | "severe_miles"
  | "high_miles"
  | "average_risk"
  | "travel_time"
  | "tie"
  | "only_route";

export interface Reason {
  key: ReasonKey;
  recommended?: number | boolean;
  other?: number | boolean;
  other_id?: string;
}

export interface ScoredSpacing {
  state: "scored";
  routes: RouteRisk[];
  ranking: { order: string[]; recommended: string | null; reasons: Reason[] | null };
  notice?: Notice;
}

export interface PendingSpacing {
  state: "pending";
  message: string;
  missing: number;
  retry_at: string;
}

export interface ProblemSpacing {
  state: "failed" | "beyond_forecast" | "weather_missing";
  message: string;
  missing?: number;
  cause?: AllowanceCause;
  retry_after?: string;
}

export type SpacingResult = ScoredSpacing | PendingSpacing | ProblemSpacing;

export interface RiskResponse {
  levels: string[];
  selected_spacing: Spacing;
  spacings: Record<SpacingKey, SpacingResult>;
  notices: Notice[];
  weather_calls: number;
  outstanding: number;
  retry_at?: string;
  weather?: unknown[];
  weather_signature?: string;
}

export interface HeatmapResponse {
  levels_legend: string[];
  cell_deg: number;
  cells: [number, number][];
  start: string;
  anchor: "departure" | "now";
  hours: string[];
  levels: string[];
  loaded: number;
  total: number;
  weather_calls: number;
  state: "complete" | "pending" | "failed";
  retry_at?: string;
  message?: string;
  cause?: AllowanceCause;
  retry_after?: string;
  notices: Notice[];
  held?: { start: string; cells: Record<string, string> };
  held_signature?: string;
}

export interface TripInput {
  origin: Place;
  destination: Place;
  departure: string; // origin local time, YYYY-MM-DDTHH:MM
  loadLb: number;
}
