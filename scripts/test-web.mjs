import test from "node:test";
import assert from "node:assert/strict";
import { mergeEdit } from "../web/src/edits.ts";

const hold = [0, 11, "0F", 1],
  tap = [0.5, 12, "01", 0.5],
  other = [1.5, 11, "04", 1.5],
  pair = [2, 11, "0E", 2];
const original = {
  history: [false, false],
  offset: 0,
  grids: { 1: { bpm: 120, origin: 0, changes: [] } },
  charts: { 1: [other], 2: [pair], 3: [hold, tap, other] },
};
const edit = { offset: 0, history: [true, false] };

test("move a hold over a cross-lane tap and restore it at the original index", () => {
  const updated = mergeEdit(original, {
    ...edit,
    note: { level: 3, remove: 0, insert: { index: 2, value: pair } },
  });
  assert.deepEqual(updated.charts[3], [tap, other, pair]);
  assert.deepEqual(original.charts[3], [hold, tap, other]);
  assert.equal(original.charts[1], updated.charts[1]);
  assert.equal(original.grids, updated.grids);
  const undo = mergeEdit(updated, {
    ...edit,
    note: { level: 3, remove: 2, insert: { index: 0, value: hold } },
  });
  assert.deepEqual(undo.charts, original.charts);
});
test("deleting or inserting at zero never drops another difficulty", () => {
  const removed = mergeEdit(original, {
    ...edit,
    note: { level: 2, remove: 0, insert: null },
  });
  assert.deepEqual(removed.charts[2], []);
  assert.equal(removed.charts[3], original.charts[3]);
  const restored = mergeEdit(removed, {
    ...edit,
    note: { level: 2, remove: null, insert: { index: 0, value: pair } },
  });
  assert.deepEqual(restored.charts, original.charts);
});
test("manual grid removal and region edits affect different parts of the view", () => {
  const updated = mergeEdit(original, { ...edit, grids: {} });
  assert.deepEqual(updated.grids, {});
  assert.equal(updated.charts, original.charts);
  assert.ok(!Object.hasOwn(updated, "settings"));
  const mirrored = mergeEdit(updated, { ...edit, charts: { 1: [tap] } });
  assert.deepEqual(mirrored.charts[1], [tap]);
  assert.equal(mirrored.charts[2], original.charts[2]);
  const shifted = mergeEdit(mirrored, {
    ...edit,
    offset: 20,
    charts: { 1: [], 2: [other], 3: [hold] },
  });
  assert.deepEqual(shifted.charts, { 1: [], 2: [other], 3: [hold] });
  assert.equal(shifted.offset, 20);
});
