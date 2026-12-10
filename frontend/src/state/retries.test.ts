// Automatic retries stop when they load nothing new, and a newer plan cancels
// the older plan's calls.
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { HeatmapResponse, RiskResponse, TripInput } from "../api/types";
import { fakeApi } from "../test/fakeApi";
import { fx } from "../test/fixtures";
import { MAX_IDLE_RETRIES, STALLED_MESSAGE, useTrip } from "./useTrip";

const INPUT: TripInput = {
  origin: { label: "Des Moines, IA", lat: 41.5868, lon: -93.625, kind: "Municipality" },
  destination: { label: "Omaha, NE", lat: 41.2565, lon: -95.9345, kind: "Municipality" },
  departure: "2026-12-11T08:00",
  loadLb: 40000,
};

function pending(outstanding: number): () => RiskResponse {
  return () => {
    const r = fx.riskPending();
    r.outstanding = outstanding;
    r.retry_at = new Date(Date.now() + 5_000).toISOString();
    return r;
  };
}

async function runFor(ms: number) {
  for (let t = 0; t < ms; t += 1_000) {
    await act(async () => { vi.advanceTimersByTime(1_000); });
    await act(async () => { for (let i = 0; i < 5; i++) await Promise.resolve(); });
  }
}

describe("automatic retries", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

  it("stop after three tries in a row that load nothing new, and say why", async () => {
    const api = fakeApi({ routes: [fx.routes()], risk: Array.from({ length: 10 }, () => pending(40)),
                          heatmap: [fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    await runFor(120_000);
    expect(api.risk).toHaveBeenCalledTimes(1 + MAX_IDLE_RETRIES);
    expect(result.current.state.risk.status).toBe("error");
    expect(result.current.state.risk.error?.code).toBe("weather_stalled");
    expect(result.current.state.risk.error?.message).toBe(STALLED_MESSAGE);
  });

  it("keep going while each try loads more", async () => {
    const answers = [pending(40), pending(30), pending(20), pending(10), () => fx.riskScored()];
    const api = fakeApi({ routes: [fx.routes()], risk: answers, heatmap: [fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    await runFor(60_000);
    expect(api.risk).toHaveBeenCalledTimes(5);
    expect(result.current.state.risk.status).toBe("done");
    expect(result.current.state.risk.data?.spacings["10"].state).toBe("scored");
  });

  it("stop for the heatmap too", async () => {
    const heat = (): HeatmapResponse => {
      const h = fx.heatPending();
      h.retry_at = new Date(Date.now() + 5_000).toISOString();
      return h;
    };
    const api = fakeApi({ routes: [fx.routes()], risk: [fx.riskScored()], heatmap: Array.from({ length: 10 }, () => heat) });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    await runFor(120_000);
    expect(api.heatmap).toHaveBeenCalledTimes(1 + MAX_IDLE_RETRIES);
    expect(result.current.state.heat.error?.code).toBe("weather_stalled");
  });
});

describe("a newer plan", () => {
  it("cancels the older plan's calls, and an older answer never replaces the newer plan", async () => {
    let release: (r: RiskResponse) => void = () => {};
    const slow = new Promise<RiskResponse>((resolve) => { release = resolve; });
    const api = fakeApi({ routes: [fx.routes(), fx.routesTwo()], risk: [], heatmap: [fx.heatComplete(), fx.heatComplete()] });
    api.risk.mockImplementationOnce(() => slow).mockImplementationOnce(async () => fx.riskScored());
    const { result } = renderHook(() => useTrip(api));
    await act(async () => { void result.current.submit(INPUT); for (let i = 0; i < 5; i++) await Promise.resolve(); });
    const firstSignal = api.risk.mock.calls[0][1] as AbortSignal;
    expect(firstSignal.aborted).toBe(false);
    await act(() => result.current.submit(INPUT));
    expect(firstSignal.aborted).toBe(true);
    expect((api.routes.mock.calls[1][1] as AbortSignal).aborted).toBe(false);
    await act(async () => { release(fx.riskNoTravel()); await Promise.resolve(); });
    expect(result.current.state.routes.data?.routes.length).toBe(fx.routesTwo().routes.length);
    expect(result.current.state.risk.data).toEqual(fx.riskScored());
  });
});
