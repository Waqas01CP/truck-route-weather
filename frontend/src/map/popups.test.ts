// The route summary shown on the map when a route line is clicked.
import { describe, expect, it } from "vitest";

import { fx } from "../test/fixtures";
import type { ScoredSpacing } from "../api/types";
import { checkpointPopup, routeSummaryPopup } from "./popups";

describe("route summary on the map", () => {
  const routes = fx.routes();
  const scored = fx.riskScored().spacings["10"] as ScoredSpacing;
  const offset = routes.departure.utc_offset_minutes;

  it("names the route, its distance and time, the miles at each level and the average", () => {
    const recommended = scored.ranking.recommended!;
    const index = routes.routes.findIndex((r) => r.id === recommended);
    const text = routeSummaryPopup(routes.routes[index], index, 10, scored, offset).textContent ?? "";
    expect(text).toContain(`Route ${"ABC"[index]}, recommended (10 mi)`);
    expect(text).toMatch(/[\d,]+\.\d mi · \d+ h \d{2} min driving/);
    for (const level of ["Low", "Moderate", "High", "Severe", "No Travel"]) expect(text).toMatch(new RegExp(`${level}: [\\d,]+\\.\\d mi`));
    expect(text).toMatch(/Average risk \d\.\d{2} \(0 Low to 4 No Travel\)/);
  });

  it("marks a route that is not recommended, and one with No Travel", () => {
    const other = routes.routes.findIndex((r) => r.id !== scored.ranking.recommended);
    expect(routeSummaryPopup(routes.routes[other], other, 10, scored, offset).textContent)
      .toContain("Not recommended for the 10-mile checkpoints");
    const noTravel = fx.riskNoTravel().spacings["10"] as ScoredSpacing;
    expect(routeSummaryPopup(routes.routes[0], 0, 10, noTravel, offset).textContent)
      .toContain("Has a No Travel checkpoint: do not take this route");
  });

  it("says when the spacing is not scored yet", () => {
    expect(routeSummaryPopup(routes.routes[0], 0, 25, undefined, offset).textContent)
      .toContain("Weather for the 25-mile checkpoints is not scored yet; no risk summary.");
  });

  it("checkpoint popups show values as scored", () => {
    const s = structuredClone(scored);
    Object.assign(s.routes[0].checkpoints[1], { wind_mph: 54.6, rain_in: 0.254, snow_in: 0 });
    const text = checkpointPopup(routes.routes.find((r) => r.id === s.routes[0].id)!, 0, 10, 1, s, offset).textContent;
    expect(text).toContain("Wind: 54.6 mph");
    expect(text).toContain("Rain: 0.254 in/hr");
  });
});
