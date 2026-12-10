// The recommendation's reason in plain words, from the ranking preference the
// backend reports as deciding between the first and second route.
import type { Reason } from "./api/types";
import { duration, miles } from "./format";

export function reasonText(reason: Reason | null, letterOf: (id: string) => string): string {
  if (!reason) return "";
  const other = reason.runner_up_id ? `Route ${letterOf(reason.runner_up_id)}` : "the next route";
  const a = reason.recommended as number;
  const b = reason.runner_up as number;
  switch (reason.key) {
    case "only_route":
      return "It is the only truck route found for this trip.";
    case "no_travel":
      return `${other} has a No Travel checkpoint; this route has none.`;
    case "severe_miles":
      return `Fewest Severe miles: ${miles(a)} against ${miles(b)} on ${other}.`;
    case "high_miles":
      return `Severe miles equal ${other}'s; fewest High miles: ${miles(a)} against ${miles(b)}.`;
    case "average_risk":
      return `Severe and High miles equal ${other}'s; lower average risk: ${a.toFixed(2)} against ${b.toFixed(2)} (0 Low to 4 No Travel).`;
    case "travel_time":
      return `Risk equals ${other}'s; shorter travel time: ${duration(a)} against ${duration(b)}.`;
    case "tie":
      return `Ties with ${other} on every measure; listed first by the routing service.`;
  }
}
