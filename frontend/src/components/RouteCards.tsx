// One card per route: its summary, its risk for the selected spacing, and the
// markers the driver must see (Recommended, Do not take this route). The
// selected route also lists its checkpoints as a table.
import Box from "@mui/material/Box";
import Card from "@mui/material/Card";
import CardActionArea from "@mui/material/CardActionArea";
import CardContent from "@mui/material/CardContent";
import Chip from "@mui/material/Chip";
import Stack from "@mui/material/Stack";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";

import type { Route, RouteRisk } from "../api/types";
import { duration, exact, localTime, localTimeWithZone, miles, zoneLabel } from "../format";
import { LEVEL_FILL, LEVEL_INK, LEVELS, LEVEL_SHORT, ROUTE_COLORS, routeLetter } from "../levels";
import { currentResult, offsetMinutes, scored } from "../state/selectors";
import type { TripState } from "../state/trip";

interface Props {
  state: TripState;
  onSelect: (id: string | null) => void;
  onSelectCheckpoint: (routeId: string, index: number) => void;
}

const WAITING: Record<string, string> = {
  pending: "Waiting for weather",
  failed: "Weather failed",
  beyond_forecast: "Beyond the forecast",
  weather_missing: "Weather incomplete",
};

function LevelBar({ risk }: { risk: RouteRisk }) {
  const total = risk.summary.miles_by_level.reduce((a, b) => a + b, 0) || 1;
  const parts = risk.summary.miles_by_level
    .map((m, level) => ({ m, level }))
    .filter(({ m }) => m > 0);
  return (
    <Box>
      <Box sx={{ display: "flex", gap: "2px", height: 10, borderRadius: "4px", overflow: "hidden", my: 1 }}
           role="img" aria-label={parts.map(({ m, level }) => `${LEVELS[level]} ${miles(m)}`).join(", ")}>
        {parts.map(({ m, level }) => (
          <Box key={level} title={`${LEVELS[level]}: ${miles(m)}`}
               sx={{ flex: `${m / total} 0 0`, minWidth: 3, bgcolor: LEVEL_FILL[level] }} />
        ))}
      </Box>
      <Typography variant="caption" color="text.secondary">
        {parts.map(({ m, level }) => `${LEVELS[level]} ${miles(m)}`).join(" · ")}
        {` · average ${risk.summary.average_risk.toFixed(2)} of 4`}
      </Typography>
    </Box>
  );
}

function LevelBadge({ level }: { level: number }) {
  return (
    <Box component="span" sx={{ display: "inline-flex", alignItems: "center", gap: 0.5 }}>
      <Box component="span" aria-hidden sx={{
        display: "inline-grid", placeItems: "center", minWidth: 22, height: 18, px: 0.5, borderRadius: "9px",
        bgcolor: LEVEL_FILL[level], color: LEVEL_INK[level], fontSize: 10, fontWeight: 700,
      }}>{LEVEL_SHORT[level]}</Box>
      {LEVELS[level]}
    </Box>
  );
}

function CheckpointTable({ route, risk, offset, onSelect }: {
  route: Route; risk: RouteRisk; offset: number; onSelect: (index: number) => void;
}) {
  return (
    <Box sx={{ maxHeight: 280, overflow: "auto", mt: 1 }}>
      <Table size="small" stickyHeader aria-label={`Checkpoints of route ${route.id}`}
             sx={{ "& td, & th": { px: 0.5, py: 0.5, fontSize: 12 }, "& td": { whiteSpace: "nowrap" },
                   "& th": { lineHeight: 1.2, verticalAlign: "bottom" } }}>
        <TableHead>
          <TableRow>
            <TableCell>Mile</TableCell>
            <TableCell>ETA ({zoneLabel(offset)})</TableCell>
            <TableCell>Wind mph</TableCell>
            <TableCell>Rain in/h</TableCell>
            <TableCell>Snow in/h</TableCell>
            <TableCell>Level</TableCell>
          </TableRow>
        </TableHead>
        <TableBody>
          {risk.checkpoints.map((c, i) => (
            <TableRow key={i} hover onClick={() => onSelect(i)} sx={{ cursor: "pointer" }}>
              <TableCell>{c.mile.toFixed(0)}</TableCell>
              <TableCell>{localTime(c.eta, offset)}</TableCell>
              <TableCell>{exact(c.wind_mph, 1)}</TableCell>
              <TableCell>{exact(c.rain_in, 3)}</TableCell>
              <TableCell>{exact(c.snow_in, 3)}</TableCell>
              <TableCell><LevelBadge level={c.level} /></TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      <Typography variant="caption" color="text.secondary">
        Select a row to show the checkpoint on the map.
      </Typography>
    </Box>
  );
}

export function RouteCards({ state, onSelect, onSelectCheckpoint }: Props) {
  const data = state.routes.data;
  if (!data) return null;
  const result = currentResult(state);
  const ok = scored(result);
  const offset = offsetMinutes(state);
  return (
    <Stack spacing={1} aria-label="Routes">
      {data.routes.map((route, index) => {
        const risk = ok?.routes.find((r) => r.id === route.id);
        const recommended = ok?.ranking.recommended === route.id;
        const selected = state.selectedRoute === route.id;
        return (
          <Card key={route.id} sx={{
            borderLeft: `6px solid ${ROUTE_COLORS[index]}`,
            borderColor: selected ? "primary.main" : undefined,
            outline: selected ? "2px solid" : "none", outlineColor: "primary.main",
          }}>
            <CardActionArea onClick={() => onSelect(selected ? null : route.id)} aria-pressed={selected}>
              <CardContent sx={{ pb: 1.5 }}>
                <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap", rowGap: 0.5 }}>
                  <Typography variant="h2" component="h3">Route {routeLetter(index)}</Typography>
                  {route.source === "eco" && <Chip size="small" label="Economy route" variant="outlined" />}
                  {recommended && <Chip size="small" color="primary" label={`Recommended (${state.spacing} mi)`} />}
                  {risk?.summary.no_travel && <Chip size="small" color="error" label="Do not take this route" />}
                </Stack>
                <Typography variant="body2" sx={{ mt: 0.5 }}>
                  {miles(route.distance_mi)} · {duration(route.travel_time_s)}
                  {route.traffic_delay_s > 60 ? ` (incl. ${duration(route.traffic_delay_s)} traffic)` : ""}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  Arrives {localTimeWithZone(arrival(data.departure.utc, route.travel_time_s), offset)}, origin time
                </Typography>
                <Typography variant="caption" color="text.secondary" component="p">
                  Driving time without stops: rest breaks are not included.
                </Typography>
                {risk ? <LevelBar risk={risk} /> : (
                  <Typography variant="caption" color="text.secondary" component="p" sx={{ mt: 1 }}>
                    {result ? WAITING[result.state] ?? "" : state.risk.status === "error" ? "Weather failed" : "Scoring weather…"}
                  </Typography>
                )}
              </CardContent>
            </CardActionArea>
            {selected && risk && (
              <Box sx={{ px: 2, pb: 2 }}>
                <CheckpointTable route={route} risk={risk} offset={offset}
                                 onSelect={(i) => onSelectCheckpoint(route.id, i)} />
              </Box>
            )}
          </Card>
        );
      })}
    </Stack>
  );
}

// Every time on the page is in the origin's local time (one zone for the whole
// trip), so the arrival is computed from the departure rather than read with
// the destination's offset.
function arrival(departureUtc: string, travelSeconds: number): string {
  return new Date(Date.parse(departureUtc) + travelSeconds * 1000).toISOString();
}
