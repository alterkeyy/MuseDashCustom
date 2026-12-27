import type { Note, Snapshot, SongSection } from "./model";

export type EditResult = Pick<Snapshot, "history" | "offset"> &
  Partial<
    Pick<Snapshot, "settings" | "charts" | "grids" | "protected_ranges">
  > & {
    sections?: SongSection[];
    note?: {
      level: number;
      remove: number | null;
      insert: { index: number; value: Note } | null;
    };
  };

// Rust validates gestures and determines their final sorted indices. A hold
// and its release are a single row, even when there are cross-lane taps.
export function mergeEdit(current: Snapshot, result: EditResult): Snapshot {
  const { note, charts, grids, ...fields } = result;
  let next = current.charts;
  if (note) {
    const row = next[note.level].slice();
    if (note.remove !== null) row.splice(note.remove, 1);
    if (note.insert) row.splice(note.insert.index, 0, note.insert.value);
    next = { ...next, [note.level]: row };
  } else if (charts) {
    next = { ...next, ...charts };
  }
  return { ...fields, charts: next, grids: grids ?? current.grids };
}
