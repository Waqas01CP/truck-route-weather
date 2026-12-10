// The map: routes, checkpoints coloured and lettered by level, a popup for the
// selected checkpoint, and the heatmap. Data is uploaded when an answer
// arrives; the slider and the route selection change paint only.
import { useEffect, useRef, useState } from "react";
import {
  Map as MapLibreMap, NavigationControl, Popup, ScaleControl, setWorkerUrl,
  type GeoJSONSource, type MapLayerMouseEvent,
} from "maplibre-gl";
// MapLibre finds its worker next to its own module by default, which a bundle
// does not keep; give it the worker built as its own file instead.
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";

import type { HeatmapResponse, Route, ScoredSpacing, Spacing } from "../api/types";
import { inchesPerHour, localTimeWithZone, miles, mph } from "../format";
import { LEVEL_FILL, LEVEL_INK, levelName, routeLetter } from "../levels";
import { boundsOf, CHECKPOINT_COLOR, checkpointFeatures, heatColor, heatFeatures, heatOpacity, routeFeatures, routeWidth } from "./layers";

export const STYLE_URL = "https://tiles.openfreemap.org/styles/positron";
setWorkerUrl(maplibreWorkerUrl);
const EMPTY = { type: "FeatureCollection" as const, features: [] };

export interface MapViewProps {
  routes: Route[];
  spacing: Spacing;
  result: ScoredSpacing | undefined;
  offsetMinutes: number;
  selectedRoute: string | null;
  selectedCheckpoint: { routeId: string; index: number } | null;
  heat: HeatmapResponse | undefined;
  heatOn: boolean;
  hour: number;
  /** Space at the top kept clear for the controls drawn over the map. */
  padTop: number;
  onSelectRoute: (id: string | null) => void;
  onSelectCheckpoint: (checkpoint: { routeId: string; index: number } | null) => void;
}

function addLayers(map: MapLibreMap) {
  map.addSource("heat", { type: "geojson", data: EMPTY });
  map.addSource("routes", { type: "geojson", data: EMPTY });
  map.addSource("checkpoints", { type: "geojson", data: EMPTY });
  map.addLayer({ id: "heat-fill", type: "fill", source: "heat", layout: { visibility: "none" },
    paint: { "fill-color": heatColor(0), "fill-opacity": heatOpacity(0), "fill-outline-color": "rgba(255,255,255,0.6)" } });
  map.addLayer({ id: "routes-casing", type: "line", source: "routes",
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": "#ffffff", "line-width": routeWidth(null, 11, 6, 8),
      "line-opacity": 0.9 } });
  map.addLayer({ id: "routes-line", type: "line", source: "routes",
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "color"], "line-width": routeWidth(null, 7, 3, 5),
      "line-opacity": routeWidth(null, 1, 0.35, 0.9) } });
  map.addLayer({ id: "checkpoints-circle", type: "circle", source: "checkpoints",
    paint: {
      "circle-color": CHECKPOINT_COLOR,
      // Size grows with the level as well as the zoom, so a calm route shows its
      // own colour and risky checkpoints stand out without relying on colour.
      "circle-radius": ["interpolate", ["linear"], ["zoom"],
        4, ["match", ["get", "level"], -1, 2.5, 0, 2, 1, 3.5, 2, 4.5, 3, 5.5, 4, 6.5, 2.5],
        7, ["match", ["get", "level"], -1, 5, 0, 4, 1, 6, 2, 7, 3, 8, 4, 9, 5],
        10, ["match", ["get", "level"], -1, 8, 0, 8, 1, 9, 2, 10, 3, 11, 4, 12, 8]],
      "circle-stroke-color": "#ffffff",
      "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 4, 0.75, 8, 2],
    } });
  map.addLayer({ id: "checkpoints-label", type: "symbol", source: "checkpoints", minzoom: 6.5,
    layout: { "text-field": ["get", "short"], "text-font": ["Noto Sans Bold"], "text-size": 9,
      "text-allow-overlap": true, "text-ignore-placement": true },
    paint: { "text-color": ["get", "ink"] } });
  map.addLayer({ id: "routes-label", type: "symbol", source: "routes",
    layout: { "symbol-placement": "line", "symbol-spacing": 280, "text-field": ["get", "letter"],
      "text-font": ["Noto Sans Bold"], "text-size": 14, "text-keep-upright": true },
    paint: { "text-color": ["get", "color"], "text-halo-color": "#ffffff",
      "text-halo-width": 2 } });
}

const START = { center: [-98.5, 39.5] as [number, number], zoom: 3.3 };

function popupContent(route: Route, routeIndex: number, spacing: Spacing, index: number,
                      result: ScoredSpacing | undefined, offset: number): HTMLElement {
  const key = String(spacing) as "10" | "25" | "50";
  const base = route.checkpoints[key][index];
  const scored = result?.routes.find((r) => r.id === route.id)?.checkpoints[index];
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
  const overall = line(`Overall: ${levelName(scored.level)}`, true);
  overall.style.marginTop = "4px";
  overall.style.padding = "2px 6px";
  overall.style.borderRadius = "4px";
  overall.style.background = LEVEL_FILL[scored.level];
  overall.style.color = LEVEL_INK[scored.level];
  line(`Counts ${miles(base.miles)} since the previous checkpoint`).style.color = "#666666";
  return root;
}

