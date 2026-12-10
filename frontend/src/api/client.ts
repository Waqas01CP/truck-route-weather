// Calls to the backend. Every failure becomes an ApiFailure with a message
// written for the driver, including a server that cannot be reached.
import type { HeatmapResponse, Place, RiskResponse, RoutesResponse, Spacing, TripInput } from "./types";

export const API_URL: string = (import.meta.env.VITE_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export class ApiFailure extends Error {
  readonly code: string;
  readonly fields?: Record<string, unknown>;

  constructor(code: string, message: string, fields?: Record<string, unknown>) {
    super(message);
    this.code = code;
    this.fields = fields;
  }
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, init);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiFailure("network", "The server could not be reached. Check the connection and try again.");
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const error = (body as { error?: { code?: string; message?: string; fields?: Record<string, unknown> } })?.error;
    throw new ApiFailure(
      error?.code ?? "server_error",
      error?.message ?? `The server returned an unexpected error (HTTP ${response.status}). Please try again.`,
      error?.fields,
    );
  }
  if (body === null) {
    throw new ApiFailure("bad_response", "The server returned an answer that could not be read. Please try again.");
  }
  return body as T;
}

function post<T>(path: string, body: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
}

export interface Api {
  places(query: string, signal?: AbortSignal): Promise<Place[]>;
  routes(input: TripInput, signal?: AbortSignal): Promise<RoutesResponse>;
  risk(body: RiskRequest, signal?: AbortSignal): Promise<RiskResponse>;
  heatmap(body: HeatmapRequest, signal?: AbortSignal): Promise<HeatmapResponse>;
}

export interface RiskRequest {
  departure_utc: string;
  load_lb: number;
  selected_spacing: Spacing;
  routes: { id: string; checkpoints: RoutesResponse["routes"][number]["checkpoints"] }[];
  weather?: unknown[];
}

export interface HeatmapRequest {
  lines: [number, number][][];
  load_lb: number;
  reserve: number;
  held?: HeatmapResponse["held"];
}

export const api: Api = {
  async places(query, signal) {
    const body = await request<{ places: Place[] }>(`/api/places?q=${encodeURIComponent(query)}`, { signal });
    return body.places;
  },
  routes(input, signal) {
    return post<RoutesResponse>(
      "/api/routes",
      {
        origin: { lat: input.origin.lat, lon: input.origin.lon },
        destination: { lat: input.destination.lat, lon: input.destination.lon },
        departure: input.departure,
        load_lb: input.loadLb,
      },
      signal,
    );
  },
  risk(body, signal) {
    return post<RiskResponse>("/api/risk", body, signal);
  },
  heatmap(body, signal) {
    return post<HeatmapResponse>("/api/heatmap", body, signal);
  },
};
