import type { Settings } from "./model";

export function generation(s: Settings) {
  const {
    bpm,
    offset,
    density,
    level_density,
    pulse,
    first,
    style,
    features,
    special,
    unapplied,
  } = s;
  return {
    bpm,
    offset,
    density,
    level_density,
    pulse,
    first,
    style,
    features,
    special,
    unapplied,
  };
}

// A previously saved v1 draft may have no known settings for its chart.
// Never manufacture a baseline from values marked as pending.
export function initialRecipe(
  settings: Settings,
  applied?: Settings,
): Settings | null {
  return settings.unapplied ? (applied ?? null) : settings;
}

export function pendingRecipe(
  next: Settings,
  applied: Settings | null,
): Settings {
  if (
    applied &&
    next.bpm === applied.bpm &&
    next.density === applied.density &&
    (next.level_density === applied.level_density ||
      next.level_density?.every((v, i) => v === applied.level_density?.[i])) &&
    next.pulse === applied.pulse &&
    next.first === applied.first &&
    next.style === applied.style &&
    next.special === applied.special &&
    next.features.length === applied.features.length &&
    applied.features.every((f) => next.features.includes(f))
  ) {
    // Preserve stored feature order for the native session's equality check.
    return { ...next, features: applied.features, unapplied: false };
  }
  return { ...next, unapplied: true };
}
