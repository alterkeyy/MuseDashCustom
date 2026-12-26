import { invoke } from "@tauri-apps/api/core";
import { useEffect, useMemo, useState } from "react";
import type { Grid, Settings, Song } from "./model";

export type Capacity = {
  max_bars: number;
  suggested_end: number | null;
  levels: Record<
    number,
    {
      first_overflow: number | null;
      last_bar: number | null;
      limit_end: number;
    }
  >;
};
type Timing = { capacity: Capacity; grid: Grid | null };
type Measurement = {
  charts: Song["charts"];
  grids: Song["grids"];
  settings: Settings;
  level: number;
};
type Cached = { request: Measurement; timing: Timing };

// Read-only measurements never acquire the foreground task slot or mark a
// draft dirty. Drop stale replies if the user changes track or export range.
export function useTiming(song: Song | null, level: number, busy: boolean) {
  const cfg = song?.settings;
  const request = useMemo<Measurement | null>(() => {
    if (
      !song ||
      !cfg ||
      cfg.start >= (cfg.end || song.duration) ||
      cfg.end > song.duration + 0.001
    )
      return null;
    return { charts: song.charts, grids: song.grids, settings: cfg, level };
  }, [
    song?.charts,
    song?.grids,
    cfg?.start,
    cfg?.end,
    cfg?.bpm,
    cfg?.variable,
    cfg?.pulse,
    cfg?.levels,
    cfg?.variable && !cfg.pulse ? level : 0,
  ]);
  const [response, cache] = useState<Cached | null>(null);
  const current = response?.request === request ? response.timing : null;
  useEffect(() => {
    if (!request || busy || current) return;
    let active = true;
    const timer = setTimeout(() => {
      invoke<Timing>("timing", {
        settings: request.settings,
        level: request.level,
      })
        .then((timing) => {
          if (active) cache({ request, timing });
        })
        .catch(() => {
          if (active) cache(null);
        }); // Export still checks against the actual BMS clock.
    }, 180);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [request, busy, current]);
  // Tempo depends on the original onsets, not the edited notes. Keep snap
  // alignment while a new edit is awaiting its capacity check.
  const grid =
    response?.request.grids === song?.grids && response?.request.level === level
      ? response.timing.grid
      : null;
  const view = useMemo(() => {
    if (
      !song ||
      !grid ||
      !response ||
      grid.origin !== song.settings.start ||
      grid.bpm !== song.settings.bpm ||
      response.request.settings.end !== song.settings.end
    )
      return song;
    return { ...song, estimated: { ...grid, end: song.settings.end } };
  }, [song, grid, response]);
  return { view, capacity: current?.capacity };
}

export function overflowed(c: Capacity | undefined): boolean {
  return !!c && Object.values(c.levels).some((u) => u.first_overflow !== null);
}
