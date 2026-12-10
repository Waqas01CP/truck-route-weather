// Heatmap toggle, hour slider with clock labels in the origin's time, legend,
// and the heatmap's own state (loading, pending with when, failed, missing).
import type { ReactElement } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import FormControlLabel from "@mui/material/FormControlLabel";
import LinearProgress from "@mui/material/LinearProgress";
import Paper from "@mui/material/Paper";
import Slider from "@mui/material/Slider";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import Typography from "@mui/material/Typography";

import type { HeatmapResponse } from "../api/types";
import { localTime, localTimeWithZone, secondsUntil, zoneLabel } from "../format";
import { LEVEL_FILL, LEVELS, NO_VALUE_FILL } from "../levels";
import type { CallState } from "../state/trip";
import { useNow } from "./useNow";

interface Props {
  heat: CallState<HeatmapResponse>;
  hasRoutes: boolean;
  waitingForRisk: boolean;
  on: boolean;
  hour: number;
  offsetMinutes: number;
  onToggle: (on: boolean) => void;
  onHour: (hour: number) => void;
  onRetry: () => void;
}

function Legend() {
  const items: [string, string, string?][] = [
    ...LEVELS.map((label, i) => [label, LEVEL_FILL[i]] as [string, string]),
    ["No data", NO_VALUE_FILL],
    ["Loading", "transparent", "1px dashed #666666"],
  ];
  return (
    <Box component="ul" aria-label="Heatmap legend" sx={{ display: "flex", flexWrap: "wrap", columnGap: 1, rowGap: 0.25, m: 0, p: 0, listStyle: "none" }}>
      {items.map(([label, color, border]) => (
        <Box component="li" key={label} sx={{ display: "flex", alignItems: "center", gap: 0.5, fontSize: 12 }}>
          <Box component="span" aria-hidden sx={{ width: 12, height: 12, borderRadius: "2px", bgcolor: color, border: border ?? "none" }} />
          {label}
        </Box>
      ))}
    </Box>
  );
}

export function HeatControls(p: Props) {
  const data = p.heat.data;
  const now = useNow(data?.state === "pending");
  const hours = data?.hours ?? [];
  const label = (h: number) => (hours[h] ? localTime(hours[h], p.offsetMinutes) : "");
  const marks = [0, 12, 24, 36, 48].map((h) => ({ value: h, label: hours[h] ? `+${h} h` : "" }));

  let status: ReactElement | null = null;
  if (p.heat.status === "error" && p.heat.error) {
    status = <Alert severity="error" action={<Button size="small" color="inherit" onClick={p.onRetry}>Try again</Button>}>
      {p.heat.error.message}</Alert>;
  } else if (!data && p.waitingForRisk) {
    status = <Typography variant="caption">The heatmap loads after the checkpoints' weather.</Typography>;
  } else if (!data && p.heat.status === "loading") {
    status = <Box><Typography variant="caption">Loading the heatmap…</Typography><LinearProgress /></Box>;
  } else if (data?.state === "pending" && data.retry_at) {
    const s = secondsUntil(data.retry_at, now);
    status = (
      <Alert severity="info" icon={false} sx={{ py: 0 }}>
        {data.loaded} of {data.total} areas loaded; the rest load automatically at{" "}
        {localTimeWithZone(data.retry_at, p.offsetMinutes)}{s > 0 ? `, in ${s} s` : ""}.
        <LinearProgress sx={{ mt: 0.5 }} />
      </Alert>
    );
  } else if (data?.state === "failed") {
    status = <Alert severity="error" action={<Button size="small" color="inherit" onClick={p.onRetry}>Try again</Button>}>
      {data.message}</Alert>;
  }

  return (
    <Paper elevation={3} sx={{ px: 1.5, py: 1, width: 300, maxWidth: "calc(100vw - 24px)" }} aria-label="Heatmap controls">
      <FormControlLabel
        control={<Switch checked={p.on} onChange={(e) => p.onToggle(e.target.checked)} disabled={!p.hasRoutes} />}
        label="Weather heatmap"
      />
      {p.on && (
        <Stack spacing={1}>
          {data && hours.length > 0 && (
            <>
              <Typography variant="body2" aria-live="polite">
                <strong>{localTimeWithZone(hours[p.hour], p.offsetMinutes)}</strong>, +{p.hour} h, origin time
              </Typography>
              <Box sx={{ px: 1, pb: 2 }}>
              <Slider
                value={p.hour}
                min={0}
                max={hours.length - 1}
                step={1}
                marks={marks}
                onChange={(_, v) => p.onHour(v as number)}
                getAriaValueText={(h) => `${label(h)} ${zoneLabel(p.offsetMinutes)}`}
                aria-label="Forecast hour"
              />
              </Box>
              <Legend />
              {data.notice && <Typography variant="caption">{data.notice.message}</Typography>}
            </>
          )}
          {status}
        </Stack>
      )}
    </Paper>
  );
}
