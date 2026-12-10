import { describe, expect, it } from "vitest";

import { duration, exact, inchesPerHour, localTime, localTimeWithZone, mph, zoneLabel } from "./format";
import { checkpointFeatures, heatColor, heatFeatures, routeFeatures } from "./map/layers";
import { reasonText } from "./reason";
import { fx } from "./test/fixtures";

const letter = (id: string) => ({ r0: "A", r1: "B", r2: "C" })[id] ?? "?";

describe("reason in plain words, against every other route", () => {
  it.each([
    [{ key: "severe_miles", recommended: 12.4, other: 30.1, other_id: "r1" },
     "Fewer Severe miles than Route B: 12.4 mi against 30.1 mi."],
    [{ key: "high_miles", recommended: 5, other: 7.25, other_id: "r2" },
     "Same Severe miles as Route C, fewer High miles: 5.0 mi against 7.3 mi."],
    [{ key: "average_risk", recommended: 0.5, other: 0.75, other_id: "r1" },
     "Same Severe and High miles as Route B, lower average risk: 0.50 against 0.75 (0 Low to 4 No Travel)."],
    [{ key: "travel_time", recommended: 7173, other: 7458, other_id: "r1" },
     "Same risk as Route B, shorter travel time: 2 h 00 min against 2 h 04 min."],
    [{ key: "no_travel", recommended: false, other: true, other_id: "r2" },
     "Route C has a No Travel checkpoint; this route has none."],
    [{ key: "tie", other_id: "r1" }, "Ties with Route B on every measure; listed first by the routing service."],
    [{ key: "only_route" }, "It is the only truck route found for this trip."],
  ] as const)("%o", (reason, text) => {
    expect(reasonText([reason] as never, letter)).toBe(text);
  });

  it("covers every other route, in ranking order", () => {
    const text = reasonText([
      { key: "average_risk", recommended: 0, other: 0.02, other_id: "r0" },
      { key: "severe_miles", recommended: 0, other: 12.5, other_id: "r2" },
    ], letter);
    expect(text).toBe("Same Severe and High miles as Route A, lower average risk: 0.00 against 0.02 (0 Low to 4 No Travel). "
      + "Fewer Severe miles than Route C: 0.0 mi against 12.5 mi.");
  });

  it("routes decided by the same preference share one sentence, each with its number", () => {
    const text = reasonText([
      { key: "average_risk", recommended: 0, other: 0.03, other_id: "r2" },
      { key: "average_risk", recommended: 0, other: 0.05, other_id: "r0" },
    ], letter);
    expect(text).toBe("Same Severe and High miles as Route C and Route A, lower average risk: "
      + "0.00 against 0.03 on Route C and 0.05 on Route A (0 Low to 4 No Travel).");
    expect(reasonText([{ key: "no_travel", recommended: false, other: true, other_id: "r1" },
      { key: "no_travel", recommended: false, other: true, other_id: "r2" }], letter))
      .toBe("Route B and Route C have a No Travel checkpoint; this route has none.");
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

describe("shown values never contradict their level (review finding 7)", () => {
  it("reviewer examples: 54.6 mph, 34.6 mph and 0.254 in/hr show as scored", () => {
    expect(mph(54.6)).toBe("54.6 mph"); // Severe; 55 would read as No Travel
    expect(mph(34.6)).toBe("34.6 mph"); // Moderate; 35 would read as High
    expect(inchesPerHour(0.254)).toBe("0.254 in/hr"); // High; 0.25 is Moderate
  });

  it("more digits when the value needs them, never rounded across a boundary", () => {
    expect(exact(0.2505, 3)).toBe("0.2505");
    expect(exact(34.99, 1)).toBe("34.99");
    expect(exact(40, 1)).toBe("40.0");
    expect(inchesPerHour(0)).toBe("0.000 in/hr");
  });
});

describe("reason numbers never read as equal when they decided", () => {
  it("miles to the thousandth when tenths are equal", () => {
    expect(reasonText([{ key: "severe_miles", recommended: 10.0, other: 10.001, other_id: "r1" }], letter))
      .toBe("Fewer Severe miles than Route B: 10.000 mi against 10.001 mi.");
  });

  it("average risk to four places when two are equal", () => {
    expect(reasonText([{ key: "average_risk", recommended: 0.0301, other: 0.0304, other_id: "r1" }], letter))
      .toContain("0.0301 against 0.0304");
  });

  it("seconds when the minutes are equal", () => {
    expect(reasonText([{ key: "travel_time", recommended: 7020.2, other: 7041, other_id: "r1" }], letter))
      .toBe("Same risk as Route B, shorter travel time: 1 h 57 min 00 s against 1 h 57 min 21 s.");
  });

  it("one decimal is enough when it already differs", () => {
    expect(reasonText([{ key: "severe_miles", recommended: 12.4, other: 30.1, other_id: "r1" }], letter))
      .toBe("Fewer Severe miles than Route B: 12.4 mi against 30.1 mi.");
  });
});
