import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Typography from "@mui/material/Typography";

import { SPACINGS, type Spacing } from "../api/types";

interface Props {
  value: Spacing;
  onChange: (spacing: Spacing) => void;
}

/** Checkpoint spacing. All three are computed with the routes, so switching makes no request. */
export function SpacingSwitch({ value, onChange }: Props) {
  return (
    <div>
      <Typography variant="body2" color="text.secondary" id="spacing-label" gutterBottom>
        Weather checkpoint every
      </Typography>
      <ToggleButtonGroup
        exclusive
        fullWidth
        size="small"
        value={value}
        aria-labelledby="spacing-label"
        onChange={(_, v: Spacing | null) => v && onChange(v)}
      >
        {SPACINGS.map((s) => (
          <ToggleButton key={s} value={s}>{s} mi</ToggleButton>
        ))}
      </ToggleButtonGroup>
    </div>
  );
}
