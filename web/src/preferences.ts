// Only interface choices live here. Do not persist file paths or project data.
export const preferenceKey = "studio.appearance.v1";
export const subdivisions = [0, 1, 2, 3, 4, 8] as const;
export const spans = [2, 4, 8, 16, 32] as const;
export const bindings = ["FJ", "DK", "SL"] as const;
export const themes = ["dark", "light", "system"] as const;

export type Preferences = {
  theme: (typeof themes)[number];
  reduceMotion: boolean;
  protectEdits: boolean;
  keys: (typeof bindings)[number];
  reverse: boolean;
  snap: (typeof subdivisions)[number];
  span: (typeof spans)[number];
};
export const defaults: Preferences = {
  theme: "dark",
  reduceMotion: false,
  protectEdits: true,
  keys: "FJ",
  reverse: false,
  snap: 4,
  span: 8,
};
export function restorePreferences(raw: string | null): Preferences {
  if (!raw) return { ...defaults };
  try {
    const data: unknown = JSON.parse(raw);
    if (!data || typeof data !== "object" || Array.isArray(data))
      return { ...defaults };
    const p = data as Record<string, unknown>;
    return {
      theme: themes.find((item) => item === p.theme) ?? defaults.theme,
      keys: bindings.find((item) => item === p.keys) ?? defaults.keys,
      reverse: p.reverse === true,
      protectEdits: p.protectEdits !== false,
      reduceMotion: p.reduceMotion === true,
      snap: subdivisions.find((item) => item === p.snap) ?? defaults.snap,
      span: spans.find((item) => item === p.span) ?? defaults.span,
    };
  } catch {
    return { ...defaults };
  }
}
export function keyPair({
  keys,
  reverse,
}: Pick<Preferences, "keys" | "reverse">) {
  return reverse ? keys[1] + keys[0] : keys;
}
export function themeName(choice: Preferences["theme"], lightSystem: boolean) {
  return choice === "system" ? (lightSystem ? "light" : "dark") : choice;
}
export type Scheme = ReturnType<typeof themeName>;
export function snapLabel(n: number) {
  return n === 0 ? "不吸附" : n === 1 ? "吸附整拍" : "1/" + n + " 拍";
}
