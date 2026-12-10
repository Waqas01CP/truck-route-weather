// Times are shown in the origin's local time with its UTC offset as the zone
// label; the backend works in UTC and reports the origin's offset at departure.

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function shifted(isoUtc: string, offsetMinutes: number): Date {
  return new Date(Date.parse(isoUtc) + offsetMinutes * 60_000);
}

function two(n: number): string {
  return String(n).padStart(2, "0");
}

export function zoneLabel(offsetMinutes: number): string {
  const sign = offsetMinutes < 0 ? "−" : "+";
  const abs = Math.abs(offsetMinutes);
  const minutes = abs % 60;
  return `UTC${sign}${Math.floor(abs / 60)}${minutes ? `:${two(minutes)}` : ""}`;
}

/** "Thu 08:11" in the origin's local time. */
export function localTime(isoUtc: string, offsetMinutes: number): string {
  const d = shifted(isoUtc, offsetMinutes);
  return `${DAYS[d.getUTCDay()]} ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`;
}

/** "Thu 08:11 (UTC−6)". */
export function localTimeWithZone(isoUtc: string, offsetMinutes: number): string {
  return `${localTime(isoUtc, offsetMinutes)} (${zoneLabel(offsetMinutes)})`;
}

export function duration(seconds: number): string {
  const minutes = Math.round(seconds / 60);
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return h ? `${h} h ${two(m)} min` : `${m} min`;
}

export function miles(value: number, digits = 1): string {
  return `${value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits })} mi`;
}

/**
 * The value with at least `minDigits` decimals, and more (up to 6) when it
 * needs them to be shown exactly. A shown value is then the value that was
 * scored, so it never sits on the other side of a level's boundary: 54.6 mph
 * shows as 54.6 (Severe), not 55 (the No Travel threshold).
 */
export function exact(value: number, minDigits: number): string {
  for (let d = minDigits; d < 6; d++) {
    const text = value.toFixed(d);
    if (Number(text) === value) return text;
  }
  return value.toFixed(6);
}

export function inchesPerHour(value: number): string {
  return `${exact(value, 3)} in/hr`;
}

export function mph(value: number): string {
  return `${exact(value, 1)} mph`;
}

/** Seconds from now until an ISO time, at least 0. */
export function secondsUntil(iso: string, now: number = Date.now()): number {
  return Math.max(0, Math.ceil((Date.parse(iso) - now) / 1000));
}

/** Tomorrow at 08:00 as a datetime-local value, the default departure. */
export function defaultDeparture(now: Date = new Date()): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1, 8, 0);
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T08:00`;
}
