// Why the recommended route was chosen, in plain words, against every other
// route: for each, the first ranking preference on which they differ (from the
// backend's ranking), with both values. Routes decided by the same preference
// share one sentence.
import type { Reason, ReasonKey } from "./api/types";
import { duration, miles } from "./format";

// The ranking compares miles to 0.001, average risk to 0.0001 and time to
// 0.1 s; numbers are shown with just enough digits that two values which
// decided never read as equal.
function digitsApart(values: number[], format: (v: number, d: number) => string, min: number, max: number): number {
  for (let d = min; d < max; d++) {
    const shown = values.map((v) => format(v, d));
    if (shown.slice(1).every((s) => s !== shown[0])) return d;
  }
  return max;
}

const mileText = (v: number, d: number) => miles(v, d);
const riskText = (v: number, d: number) => v.toFixed(d);

function timeText(seconds: number, withSeconds: boolean): string {
  if (!withSeconds) return duration(seconds);
  const s = Math.round(seconds);
  return `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")} min ${String(s % 60).padStart(2, "0")} s`;
}

function names(list: string[]): string {
  return list.length < 2 ? list.join("") : `${list.slice(0, -1).join(", ")} and ${list[list.length - 1]}`;
}

function against(group: Reason[], label: (r: Reason) => string, format: (v: number) => string): string {
  const ours = format(group[0].recommended as number);
  if (group.length === 1) return `${ours} against ${format(group[0].other as number)}`;
  return `${ours} against ${names(group.map((r) => `${format(r.other as number)} on ${label(r)}`))}`;
}

function sentence(key: ReasonKey, group: Reason[], label: (r: Reason) => string): string {
  const others = names(group.map(label));
  const values = (r: Reason) => [r.recommended as number, r.other as number];
  const widest = (fmt: (v: number, d: number) => string, min: number, max: number) =>
    Math.max(...group.map((r) => digitsApart(values(r), fmt, min, max)));
  // Computed only for the keys that carry numbers.
  const distance = (v: number) => mileText(v, widest(mileText, 1, 3));
  const risk = (v: number) => riskText(v, widest(riskText, 2, 4));
  const time = (v: number) =>
    timeText(v, group.some((r) => duration(r.recommended as number) === duration(r.other as number)));
  switch (key) {
    case "only_route":
      return "It is the only truck route found for this trip.";
    case "no_travel":
      return `${others} ${group.length > 1 ? "have" : "has"} a No Travel checkpoint; this route has none.`;
    case "severe_miles":
      return `Fewer Severe miles than ${others}: ${against(group, label, distance)}.`;
    case "high_miles":
      return `Same Severe miles as ${others}, fewer High miles: ${against(group, label, distance)}.`;
    case "average_risk":
      return `Same Severe and High miles as ${others}, lower average risk: ${against(group, label, risk)} (0 Low to 4 No Travel).`;
    case "travel_time":
      return `Same risk as ${others}, shorter travel time: ${against(group, label, time)}.`;
    case "tie":
      return `Ties with ${others} on every measure; listed first by the routing service.`;
  }
}

export function reasonText(reasons: Reason[] | null, letterOf: (id: string) => string): string {
  const label = (r: Reason) => `Route ${letterOf(r.other_id ?? "")}`;
  const groups = new Map<ReasonKey, Reason[]>();
  for (const r of reasons ?? []) groups.set(r.key, [...(groups.get(r.key) ?? []), r]);
  return [...groups].map(([key, group]) => sentence(key, group, label)).join(" ");
}
