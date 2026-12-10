// Map data and paint expressions, as plain functions so they can be tested
// without a map. Coordinates from the API are [lat, lon]; GeoJSON wants [lon, lat].
import type { ExpressionSpecification } from "maplibre-gl";
import type { Feature, FeatureCollection, LineString, Point, Polygon } from "geojson";

import type { HeatmapResponse, Route, ScoredSpacing, Spacing, SpacingKey } from "../api/types";
import { LEVEL_FILL, LEVEL_INK, LEVEL_SHORT, NO_VALUE_FILL, ROUTE_COLORS, routeLetter, UNSCORED_FILL } from "../levels";

export function routeFeatures(routes: Route[]): FeatureCollection<LineString> {
  return {
    type: "FeatureCollection",
    features: routes.map((r, i) => ({
      type: "Feature",
      properties: { id: r.id, letter: routeLetter(i), color: ROUTE_COLORS[i] ?? "#666666" },
      geometry: { type: "LineString", coordinates: r.line.map(([lat, lon]) => [lon, lat]) },
    })),
  };
}

/** Checkpoints of the selected spacing; level -1 means not scored yet (grey, no letter). */
export function checkpointFeatures(routes: Route[], spacing: Spacing,
                                   result: ScoredSpacing | undefined): FeatureCollection<Point> {
  const key = String(spacing) as SpacingKey;
  const features: Feature<Point>[] = [];
  routes.forEach((route) => {
    const risk = result?.routes.find((r) => r.id === route.id);
    route.checkpoints[key].forEach((c, index) => {
      const level = risk ? risk.checkpoints[index]?.level ?? -1 : -1;
      features.push({
        type: "Feature",
        properties: {
          routeId: route.id,
          index,
          level,
          short: level >= 0 ? LEVEL_SHORT[level] : "",
          ink: level >= 0 ? LEVEL_INK[level] : "#ffffff",
        },
        geometry: { type: "Point", coordinates: [c.lon, c.lat] },
      });
    });
  });
  return { type: "FeatureCollection", features };
}

export function boundsOf(routes: Route[]): [[number, number], [number, number]] | null {
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  for (const r of routes) {
    for (const [lat, lon] of r.line) {
      w = Math.min(w, lon); e = Math.max(e, lon); s = Math.min(s, lat); n = Math.max(n, lat);
    }
  }
  return Number.isFinite(w) ? [[w, s], [e, n]] : null;
}

/** One polygon per cell with its 49 hourly levels as properties h0..h48. */
export function heatFeatures(heat: HeatmapResponse): FeatureCollection<Polygon> {
  const half = heat.cell_deg / 2;
  return {
    type: "FeatureCollection",
    features: heat.cells.map(([lat, lon], cell) => {
      const properties: Record<string, string> = {};
      heat.levels.forEach((hour, h) => { properties[`h${h}`] = hour[cell] ?? "-"; });
      return {
        type: "Feature",
        properties,
        geometry: {
          type: "Polygon",
          coordinates: [[[lon - half, lat - half], [lon + half, lat - half], [lon + half, lat + half],
            [lon - half, lat + half], [lon - half, lat - half]]],
        },
      };
    }),
  };
}

/** Fill colour for one hour: a paint change only, no data upload. "-" (loading) is transparent. */
export function heatColor(hour: number): ExpressionSpecification {
  return ["match", ["get", `h${hour}`],
    "0", LEVEL_FILL[0], "1", LEVEL_FILL[1], "2", LEVEL_FILL[2], "3", LEVEL_FILL[3], "4", LEVEL_FILL[4],
    "?", NO_VALUE_FILL, "rgba(0,0,0,0)"];
}

/** Riskier cells are more opaque, so a calm corridor does not read as alarming. */
export function heatOpacity(hour: number): ExpressionSpecification {
  return ["match", ["get", `h${hour}`], "0", 0.3, "1", 0.5, "2", 0.6, "3", 0.7, "4", 0.8, "?", 0.5, 0];
}

export const CHECKPOINT_COLOR: ExpressionSpecification = ["match", ["get", "level"],
  0, LEVEL_FILL[0], 1, LEVEL_FILL[1], 2, LEVEL_FILL[2], 3, LEVEL_FILL[3], 4, LEVEL_FILL[4], UNSCORED_FILL];

/** Route paint: one value for every route, or the selected route against the others. */
export function routeWidth(selected: string | null, on: number, off: number, none: number): ExpressionSpecification | number {
  return selected ? ["case", ["==", ["get", "id"], selected], on, off] : none;
}
