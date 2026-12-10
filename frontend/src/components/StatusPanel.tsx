// Every state of the trip that the driver must know about, in plain words:
// routes loading or failed, fewer routes, weather loading, pending with when it
// is retried (automatically), failed (with Try again), beyond the forecast,
// missing values, and every route No Travel.
import type { ReactElement } from "react";
import Alert from "@mui/material/Alert";
import AlertTitle from "@mui/material/AlertTitle";
import Button from "@mui/material/Button";
import LinearProgress from "@mui/material/LinearProgress";
import Stack from "@mui/material/Stack";

import { SPACINGS, type SpacingKey } from "../api/types";
import { localTimeWithZone, secondsUntil } from "../format";
import { currentResult, offsetMinutes } from "../state/selectors";
import type { TripState } from "../state/trip";
import { namesFormField } from "./TripForm";
import { useNow } from "./useNow";

interface Props {
  state: TripState;
  onRetry: () => void;
}

function when(iso: string, offset: number, now: number): string {
  const s = secondsUntil(iso, now);
  return `${localTimeWithZone(iso, offset)}${s > 0 ? `, in ${s} s` : ", now"}`;
}

export function StatusPanel({ state, onRetry }: Props) {
  const routes = state.routes;
  const risk = state.risk;
  const result = currentResult(state);
  const offset = offsetMinutes(state);
  const pendingSomewhere = Boolean(risk.data?.retry_at);
  const now = useNow(pendingSomewhere);
  const retry = <Button color="inherit" size="small" onClick={onRetry}>Try again</Button>;
  const items: ReactElement[] = [];

  if (routes.status === "loading") {
    items.push(
      <Alert key="routing" severity="info" icon={false}>
        Finding truck routes…
        <LinearProgress sx={{ mt: 1 }} />
      </Alert>,
    );
  }
  if (routes.status === "error" && routes.error) {
    items.push(
      <Alert key="routes-error" severity="error">
        <AlertTitle>The trip could not be planned</AlertTitle>
        {namesFormField(routes.error) ? "Check the highlighted field." : routes.error.message}
      </Alert>,
    );
  }
  for (const notice of routes.data?.notices ?? []) {
    items.push(<Alert key={`route-notice-${notice.code}`} severity="info">{notice.message}</Alert>);
  }
  if (routes.status === "done" && risk.status === "loading" && !risk.data) {
    items.push(
      <Alert key="weather-loading" severity="info" icon={false}>
        Routes found. Getting the weather at every checkpoint…
        <LinearProgress sx={{ mt: 1 }} />
      </Alert>,
    );
  }
  if (risk.status === "error" && risk.error) {
    items.push(
      <Alert key="risk-error" severity="error" action={retry}>
        <AlertTitle>Weather could not be loaded</AlertTitle>
        {risk.error.message}
      </Alert>,
    );
  }

  const label = `${state.spacing}-mile checkpoints`;
  // Once automatic retries have stopped (an error is shown), pending is not
  // described as retrying.
  const retrying = risk.status !== "error";
  if (result?.state === "pending" && retrying) {
    items.push(
      <Alert key="pending" severity="info">
        <AlertTitle>More weather is loading for the {label}</AlertTitle>
        The weather service allows a limited number of locations per minute. {result.missing} checkpoint
        {result.missing === 1 ? "" : "s"} still wait; retrying automatically at {when(result.retry_at, offset, now)}.
        <LinearProgress sx={{ mt: 1 }} />
      </Alert>,
    );
  } else if (result?.state === "failed") {
    items.push(
      <Alert key="failed" severity="error" action={retry}>
        <AlertTitle>Weather for the {label} failed</AlertTitle>
        {result.message}
      </Alert>,
    );
  } else if (result?.state === "beyond_forecast") {
    items.push(
      <Alert key="beyond" severity="warning">
        <AlertTitle>Beyond the weather forecast</AlertTitle>
        {result.message} Choose an earlier departure.
      </Alert>,
    );
  } else if (result?.state === "weather_missing") {
    items.push(
      <Alert key="missing" severity="warning" action={retry}>
        <AlertTitle>Weather is incomplete for the {label}</AlertTitle>
        {result.message}
      </Alert>,
    );
  } else if (result?.state === "scored" && result.ranking.recommended === null) {
    items.push(
      <Alert key="no-route" severity="error">
        <AlertTitle>No route is safe at this departure time</AlertTitle>
        Every route has a No Travel checkpoint with the {label}. All routes are still shown.
      </Alert>,
    );
  }

  if (risk.data && result?.state === "scored") {
    const others = SPACINGS.filter((s) => s !== state.spacing)
      .map((s) => ({ s, r: risk.data!.spacings[String(s) as SpacingKey] }))
      .filter(({ r }) => r.state === "pending");
    if (others.length && risk.data.retry_at && retrying) {
      items.push(
        <Alert key="others-pending" severity="info" variant="outlined">
          Weather for the {others.map(({ s }) => `${s}-mile`).join(" and ")} checkpoints is still loading;
          retrying automatically at {when(risk.data.retry_at, offset, now)}.
        </Alert>,
      );
    }
  }

  return items.length ? <Stack spacing={1} aria-live="polite">{items}</Stack> : null;
}
