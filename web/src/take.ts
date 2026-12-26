import type { Trial } from "./Variation";

export type Lane = 11 | 12;
export type Stroke = [number, Lane, number];
export type Span = { a: number; b: number };
export type Recorded = Span & { strokes: Stroke[] };
export type Take = Recorded & {
  level: number;
  mode: "layer" | "replace";
  snap: number;
  adjustMs: number;
  holds: boolean;
};
export type RecordedTrial = Trial & {
  recording: {
    keys: number;
    pairs: number;
    accepted: number;
    skipped: number;
    blocked: number;
  };
};

// Only song time belongs in a take. Pause, slower playback, URL loading and
// frame jitter must never be added to recorded offsets.
export class KeyTake {
  readonly a: number;
  readonly b: number;
  readonly strokes: Stroke[] = [];
  private owners = new Map<Lane, { id: string; stroke: Stroke }>();
  private last = new Map<Lane, Stroke>();
  constructor({ a, b }: Span) {
    this.a = a;
    this.b = b;
  }
  down(lane: Lane, id: string, at: number) {
    const t = Math.floor(at);
    const prior = this.last.get(lane);
    if (
      !Number.isFinite(at) ||
      t < this.a ||
      t >= this.b ||
      this.owners.has(lane) ||
      this.strokes.length >= 16383 ||
      (prior && (t <= prior[0] || t < prior[2]))
    )
      return false;
    const stroke: Stroke = [t, lane, t];
    this.strokes.push(stroke);
    this.last.set(lane, stroke);
    this.owners.set(lane, { id, stroke });
    return true;
  }
  up(lane: Lane, id: string, at: number) {
    const held = this.owners.get(lane);
    if (!held || held.id !== id || !Number.isFinite(at)) return false;
    held.stroke[2] = Math.min(this.b, Math.max(held.stroke[0], Math.floor(at)));
    this.owners.delete(lane);
    return true;
  }
  pressed(lane: Lane) {
    return this.owners.has(lane);
  }
  finish(at: number): Recorded | null {
    if (!Number.isFinite(at) || at - this.a < 250 || !this.strokes.length)
      return null;
    const end = Math.min(this.b, Math.floor(at));
    for (const [lane, { id }] of this.owners) this.up(lane, id, end);
    // A press right at Stop or B must not move an earlier selection edge.
    const strokes = this.strokes
      .filter(([down]) => down < end)
      .map(([down, lane, up]): Stroke => [down, lane, Math.min(up, end)]);
    return strokes.length ? { a: this.a, b: end, strokes } : null;
  }
}

export function keyLane(code: string, keys = "FJ"): Lane | undefined {
  if (code === "Key" + keys[0]) return 11;
  if (code === "Key" + keys[1]) return 12;
}
