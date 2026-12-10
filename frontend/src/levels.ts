// Risk levels and the colours of the map.
//
// Low is green (safe), then amber, orange, red for Severe and black for No
// Travel. Lightness falls at every step (each step at least 0.06 in OKLCH
// lightness, Low at 2.01:1 on the map background), so the order still reads
// where hue does not, as for red-green colour-blind readers. With full colour
// vision neighbours are at least 15 apart (OKLab x100); for colour-blind
// readers they are closer (worst separation 7.3), so a
// level is never shown by colour alone: markers carry a letter and grow with
// the level, and cards, popups and the table name it.
//
// Routes take blue, magenta and light blue: none of the risk hues, and apart
// for colour-blind readers (worst separation 10.7, normal vision 26.7). Each
// route is always labelled with its letter.

export const LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"] as const;
export const LEVEL_SHORT = ["L", "M", "H", "S", "NT"] as const;
export const LEVEL_FILL = ["#57c35f", "#b29200", "#bc5400", "#970911", "#161616"] as const;
export const LEVEL_INK = ["#0b0b0b", "#0b0b0b", "#ffffff", "#ffffff", "#ffffff"] as const;
export const UNSCORED_FILL = "#9e9e9e";
export const NO_VALUE_FILL = "#bdbdbd";

export const ROUTE_COLORS = ["#1b64be", "#e24d8b", "#84b9f3"] as const;
export const ROUTE_LETTERS = ["A", "B", "C"] as const;

export function routeLetter(index: number): string {
  return ROUTE_LETTERS[index] ?? String(index + 1);
}

export function levelName(level: number): string {
  return LEVELS[level] ?? "Unknown";
}
