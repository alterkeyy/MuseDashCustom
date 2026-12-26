import type { Song } from "./model";

export type Checkpoint = {
  path: string;
  written: Song;
  time: number;
  paused: boolean;
};
export type Waiting<T> = { version: T; first: number; last: number };

// Saving the main file may change the caption without changing any persisted
// field. Keep the recovery indicator independent of the main file's dirty flag.
export function changed(a: Song, b: Song) {
  return (
    a.settings !== b.settings ||
    a.charts !== b.charts ||
    a.markers !== b.markers ||
    a.grids !== b.grids ||
    a.protected_ranges !== b.protected_ranges ||
    a.cover !== b.cover
  );
}

// Use a monotonic clock. An open dialog or a busy engine postpones the write,
// but must not restart the inactivity or maximum pending interval.
export function trackChanges<T>(
  prior: Waiting<T> | null,
  version: T,
  now: number,
): Waiting<T> {
  if (!prior) return { version, first: now, last: now };
  return version === prior.version
    ? prior
    : { version, first: prior.first, last: now };
}
export function saveDelay<T>({ first, last }: Waiting<T>, now: number) {
  return Math.max(0, Math.min(last + 60_000, first + 300_000) - now);
}
