// Calls to the backend. Every failure becomes an ApiFailure with a message
// written for the driver, including a server that cannot be reached and a
// call that takes too long. A call can be cancelled with its AbortSignal
// (a newer plan cancels the older plan's calls); a cancelled call rejects
// with the AbortError, which callers ignore.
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

// Longest wait for each call before it is stopped. The hosting limit for one
// call is 300 s; a weather call answers in about a second, or within a minute
// when the weather service is slow.
export const TIMEOUT_MS = { places: 20_000, routes: 90_000, weather: 180_000 } as const;

export function isAbort(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

async function request<T>(path: string, init: RequestInit, timeoutMs: number): Promise<T> {
  // One controller for both the caller's cancel and the timeout.
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const outer = init.signal;
  const forward = () => controller.abort();
  if (outer?.aborted) controller.abort();
  outer?.addEventListener("abort", forward);
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, { ...init, signal: controller.signal });
  } catch (error) {
    if (timedOut) {
      throw new ApiFailure("timeout", `The server did not answer within ${Math.round(timeoutMs / 1000)} seconds, so the request was stopped. Please try again.`);
    }
    if (isAbort(error)) throw error;
    // A refused connection, no network, or a hosting timeout answered without
    // the headers a browser needs to read it all look the same here.
    throw new ApiFailure("network", "The server could not be reached or stopped answering (it may have timed out). Check the connection and try again.");
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener("abort", forward);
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

function post<T>(path: string, body: unknown, timeoutMs: number, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  }, timeoutMs);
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
  signature: string;
  weather?: unknown[];
  weather_signature?: string;
}

export interface HeatmapRequest {
  lines: [number, number][][];
  signature: string;
  departure_utc: string;
  load_lb: number;
  reserve: number;
  held?: HeatmapResponse["held"];
  held_signature?: string;
}

export const api: Api = {
  async places(query, signal) {
    const body = await request<{ places: Place[] }>(`/api/places?q=${encodeURIComponent(query)}`, { signal },
      TIMEOUT_MS.places);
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
      TIMEOUT_MS.routes,
      signal,
    );
  },
  risk(body, signal) {
    return post<RiskResponse>("/api/risk", body, TIMEOUT_MS.weather, signal);
  },
  heatmap(body, signal) {
    return post<HeatmapResponse>("/api/heatmap", body, TIMEOUT_MS.weather, signal);
  },
};
