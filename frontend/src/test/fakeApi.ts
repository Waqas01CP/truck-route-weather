import { vi } from "vitest";

import type { Api } from "../api/client";
import type { HeatmapResponse, Place, RiskResponse, RoutesResponse } from "../api/types";

type Answer<T> = T | Error | (() => T | Error);

/** An Api whose answers are queued per call; every call is recorded. */
export function fakeApi(answers: {
  places?: Place[];
  routes?: Answer<RoutesResponse>[];
  risk?: Answer<RiskResponse>[];
  heatmap?: Answer<HeatmapResponse>[];
}) {
  const take = async <T,>(queue: Answer<T>[] | undefined, name: string): Promise<T> => {
    const next = queue?.shift();
    if (next === undefined) throw new Error(`no ${name} answer queued`);
    const value = typeof next === "function" ? (next as () => T | Error)() : next;
    if (value instanceof Error) throw value;
    return value;
  };
  return {
    places: vi.fn<Api["places"]>(async () => answers.places ?? []),
    routes: vi.fn<Api["routes"]>(() => take(answers.routes, "routes")),
    risk: vi.fn<Api["risk"]>(() => take(answers.risk, "risk")),
    heatmap: vi.fn<Api["heatmap"]>(() => take(answers.heatmap, "heatmap")),
  };
}
