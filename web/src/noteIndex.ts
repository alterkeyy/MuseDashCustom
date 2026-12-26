import type { Note } from "./model";

// Notes are sorted by onset. A double is one logical row; holds and mashes
// cannot overlap one another, but a hold can surround opposite-lane taps.
export function lowerBound(notes: Note[], at: number) {
  let lo = 0,
    hi = notes.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (notes[mid][0] < at) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

export function rangeIndices(notes: Note[]) {
  const indices: number[] = [];
  for (let i = 0; i < notes.length; i++) {
    if (notes[i][3] > notes[i][0]) indices.push(i);
  }
  return indices;
}

// At most one range starting before the search window can reach into it.
export function crossingRange(
  notes: Note[],
  indices: number[],
  first: number,
  at: number,
) {
  let lo = 0,
    hi = indices.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (indices[mid] < first) lo = mid + 1;
    else hi = mid;
  }
  if (!lo) return -1;
  const i = indices[lo - 1];
  return notes[i][3] >= at ? i : -1;
}

export function hitNote(
  notes: Note[],
  indices: number[],
  at: number,
  lane: number,
  radius: number,
) {
  if (lane !== 11 && lane !== 12) return -1;
  const first = lowerBound(notes, at - radius);
  let best = -1;
  let distance = Infinity;
  function consider(i: number) {
    const [start, track, code, end] = notes[i];
    if (track !== lane && code !== "0E") return;
    const d = Math.max(start - at, at - end, 0);
    if (d < distance) {
      best = i;
      distance = d;
    }
  }
  const crossing = crossingRange(notes, indices, first, at - radius);
  if (crossing !== -1) consider(crossing);
  for (let i = first; i < notes.length && notes[i][0] <= at + radius; i++) {
    consider(i);
    if (!distance) break;
  }
  return best;
}

export function neighbor(notes: Note[], at: number, direction: number) {
  // Allow a small seek tolerance so the player cannot stay on the same note
  // because of WebView time precision.
  const index = lowerBound(notes, at + (direction > 0 ? 0.002 : -0.002));
  return direction > 0 ? index : index - 1;
}
