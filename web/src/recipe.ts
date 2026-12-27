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

export const styles: Record<string, string> = {
  phrases: "乐句编排",
  structure: "段落呼应",
  balanced: "均衡",
  mirror: "镜像",
  alternate: "上下交替",
  treble: "高频优先",
  bass: "低频优先",
};
export const features: Record<string, string> = {
  holds: "延音长按",
  cross: "跨轨点按",
  doubles: "双押",
  mash: "密集连打",
  gears: "地面齿轮",
  items: "爱心与音符",
  variants: "幽灵与变体",
};
