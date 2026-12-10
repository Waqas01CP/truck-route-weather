// Risk levels and the colours of the map.
//
// Levels are ordinal (Low < Moderate < High < Severe < No Travel), so they take
// one warm hue in five lightness steps; the ramp passes the ordinal checks
// (monotone lightness, adjacent steps at least 0.06 apart, the light end at
// least 2:1 on both the map background and white, one hue). A level is never
// shown by colour alone: markers carry a letter, cards and popups the name.
//
// Routes take three categorical hues that stay apart for colour-blind readers
// (deuteranopia and protanopia separation 13.1, normal vision 28.1, OKLab x100),
// and each route is always labelled with its letter.

export const LEVELS = ["Low", "Moderate", "High", "Severe", "No Travel"] as const;
export const LEVEL_SHORT = ["L", "M", "H", "S", "NT"] as const;
export const LEVEL_FILL = ["#e79252", "#d96926", "#c14410", "#9f2713", "#721d17"] as const;
export const LEVEL_INK = ["#0b0b0b", "#0b0b0b", "#ffffff", "#ffffff", "#ffffff"] as const;
export const UNSCORED_FILL = "#9e9e9e";
export const NO_VALUE_FILL = "#bdbdbd";

export const ROUTE_COLORS = ["#257de0", "#ee7fac", "#008a17"] as const;
export const ROUTE_LETTERS = ["A", "B", "C"] as const;

export function routeLetter(index: number): string {
  return ROUTE_LETTERS[index] ?? String(index + 1);
}

export function levelName(level: number): string {
  return LEVELS[level] ?? "Unknown";
}
