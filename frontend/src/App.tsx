// Layout: a left panel with the inputs, spacing switch, status, recommendation
// and route cards; the map fills the rest with the heatmap controls on top.
// On a narrow window the map sits above the panel.
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import Box from "@mui/material/Box";
import Divider from "@mui/material/Divider";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import useMediaQuery from "@mui/material/useMediaQuery";
import { useTheme } from "@mui/material/styles";

import { api as defaultApi, type Api } from "./api/client";
import { HeatControls } from "./components/HeatControls";
import { Recommendation } from "./components/Recommendation";
import { RouteCards } from "./components/RouteCards";
import { SpacingSwitch } from "./components/SpacingSwitch";
import { StatusPanel } from "./components/StatusPanel";
import { TripForm } from "./components/TripForm";
import { currentResult, offsetMinutes, scored } from "./state/selectors";
import { useTrip } from "./state/useTrip";

const MapView = lazy(() => import("./map/MapView").then((m) => ({ default: m.MapView })));

export function App({ api = defaultApi }: { api?: Api }) {
  const { state, dispatch, submit, retryWeather } = useTrip(api);
  const theme = useTheme();
  const narrow = useMediaQuery(theme.breakpoints.down("md"));
  const routes = state.routes.data?.routes ?? [];
  const offset = offsetMinutes(state);
  const riskOutstanding = state.risk.data ? state.risk.data.outstanding > 0 : true;

  // The heatmap panel sits over the top of the map; its height keeps the routes clear of it.
  const panelRef = useRef<HTMLDivElement>(null);
  const [panelHeight, setPanelHeight] = useState(0);
  useEffect(() => {
    const el = panelRef.current;
    if (!el || typeof ResizeObserver === "undefined") return; // without it, only the fixed margin applies
    const observer = new ResizeObserver(() => setPanelHeight(Math.round(el.getBoundingClientRect().height)));
    observer.observe(el);
    return () => observer.disconnect();
  }, [narrow]);

  // Time from an answer arriving to the frame that shows it (readable in DevTools).
  useEffect(() => {
    if (state.routes.data) requestAnimationFrame(() => performance.measure("routes-shown", "routes-received"));
  }, [state.routes.data]);
  useEffect(() => {
    if (state.risk.data) requestAnimationFrame(() => performance.measure("risk-shown", "risk-received"));
  }, [state.risk.data]);

  const panel = (
    <Stack spacing={2} sx={{ p: 2 }}>
      <Box>
        <Typography variant="h1">Truck route weather</Typography>
        <Typography variant="body2" color="text.secondary">
          Compare up to three truck routes by weather risk along the way, load and travel time.
        </Typography>
      </Box>
      <TripForm api={api} busy={state.routes.status === "loading"} error={state.routes.error} onSubmit={submit} />
      {state.routes.status !== "idle" && <Divider />}
      <StatusPanel state={state} onRetry={retryWeather} />
      {routes.length > 0 && (
        <>
          <SpacingSwitch value={state.spacing} onChange={(spacing) => dispatch({ type: "spacing", spacing })} />
          <Recommendation state={state} />
          <RouteCards
            state={state}
            onSelect={(id) => dispatch({ type: "selectRoute", id })}
            onSelectCheckpoint={(routeId, index) => dispatch({ type: "selectCheckpoint", checkpoint: { routeId, index } })}
          />
        </>
      )}
    </Stack>
  );

  const map = (
    <Box sx={narrow ? { position: "relative", height: "55vh", flexShrink: 0 } : { position: "relative", flex: 1, minHeight: 0 }}>
      <Suspense fallback={<Box sx={{ p: 2 }}>Loading the map…</Box>}>
        <MapView
          routes={routes}
          spacing={state.spacing}
          result={scored(currentResult(state))}
          offsetMinutes={offset}
          selectedRoute={state.selectedRoute}
          selectedCheckpoint={state.selectedCheckpoint}
          heat={state.heat.data}
          heatOn={state.heatOn}
          hour={state.hour}
          padTop={panelHeight + 12}
          onSelectRoute={(id) => dispatch({ type: "selectRoute", id })}
          onSelectCheckpoint={(checkpoint) => dispatch({ type: "selectCheckpoint", checkpoint })}
        />
      </Suspense>
      <Box ref={panelRef} sx={{ position: "absolute", top: 12, right: 12 }}>
        <HeatControls
          heat={state.heat}
          hasRoutes={routes.length > 0}
          waitingForRisk={Boolean(state.routes.data?.weather_plan.heatmap_after_risk) && riskOutstanding && !state.heat.data}
          riskFailed={state.risk.status === "error"}
          on={state.heatOn}
          hour={state.hour}
          offsetMinutes={offset}
          onToggle={(on) => dispatch({ type: "heatOn", on })}
          onHour={(hour) => dispatch({ type: "hour", hour })}
          onRetry={retryWeather}
        />
      </Box>
    </Box>
  );

  return narrow ? (
    <Box sx={{ display: "flex", flexDirection: "column", minHeight: "100vh" }}>
      {map}
      <Box component="main">{panel}</Box>
    </Box>
  ) : (
    <Box sx={{ display: "flex", height: "100vh" }}>
      <Box component="main" sx={{ width: 420, flexShrink: 0, overflowY: "auto", borderRight: 1, borderColor: "divider", bgcolor: "background.paper" }}>
        {panel}
      </Box>
      {map}
    </Box>
  );
}
