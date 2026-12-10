import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiFailure } from "../api/client";
import type { TripInput } from "../api/types";
import { fakeApi } from "../test/fakeApi";
import { fx } from "../test/fixtures";
import { useTrip } from "./useTrip";

const INPUT: TripInput = {
  origin: { label: "Des Moines, IA", lat: 41.5868, lon: -93.625, kind: "Municipality" },
  destination: { label: "Omaha, NE", lat: 41.2565, lon: -95.9345, kind: "Municipality" },
  departure: "2026-12-11T08:00",
  loadLb: 40000,
};

async function flush() {
  await act(async () => {
    for (let i = 0; i < 5; i++) await Promise.resolve();
  });
}

describe("calling order", () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: false }));
  afterEach(() => vi.useRealTimers());

  it("asks for risk and heatmap together when the plan fits, the heatmap reserving checkpoints", async () => {
    const api = fakeApi({ routes: [fx.routes()], risk: [fx.riskScored()], heatmap: [fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    expect(api.risk).toHaveBeenCalledTimes(1);
    expect(api.heatmap).toHaveBeenCalledTimes(1);
    expect(api.heatmap.mock.calls[0][0]).toMatchObject({ reserve: fx.routes().weather_plan.checkpoint_locations });
    expect(api.risk.mock.calls[0][0]).toMatchObject({ selected_spacing: 10, departure_utc: "2026-12-11T14:00:00Z",
                                                      signature: fx.routes().signatures.checkpoints });
    expect(api.heatmap.mock.calls[0][0]).toMatchObject({ signature: fx.routes().signatures.lines,
                                                         departure_utc: "2026-12-11T14:00:00Z" });
    expect(result.current.state.risk.data?.spacings["10"].state).toBe("scored");
    expect(result.current.state.heat.data?.state).toBe("complete");
  });

  it("asks for the heatmap after risk when the plan does not fit one minute", async () => {
    const routes = fx.routes();
    routes.weather_plan.heatmap_after_risk = true;
    const api = fakeApi({ routes: [routes], risk: [fx.riskScored()], heatmap: [fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    await flush();
    expect(api.risk.mock.invocationCallOrder[0]).toBeLessThan(api.heatmap.mock.invocationCallOrder[0]);
    expect(api.heatmap.mock.calls[0][0]).toMatchObject({ reserve: 0 });
  });

  it("retries pending weather at the server's time, sending back the weather held", async () => {
    const pending = fx.riskPending();
    pending.retry_at = new Date(Date.now() + 30_000).toISOString();
    const api = fakeApi({ routes: [fx.routes()], risk: [pending, fx.riskScored()], heatmap: [fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    expect(result.current.state.risk.data?.spacings["25"].state).toBe("pending");
    await act(async () => { vi.advanceTimersByTime(29_000); });
    expect(api.risk).toHaveBeenCalledTimes(1); // not before the time given
    await act(async () => { vi.advanceTimersByTime(2_500); });
    await flush();
    expect(api.risk).toHaveBeenCalledTimes(2);
    expect(api.risk.mock.calls[1][0].weather).toEqual(pending.weather);
    expect(api.risk.mock.calls[1][0].weather_signature).toBe(pending.weather_signature);
    expect(result.current.state.risk.data?.spacings["25"].state).toBe("scored");
  });

  it("retries a pending heatmap with its held cells and the checkpoints still outstanding", async () => {
    const heat = fx.heatPending();
    heat.retry_at = new Date(Date.now() + 10_000).toISOString();
    const api = fakeApi({ routes: [fx.routes()], risk: [fx.riskScored()], heatmap: [heat, fx.heatComplete()] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    await act(async () => { vi.advanceTimersByTime(12_000); });
    await flush();
    expect(api.heatmap).toHaveBeenCalledTimes(2);
    expect(api.heatmap.mock.calls[1][0]).toMatchObject({ held: heat.held, held_signature: heat.held_signature, reserve: 0 });
    expect(result.current.state.heat.data?.state).toBe("complete");
  });

  it("never retries a failure by itself; the driver's Try again does", async () => {
    const api = fakeApi({
      routes: [fx.routes()],
      risk: [new ApiFailure("network", "The server could not be reached."), fx.riskScored()],
      heatmap: [fx.heatComplete()],
    });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    expect(result.current.state.risk.status).toBe("error");
    await act(async () => { vi.advanceTimersByTime(120_000); });
    expect(api.risk).toHaveBeenCalledTimes(1);
    await act(async () => { result.current.retryWeather(); });
    await flush();
    expect(api.risk).toHaveBeenCalledTimes(2);
    expect(result.current.state.risk.status).toBe("done");
  });

  it("shows a routes failure in plain words and asks for no weather", async () => {
    const api = fakeApi({ routes: [new ApiFailure("no_route", "No truck route was found between these places.")] });
    const { result } = renderHook(() => useTrip(api));
    await act(() => result.current.submit(INPUT));
    expect(result.current.state.routes.error?.message).toBe("No truck route was found between these places.");
    expect(api.risk).not.toHaveBeenCalled();
  });

  it("ignores answers to a trip the driver has replaced", async () => {
    let release: () => void = () => {};
    const slow = new Promise<void>((r) => { release = r; });
    const first = fx.routes();
    const api = fakeApi({
      routes: [fx.routesTwo()], // the first call is the slow one below
      risk: [fx.riskScored(), fx.riskScored()],
      heatmap: [fx.heatComplete(), fx.heatComplete()],
    });
    api.routes.mockImplementationOnce(async () => { await slow; return first; });
    const { result } = renderHook(() => useTrip(api));
    let p1: Promise<void> = Promise.resolve();
    act(() => { p1 = result.current.submit(INPUT); });
    await act(() => result.current.submit(INPUT));
    release();
    await act(() => p1);
    expect(result.current.state.routes.data?.routes.length).toBe(2); // the second trip, not the first
  });
});
