import { describe, expect, it } from "vitest";

import { duration, localTime, localTimeWithZone, zoneLabel } from "./format";
import { checkpointFeatures, heatColor, heatFeatures, routeFeatures } from "./map/layers";
import { reasonText } from "./reason";
import { fx } from "./test/fixtures";

const letter = (id: string) => ({ r0: "A", r1: "B", r2: "C" })[id] ?? "?";

describe("reason in plain words", () => {
  it.each([
    [{ key: "severe_miles", recommended: 12.4, runner_up: 30.1, runner_up_id: "r1" },
     "Fewest Severe miles: 12.4 mi against 30.1 mi on Route B."],
    [{ key: "high_miles", recommended: 5, runner_up: 7.25, runner_up_id: "r2" },
     "Severe miles equal Route C's; fewest High miles: 5.0 mi against 7.3 mi."],
    [{ key: "average_risk", recommended: 0.5, runner_up: 0.75, runner_up_id: "r1" },
     "Severe and High miles equal Route B's; lower average risk: 0.50 against 0.75 (0 Low to 4 No Travel)."],
    [{ key: "travel_time", recommended: 7173, runner_up: 7458, runner_up_id: "r1" },
     "Risk equals Route B's; shorter travel time: 2 h 00 min against 2 h 04 min."],
    [{ key: "no_travel", recommended: false, runner_up: true, runner_up_id: "r2" },
     "Route C has a No Travel checkpoint; this route has none."],
    [{ key: "tie", runner_up_id: "r1" }, "Ties with Route B on every measure; listed first by the routing service."],
    [{ key: "only_route" }, "It is the only truck route found for this trip."],
  ] as const)("%o", (reason, text) => {
    expect(reasonText(reason as never, letter)).toBe(text);
  });
});

describe("times in the origin's zone", () => {
  it("labels the offset", () => {
    expect(zoneLabel(-360)).toBe("UTC−6");
    expect(zoneLabel(330)).toBe("UTC+5:30");
  });
  it("shifts UTC to origin time", () => {
    expect(localTime("2026-12-11T14:00:00Z", -360)).toBe("Fri 08:00");
    expect(localTimeWithZone("2026-12-11T01:30:00Z", -360)).toBe("Thu 19:30 (UTC−6)");
  });
  it("formats durations", () => {
    expect(duration(7205)).toBe("2 h 00 min");
    expect(duration(1800)).toBe("30 min");
  });
});

describe("map layers", () => {
  it("routes as [lon, lat] lines with letters", () => {
    const fc = routeFeatures(fx.routes().routes);
    expect(fc.features.map((f) => f.properties?.letter)).toEqual(["A", "B", "C"]);
    const [lat, lon] = fx.routes().routes[0].line[0];
    expect(fc.features[0].geometry.coordinates[0]).toEqual([lon, lat]);
  });

  it("checkpoints carry no level until their spacing is scored", () => {
    const routes = fx.routes().routes;
    const unscored = checkpointFeatures(routes, 10, undefined);
    expect(unscored.features.every((f) => f.properties?.level === -1 && f.properties?.short === "")).toBe(true);
    const result = fx.riskScored().spacings["10"];
    if (result.state !== "scored") throw new Error("fixture");
    const scoredFc = checkpointFeatures(routes, 10, result);
    expect(scoredFc.features.length).toBe(routes.reduce((n, r) => n + r.checkpoints["10"].length, 0));
    expect(scoredFc.features.every((f) => (f.properties?.level as number) >= 0)).toBe(true);
  });

  it("the heatmap keeps all 49 hours on each cell; an hour change is a paint expression", () => {
    const heat = fx.heatComplete();
    const fc = heatFeatures(heat);
    expect(fc.features).toHaveLength(heat.cells.length);
    expect(Object.keys(fc.features[0].properties ?? {})).toHaveLength(49);
    expect(fc.features[0].properties?.h7).toBe(heat.levels[7][0]);
    expect(JSON.stringify(heatColor(7))).toContain('"h7"');
  });
});