export function MapView(props: MapViewProps) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const popupRef = useRef<Popup | null>(null);
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const latest = useRef(props);
  latest.current = props;

  useEffect(() => {
    if (!container.current) return;
    const map = new MapLibreMap({
      container: container.current,
      style: STYLE_URL,
      center: START.center,
      zoom: START.zoom,
      attributionControl: { compact: false },
    });
    mapRef.current = map;
    map.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new ScaleControl({ unit: "imperial" }), "bottom-left");
    map.once("render", () => performance.mark("map-first-render"));
    map.once("idle", () => performance.mark("map-idle"));
    map.on("load", () => {
      performance.mark("map-load");
      addLayers(map);
      map.on("click", "checkpoints-circle", (e: MapLayerMouseEvent) => {
        const p = e.features?.[0]?.properties;
        if (p) latest.current.onSelectCheckpoint({ routeId: String(p.routeId), index: Number(p.index) });
      });
      map.on("click", "routes-line", (e: MapLayerMouseEvent) => {
        if (map.queryRenderedFeatures(e.point, { layers: ["checkpoints-circle"] }).length) return;
        const id = e.features?.[0]?.properties?.id;
        if (id) latest.current.onSelectRoute(String(id));
      });
      for (const layer of ["checkpoints-circle", "routes-line"]) {
        map.on("mouseenter", layer, () => { map.getCanvas().style.cursor = "pointer"; });
        map.on("mouseleave", layer, () => { map.getCanvas().style.cursor = ""; });
      }
      setReady(true);
    });
    map.on("error", (e) => {
      const message = String((e as unknown as { error?: Error }).error?.message ?? "");
      if (/style|tiles|Failed to fetch|NetworkError/i.test(message)) {
        setMapError("The base map could not be loaded. Routes and risk are still listed in the panel.");
      }
    });
    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Routes: upload once per answer.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    (map.getSource("routes") as GeoJSONSource).setData(routeFeatures(props.routes));
  }, [ready, props.routes]);

  // Fit the routes, clear of the controls over the map; again when those grow.
  useEffect(() => {
    const map = mapRef.current;
    const bounds = boundsOf(props.routes);
    if (!ready || !map || !bounds) return;
    // Animated: on a page's first trip, newly shown map content costs frame gaps
    // of 70 to 150 ms either way, and a jump gathered them into 265 ms tasks (measured).
    map.fitBounds(bounds, { padding: { top: props.padTop + 24, bottom: 48, left: 48, right: 48 }, duration: 600 });
  }, [ready, props.routes, props.padTop]);

  // Checkpoints of the selected spacing, coloured by level when scored.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    performance.mark("checkpoints-start");
    (map.getSource("checkpoints") as GeoJSONSource).setData(checkpointFeatures(props.routes, props.spacing, props.result));
    map.once("render", () => performance.measure("checkpoints-redraw", "checkpoints-start"));
  }, [ready, props.routes, props.spacing, props.result]);

  // Selected route: paint only.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const sel = props.selectedRoute;
    map.setPaintProperty("routes-line", "line-width", routeWidth(sel, 7, 3, 5));
    map.setPaintProperty("routes-line", "line-opacity", routeWidth(sel, 1, 0.35, 0.9));
    map.setPaintProperty("routes-casing", "line-width", routeWidth(sel, 11, 6, 8));
  }, [ready, props.selectedRoute]);

  // Heatmap data: once per answer.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    (map.getSource("heat") as GeoJSONSource).setData(props.heat ? heatFeatures(props.heat) : EMPTY);
  }, [ready, props.heat]);

  // Heatmap visibility and hour: paint and layout only, no data upload.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    map.setLayoutProperty("heat-fill", "visibility", props.heatOn ? "visible" : "none");
  }, [ready, props.heatOn]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    performance.mark("heat-hour-start");
    map.setPaintProperty("heat-fill", "fill-color", heatColor(props.hour));
    map.setPaintProperty("heat-fill", "fill-opacity", heatOpacity(props.hour));
    map.once("render", () => performance.measure("heat-hour", "heat-hour-start"));
  }, [ready, props.hour]);

  // Popup for the selected checkpoint.
  useEffect(() => {
    const map = mapRef.current;
    const previous = popupRef.current;
    popupRef.current = null; // before remove(), so its close event is not taken as the driver's
    previous?.remove();
    if (!ready || !map || !props.selectedCheckpoint) return;
    const routeIndex = props.routes.findIndex((r) => r.id === props.selectedCheckpoint!.routeId);
    const route = props.routes[routeIndex];
    const point = route?.checkpoints[String(props.spacing) as "10" | "25" | "50"][props.selectedCheckpoint.index];
    if (!route || !point) return;
    const popup = new Popup({ closeButton: true, maxWidth: "280px" })
      .setLngLat([point.lon, point.lat])
      .setDOMContent(popupContent(route, routeIndex, props.spacing, props.selectedCheckpoint.index,
        props.result, props.offsetMinutes))
      .addTo(map);
    popup.on("close", () => {
      if (popupRef.current === popup) latest.current.onSelectCheckpoint(null);
    });
    popupRef.current = popup;
  }, [ready, props.selectedCheckpoint, props.routes, props.spacing, props.result, props.offsetMinutes]);

  return (
    <Box sx={{ position: "relative", width: "100%", height: "100%" }}>
      <Box ref={container} sx={{ position: "absolute", inset: 0 }} data-testid="map" />
      {mapError && (
        <Alert severity="warning" sx={{ position: "absolute", top: 12, left: 12, right: 12, maxWidth: 520 }}>
          {mapError}
        </Alert>
      )}
    </Box>
  );
}
