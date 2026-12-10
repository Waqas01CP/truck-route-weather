import { useState, type FormEvent } from "react";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import CircularProgress from "@mui/material/CircularProgress";
import InputAdornment from "@mui/material/InputAdornment";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";

import type { Api, ApiFailure } from "../api/client";
import type { Place, TripInput } from "../api/types";
import { defaultDeparture } from "../format";
import { PlaceField } from "./PlaceField";

interface Props {
  api: Api;
  busy: boolean;
  error?: ApiFailure;
  onSubmit: (input: TripInput) => void;
}

// The API's input fields that the form shows a message beside.
export const FORM_FIELDS = ["origin", "destination", "departure", "load_lb"] as const;

/** True when the failure names a field the form highlights with its own message. */
export function namesFormField(error: ApiFailure | undefined): boolean {
  return FORM_FIELDS.some((name) => fieldError(error, name) !== undefined);
}

function fieldError(error: ApiFailure | undefined, name: string): string | undefined {
  const value = error?.fields?.[name];
  if (!value) return undefined;
  if (Array.isArray(value)) return String(value[0]);
  if (typeof value === "object") {
    const inner = Object.values(value as Record<string, unknown>)[0];
    return Array.isArray(inner) ? String(inner[0]) : String(inner);
  }
  return String(value);
}

export function TripForm({ api, busy, error, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [departure, setDeparture] = useState(defaultDeparture());
  const [load, setLoad] = useState("40000");
  const [touched, setTouched] = useState(false);

  const loadNumber = Number(load);
  const local = {
    origin: origin ? undefined : "Choose the origin from the list.",
    destination: destination ? undefined : "Choose the destination from the list.",
    departure: departure ? undefined : "Enter the departure date and time.",
    load: Number.isFinite(loadNumber) && loadNumber > 0 ? undefined : "Enter the load in pounds, above 0.",
  };
  const show = (name: keyof typeof local, server?: string) => server ?? (touched ? local[name] : undefined);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setTouched(true);
    if (!origin || !destination || local.departure || local.load) return;
    onSubmit({ origin, destination, departure, loadLb: loadNumber });
  };

  return (
    <Box component="form" onSubmit={submit} noValidate aria-label="Trip">
      <Stack spacing={2}>
        <PlaceField label="Origin" value={origin} onChange={setOrigin} api={api}
                    error={show("origin", fieldError(error, "origin"))} />
        <PlaceField label="Destination" value={destination} onChange={setDestination} api={api}
                    error={show("destination", fieldError(error, "destination"))} />
        <TextField
          label="Departure (local time at the origin)"
          type="datetime-local"
          value={departure}
          onChange={(e) => setDeparture(e.target.value)}
          error={Boolean(show("departure", fieldError(error, "departure")))}
          helperText={show("departure", fieldError(error, "departure"))}
          slotProps={{ inputLabel: { shrink: true } }}
        />
        <TextField
          label="Load weight"
          type="number"
          value={load}
          onChange={(e) => setLoad(e.target.value)}
          error={Boolean(show("load", fieldError(error, "load_lb")))}
          helperText={show("load", fieldError(error, "load_lb")) ?? "Cargo weight; the load rule uses it with wind speed."}
          slotProps={{ input: { endAdornment: <InputAdornment position="end">lb</InputAdornment> }, htmlInput: { min: 1, step: 100 } }}
        />
        <Button type="submit" variant="contained" size="large" disabled={busy}
                startIcon={busy ? <CircularProgress size={18} color="inherit" /> : null}>
          {busy ? "Finding truck routes…" : "Plan trip"}
        </Button>
      </Stack>
    </Box>
  );
}
