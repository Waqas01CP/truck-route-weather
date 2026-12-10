import Card from "@mui/material/Card";
import CardContent from "@mui/material/CardContent";
import Typography from "@mui/material/Typography";

import { reasonText } from "../reason";
import { currentResult, letterOf, scored } from "../state/selectors";
import type { TripState } from "../state/trip";

/** The recommended route for the selected spacing, and why (from the backend's ranking). */
export function Recommendation({ state }: { state: TripState }) {
  const result = scored(currentResult(state));
  if (!result || result.ranking.recommended === null) return null;
  const letter = letterOf(state);
  return (
    <Card sx={{ borderColor: "primary.main", borderWidth: 2 }} aria-label="Recommendation">
      <CardContent>
        <Typography variant="overline" color="text.secondary">
          Recommended for {state.spacing}-mile checkpoints
        </Typography>
        <Typography variant="h2" component="p">Route {letter(result.ranking.recommended)}</Typography>
        <Typography variant="body2" sx={{ mt: 0.5 }}>{reasonText(result.ranking.reasons, letter)}</Typography>
      </CardContent>
    </Card>
  );
}
