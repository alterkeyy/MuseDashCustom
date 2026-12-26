import { Channel, invoke } from "@tauri-apps/api/core";
import { open, save } from "@tauri-apps/plugin-dialog";

export type Note = [number, number, string, number];
export type Grid = { bpm: number; origin: number; changes: [number, number][] };
export type Markers = {
  a: number | null;
  b: number | null;
  bookmarks: [number, string][];
};
export type Settings = {
  title: string;
  author: string;
  designer: string;
  romanized: string;
  keywords: string;
  scene: string;
  bpm: number;
  offset: number;
  density: number;
  level_density?: [number, number, number];
  pulse: number;
  first: number;
  style: string;
  features: string[];
  special: boolean;
  variable: boolean;
  unapplied: boolean;
  start: number;
  end: number;
  gain: number;
  fade: number;
  preview: number;
  length: number;
  stars: number[];
  levels: number[];
};
export type ProtectedRanges = Record<number, [number, number][]>;
export type Snapshot = {
  protected_ranges?: ProtectedRanges;
  offset: number;
  charts: Record<number, Note[]>;
  grids: Record<number, Grid>;
  history: [boolean, boolean];
  settings?: Settings;
};
export type Song = Snapshot & {
  settings: Settings;
  estimated?: Grid & { end: number };
  wave: number[];
  duration: number;
  markers: Markers;
  source: string | null;
  cover: string;
  attached: boolean;
  events: number;
};
export type Options = {
  track: number;
  start: number;
  length: number;
  manual_bpm: number;
  stem: string;
  device: string;
};
export const defaults: Options = {
  track: 1,
  start: 0,
  length: 0,
  manual_bpm: 0,
  stem: "mix",
  device: "auto",
};
export type Probe = { tracks?: string[]; members?: string[]; title?: string };
export type Report = {
  title: string;
  duration_seconds: number;
  charts: Record<
    number,
    {
      objects: number;
      last_bar: number;
      trimmed: number;
      tempo_changes: number;
      types: Record<string, number>;
      peak_groups: number;
      peak_at: number;
      gap_seconds: number;
      gap_at: number;
      bucket_seconds: number;
      buckets: number[];
      air_groups: number;
      ground_groups: number;
      hold_seconds: number;
      mash_seconds: number;
      cross_taps: number;
      min_lane_gap: {
        lane: number;
        at: number;
        next: number;
        seconds: number;
      } | null;
      dense: { groups: number; at: number; seconds: number } | null;
    }
  >;
};
export const labels: Record<string, string> = {
  "01": "单击",
  "04": "重击",
  "0F": "长按",
  "0E": "双押",
  "0G": "连打",
  "0H": "齿轮",
  "0A": "大型",
  "21": "幽灵",
  "22": "爱心",
  "23": "音符",
  "02": "上飘",
  "03": "下落",
};
export const levels = ["简单", "困难", "大师"];
export const range = (code: string) => code === "0F" || code === "0G";
export const bound = (n: number, a: number, b: number) =>
  Math.max(a, Math.min(b, n));
export function clock(t: number, decimals = true) {
  const ms = Math.max(0, Math.round(t * 1000));
  const pad = (n: number) => String(n).padStart(2, "0");
  return (
    pad(Math.floor(ms / 60000)) +
    ":" +
    pad(Math.floor(ms / 1000) % 60) +
    (decimals ? "." + String(ms % 1000).padStart(3, "0") : "")
  );
}
export const basename = (path: string) => path.split(/[\\/]/).pop() ?? "";
export const rpc = <T>(request: object) => invoke<T>("studio", { request });
export const sound = (preview: Settings | null = null) =>
  invoke<ArrayBuffer>("audio", { preview });
export const audition = (ticket: number, alternate: boolean) =>
  invoke<ArrayBuffer>("trial_audio", { ticket, alternate });
export const cancel = () => invoke("cancel");
export const choose = (title: string, extensions?: string[]) =>
  open({
    title,
    filters: extensions ? [{ name: title, extensions }] : undefined,
  });
export const albums = () =>
  open({
    title: "选择要打包的谱面",
    multiple: true,
    filters: [{ name: "谱包", extensions: ["mdm"] }],
  });
export async function destination(title: string, extension: string) {
  const name =
    title
      .replace(/[\\/:*?"<>|]/g, "_")
      .trim()
      .slice(0, 100) || "Untitled";
  const file = await save({
    title: "保存 " + extension.toUpperCase(),
    defaultPath: name + "." + extension,
    filters: [{ name: extension.toUpperCase(), extensions: [extension] }],
  });
  if (!file) return null;
  return file.toLowerCase().endsWith("." + extension)
    ? file
    : file + "." + extension;
}

export function currentGrid(song: Song, level: number) {
  const manual = song.grids[level];
  const { start, bpm, end } = song.settings;
  if (manual && manual.bpm === bpm && manual.origin === start) return manual;
  const auto = song.estimated;
  if (auto && auto.bpm === bpm && auto.origin === start && auto.end === end)
    return auto;
}
export function tempoMap(cfg: Settings, grid?: Grid) {
  const changes =
    cfg.variable &&
    !cfg.pulse &&
    grid?.origin === cfg.start &&
    grid.bpm === cfg.bpm
      ? grid.changes
      : [];
  const segments = [{ time: cfg.start, bar: 1, bpm: cfg.bpm }];
  for (const [bar, bpm] of changes) {
    const prev = segments[segments.length - 1];
    segments.push({
      bar,
      bpm,
      time: prev.time + ((bar - prev.bar) * 240) / prev.bpm,
    });
  }
  return segments;
}
export function snapTime(
  t: number,
  sub: number,
  map: ReturnType<typeof tempoMap>,
) {
  if (!sub) return t;
  let seg = map[0];
  for (const s of map) if (s.time <= t) seg = s;
  const step = 60 / (bound(seg.bpm, 40, 300) * sub);
  return seg.time + Math.round((t - seg.time) / step) * step;
}

export type BatchResult = {
  completed: number;
  failed: number;
  skipped: number;
  results: { input: string; path?: string; error?: string }[];
};
export async function batch(onProgress: (n: number, total: number) => void) {
  const files = await open({ multiple: true, title: "批量选择媒体或工程" });
  if (!files?.length) return;
  const directory = await open({
    directory: true,
    title: "选择输出目录 · 同名文件将跳过",
  });
  if (!directory) return;
  const progress = new Channel<number>();
  progress.onmessage = (n) => onProgress(n, files.length);
  onProgress(0, files.length);
  return invoke<BatchResult>("batch", { files, directory, progress });
}
