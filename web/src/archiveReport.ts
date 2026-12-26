import type { PracticeReport } from "./practice";

type Totals = {
  objects: number;
  types: Record<string, number>;
  peak_groups: number;
};
type Track = {
  title: string;
  bpm: number;
  scene: string;
  charts: Record<number, Totals>;
  duration_seconds?: number;
  preview_seconds?: number;
  demo_sha256?: string;
};

export type ArchiveResult = (
  Track | { title: string; members: string[]; albums: Track[] } | PracticeReport
) & { file_bytes?: number; sha256?: string };

type Level = {
  level: number;
  groups: number;
  holds?: number;
  doubles?: number;
  mash?: number;
  peak?: number;
};
export type SongResult = {
  title: string;
  member?: string;
  bpm: number;
  scene?: string;
  duration?: number;
  demo?: string;
  preview?: number;
  levels: Level[];
};
export type Receipt = {
  path: string;
  at: number;
  title: string;
  state: "saved" | "verified" | "error";
  tracks: SongResult[];
  size?: number;
  checksum?: string;
  changed?: boolean;
  lastVerified?: string;
  error?: string;
};

function trackSummary(data: Track, member?: string): SongResult {
  return {
    member,
    title: data.title,
    bpm: data.bpm,
    scene: data.scene,
    duration: data.duration_seconds,
    demo: data.demo_sha256,
    preview: data.preview_seconds,
    levels: Object.entries(data.charts).map(([level, row]) => ({
      level: +level,
      groups: row.objects,
      holds: row.types["0F"] ?? 0,
      doubles: row.types["0E"] ?? 0,
      mash: row.types["0G"] ?? 0,
      peak: row.peak_groups,
    })),
  };
}

// Keep only the visible totals, never the entire density array or audio.
export function summarize(
  path: string,
  result: ArchiveResult,
  at: number,
): Receipt {
  let tracks: SongResult[];
  if ("albums" in result)
    tracks = result.albums.map((album, i) =>
      trackSummary(album, result.members[i]),
    );
  else if ("per_repeat" in result)
    tracks = [
      {
        title: result.title,
        bpm: result.bpm,
        duration: result.duration_seconds,
        levels: [{ level: result.level, groups: result.groups }],
      },
    ];
  else tracks = [trackSummary(result)];
  return {
    path,
    at,
    title: result.title,
    tracks,
    state: result.sha256 ? "verified" : "saved",
    size: result.file_bytes,
    checksum: result.sha256,
  };
}

export function remember(entries: Receipt[], next: Receipt): Receipt[] {
  const before = entries.find((x) => x.path === next.path);
  const previous = before?.checksum ?? before?.lastVerified;
  const changed = !!(next.checksum && previous && previous !== next.checksum);
  const lastVerified = next.state === "error" ? previous : undefined;
  return [
    { ...next, changed, lastVerified },
    ...entries.filter((x) => x.path !== next.path),
  ].slice(0, 8);
}

// Compare one value only, even if the clipboard contains several lines.
export function compareChecksum(actual: string, typed: string) {
  const expected = typed.trim();
  if (!expected) return "empty";
  if (!/^[a-f0-9]{64}$/i.test(expected)) return "invalid";
  return actual.toLowerCase() === expected.toLowerCase()
    ? "match"
    : "different";
}
