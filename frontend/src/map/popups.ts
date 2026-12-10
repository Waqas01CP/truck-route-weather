// Popup contents for the map, built as plain DOM so they need no map library:
// a checkpoint's weather and level, and a route's summary when its line is
// clicked (distance, time, miles at each level, average risk, No Travel,
// recommended or not).
import type { Route, RouteSummary, ScoredSpacing, Spacing } from "../api/types";
import { duration, inchesPerHour, localTimeWithZone, miles, mph } from "../format";
import { LEVEL_FILL, LEVEL_INK, LEVELS, levelName, routeLetter } from "../levels";

function container(): { root: HTMLElement; line: (text: string, bold?: boolean) => HTMLElement } {
  const root = document.createElement("div");
  root.style.font = "13px system-ui, sans-serif";
  root.style.minWidth = "190px";
  const line = (text: string, bold = false) => {
    const p = document.createElement("div");
    p.textContent = text;
    if (bold) p.style.fontWeight = "600";
    root.appendChild(p);
    return p;
  };
  return { root, line };
}

function badge(el: HTMLElement, level: number): void {
  el.style.marginTop = "4px";
  el.style.padding = "2px 6px";
  el.style.borderRadius = "4px";
  el.style.background = LEVEL_FILL[level];
  el.style.color = LEVEL_INK[level];
}

export function checkpointPopup(route: Route, routeIndex: number, spacing: Spacing, index: number,
                                result: ScoredSpacing | undefined, offset: number): HTMLElement {
  const key = String(spacing) as "10" | "25" | "50";
  const base = route.checkpoints[key][index];
  const scored = result?.routes.find((r) => r.id === route.id)?.checkpoints[index];
  const { root, line } = container();
  line(`Route ${routeLetter(routeIndex)}, mile ${base.mile.toFixed(0)}`, true);
  line(`ETA ${localTimeWithZone(scored?.eta ?? base.eta, offset)}, origin time`);
  if (!scored) {
    line("Weather for this checkpoint is still loading or unavailable; no level yet.");
    return root;
  }
  const rows: [string, string, number][] = [
    ["Wind", mph(scored.wind_mph), scored.levels[0]],
    ["Rain", inchesPerHour(scored.rain_in), scored.levels[1]],
    ["Snow", inchesPerHour(scored.snow_in), scored.levels[2]],
  ];
  for (const [name, value, level] of rows) line(`${name}: ${value} (${levelName(level)})`);
  badge(line(`Overall: ${levelName(scored.level)}`, true), scored.level);
  line(`Counts the ${miles(base.miles)} nearest this checkpoint`).style.color = "#666666";
  return root;
}

export function routeSummaryPopup(route: Route, routeIndex: number, spacing: Spacing,
                                  result: ScoredSpacing | undefined, offset: number): HTMLElement {
  const summary: RouteSummary | undefined = result?.routes.find((r) => r.id === route.id)?.summary;
  const recommended = result?.ranking.recommended === route.id;
  const { root, line } = container();
  line(`Route ${routeLetter(routeIndex)}${recommended ? `, recommended (${spacing} mi)` : ""}`, true);
  line(`${miles(route.distance_mi)} · ${duration(route.travel_time_s)} driving`);
  line(`Arrives ${localTimeWithZone(new Date(Date.parse(route.arrival)).toISOString(), offset)}, origin time`);
  if (!summary) {
    line(`Weather for the ${spacing}-mile checkpoints is not scored yet; no risk summary.`);
    return root;
  }
  const levels = document.createElement("div");
  levels.style.marginTop = "4px";
  summary.miles_by_level.forEach((m, level) => {
    const row = document.createElement("div");
    row.textContent = `${LEVELS[level]}: ${miles(m)}`;
    levels.appendChild(row);
  });
  root.appendChild(levels);
  line(`Average risk ${summary.average_risk.toFixed(2)} (0 Low to 4 No Travel)`);
  if (summary.no_travel) badge(line("Has a No Travel checkpoint: do not take this route", true), 4);
  else if (result && !recommended) line(`Not recommended for the ${spacing}-mile checkpoints`);
  return root;
}
