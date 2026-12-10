// A place input with suggestions from the server, so an ambiguous name such as
// Springfield is resolved by choosing from a list.
import { useEffect, useMemo, useState } from "react";
import Autocomplete from "@mui/material/Autocomplete";
import CircularProgress from "@mui/material/CircularProgress";
import TextField from "@mui/material/TextField";

import { ApiFailure, type Api } from "../api/client";
import type { Place } from "../api/types";

const DEBOUNCE_MS = 250;

interface Props {
  label: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
  api: Api;
  error?: string;
}

export function PlaceField({ label, value, onChange, api, error }: Props) {
  const [input, setInput] = useState(value?.label ?? "");
  const [options, setOptions] = useState<Place[]>([]);
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    const query = input.trim();
    if (query.length < 2 || query === value?.label) {
      setOptions(value ? [value] : []);
      setLoading(false);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    const timer = setTimeout(async () => {
      try {
        const places = await api.places(query, controller.signal);
        setOptions(places);
        setProblem(null);
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") return;
        setOptions([]);
        setProblem(e instanceof ApiFailure ? e.message : "Place search failed. Please try again.");
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [input, value, api]);

  const helper = useMemo(() => error ?? problem ?? undefined, [error, problem]);

  return (
    <Autocomplete<Place, false, false, false>
      value={value}
      onChange={(_, place) => onChange(place)}
      inputValue={input}
      onInputChange={(_, text) => setInput(text)}
      options={options}
      filterOptions={(x) => x}
      getOptionLabel={(p) => p.label}
      isOptionEqualToValue={(a, b) => a.label === b.label && a.lat === b.lat && a.lon === b.lon}
      getOptionKey={(p) => `${p.label}|${p.lat}|${p.lon}`}
      loading={loading}
      noOptionsText={input.trim().length < 2 ? "Type at least 2 letters" : "No US place found"}
      renderOption={(props, option) => {
        const { key, ...rest } = props as typeof props & { key: string };
        return (
          <li key={key} {...rest}>
            <span>
              {option.label}
              <span style={{ color: "#666666", marginLeft: 8, fontSize: "0.8em" }}>{option.kind}</span>
            </span>
          </li>
        );
      }}
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          error={Boolean(helper)}
          helperText={helper}
          slotProps={{
            ...params.slotProps,
            input: {
              ...params.slotProps.input,
              endAdornment: (
                <>
                  {loading ? <CircularProgress color="inherit" size={18} /> : null}
                  {params.slotProps.input.endAdornment}
                </>
              ),
            },
          }}
        />
      )}
    />
  );
}
