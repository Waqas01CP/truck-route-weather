// Timeouts, unreachable servers and cancelled calls each end the way the page expects.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api, ApiFailure, isAbort, TIMEOUT_MS } from "./client";

const BODY = { departure_utc: "2026-12-11T14:00:00Z", load_lb: 1, selected_spacing: 10 as const, routes: [], signature: "x" };

function hangingFetch() {
  return vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_resolve, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
  }));
}

describe("the API client", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

  it("stops a call that takes too long and says so", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const call = api.risk(BODY).catch((e: unknown) => e);
    await vi.advanceTimersByTimeAsync(TIMEOUT_MS.weather + 1);
    const error = await call;
    expect(error).toBeInstanceOf(ApiFailure);
    expect((error as ApiFailure).code).toBe("timeout");
    expect((error as ApiFailure).message).toMatch(/did not answer within 180 seconds/);
  });

  it("names a possible timeout when the server cannot be read (a hosting timeout without CORS headers)", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const error = await api.risk(BODY).catch((e: unknown) => e);
    expect((error as ApiFailure).code).toBe("network");
    expect((error as ApiFailure).message).toMatch(/could not be reached or stopped answering \(it may have timed out\)/);
  });

  it("passes a cancel through as an AbortError, not a failure", async () => {
    vi.stubGlobal("fetch", hangingFetch());
    const controller = new AbortController();
    const call = api.risk(BODY, controller.signal).catch((e: unknown) => e);
    controller.abort();
    expect(isAbort(await call)).toBe(true);
  });
});
