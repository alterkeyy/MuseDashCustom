import { densityColumns } from "../web/src/density.ts";
import {
  crossingRange,
  gestureWarning,
  hitNote,
  lowerBound,
  neighbor,
  rangeIndices,
} from "../web/src/noteIndex.ts";
import test from "node:test";
import assert from "node:assert/strict";
import { mergeEdit } from "../web/src/edits.ts";

import { generation, initialRecipe, pendingRecipe } from "../web/src/recipe.ts";
import { observePlayback } from "../web/src/playback.ts";
import { regionBounds, rulerStep } from "../web/src/timelineMath.ts";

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

test("nearest gesture wins at high density; the ruler is not a third lane", () => {
  const chart = [
    [1, 11, "01", 1],
    [1.1, 11, "04", 1.1],
    [1.2, 11, "0E", 1.2],
  ];
  const index = rangeIndices(chart);
  assert.equal(hitNote(chart, index, 1.096, 11, 0.14), 1);
  assert.equal(hitNote(chart, index, 1.2, 12, 0.14), 2);
  assert.equal(hitNote(chart, index, 1.2, 0, 0.14), -1);
  assert.equal(hitNote(chart, index, 0.7, 11, 0.12), -1);
});
test("long holds remain selectable past opposite-lane hits", () => {
  const chart = [
    [0, 11, "0F", 120],
    ...[1, 5, 60, 90, 110, 115].map((t) => [t, 12, "04", t]),
    [120.12, 11, "01", 120.12],
    [125, 12, "0G", 126],
  ];
  const index = rangeIndices(chart);
  assert.deepEqual(index, [0, 8]);
  assert.equal(crossingRange(chart, index, lowerBound(chart, 110), 110), 0);
  assert.equal(crossingRange(chart, index, lowerBound(chart, 121), 121), -1);
  assert.equal(hitNote(chart, index, 110, 12, 0.1), 5);
  assert.equal(hitNote(chart, index, 110, 11, 0.1), 0);
  assert.equal(hitNote(chart, index, 120.1, 11, 0.2), 7);
  assert.equal(hitNote(chart, index, 125.5, 12, 0.02), 8);
  assert.equal(hitNote(chart, index, 125.5, 11, 0.02), -1);
});
test("navigation handles empty charts, seek tolerance and the final 10k row", () => {
  const chart = Array.from({ length: 10000 }, (_, i) => [
    i / 10,
    11,
    "04",
    i / 10,
  ]);
  assert.equal(hitNote([], [], 5, 12, 0.02), -1);
  assert.equal(neighbor(chart, 0, -1), -1);
  assert.equal(neighbor(chart, 999.8002, 1), 9999);
  assert.equal(neighbor(chart, 999.8999, -1), 9998);
  assert.equal(neighbor(chart, 999.9, 1), 10000);
  assert.equal(lowerBound(chart, 999.9), 9999);
  let reads = 0;
  const proxy = new Proxy(chart, {
    get(t, k, r) {
      if (k !== "length") reads++;
      return Reflect.get(t, k, r);
    },
  });
  assert.equal(hitNote(proxy, [], 999.9, 11, 0.02), 9999);
  assert.ok(reads < 30, "hit test scanned a full long chart");
});

test("indexed picking agrees with full search on mixed hold, double and tap charts", () => {
  const chart = [];
  for (let bar = 0; bar < 32; bar++) {
    const t = bar * 4;
    chart.push(
      [t, 11, "0F", t + 1.2],
      [t + 0.3, 12, "01", t + 0.3],
      [t + 0.6, 12, "04", t + 0.6],
      [t + 1.4, 11, "0E", t + 1.4],
      [t + 2, 12, "0G", t + 3],
      [t + 3.25, 12, "0A", t + 3.25],
    );
  }
  const holds = rangeIndices(chart);
  for (const lane of [11, 12]) {
    for (const radius of [0.028, 0.13, 0.54]) {
      for (let cursor = -0.1; cursor < 128.2; cursor += 0.08713) {
        let best = -1,
          bestDistance = Infinity;
        chart.forEach(([a, l, c, b], index) => {
          if (
            (l !== lane && c !== "0E") ||
            b < cursor - radius ||
            a > cursor + radius
          )
            return;
          const distance = Math.max(a - cursor, cursor - b, 0);
          if (distance < bestDistance) {
            bestDistance = distance;
            best = index;
          }
        });
        assert.equal(hitNote(chart, holds, cursor, lane, radius), best);
      }
    }
  }
});

test("a saved draft cannot silently replace the last applied controls", () => {
  const applied = {
    density: 100,
    features: ["holds", "mash"],
    unapplied: false,
  };
  const draft = { ...applied, density: 45, unapplied: true };
  assert.equal(initialRecipe(applied), applied);
  assert.equal(initialRecipe(draft), null);
  assert.equal(initialRecipe(draft, applied), applied);
  assert.equal(pendingRecipe(applied, null).unapplied, true);
  assert.equal(pendingRecipe(draft, applied).unapplied, true);
});

test("returning to the original recipe preserves draft metadata and feature order", () => {
  const original = {
    density: 80,
    features: ["holds", "mash"],
    offset: 0,
    unapplied: false,
  };
  const edited = {
    ...original,
    features: ["mash", "holds"],
    title: "新曲",
    offset: 20,
    unapplied: true,
  };
  assert.deepEqual(pendingRecipe(edited, original), {
    ...original,
    title: "新曲",
    offset: 20,
  });
  assert.equal(
    pendingRecipe({ ...edited, features: ["gears", "mash"] }, original)
      .unapplied,
    true,
  );
});

function mockTransport(a = null, b = null) {
  const player = Object.assign(new EventTarget(), {
    currentTime: 0,
    paused: true,
    ended: false,
    async play() {
      this.paused = false;
      this.ended = false;
      this.dispatchEvent(new Event("play"));
    },
    pause() {
      this.paused = true;
      this.dispatchEvent(new Event("pause"));
    },
  });
  const frames = new Map(),
    times = [],
    playing = [];
  let id = 0;
  const stop = observePlayback(
    player,
    { a, b },
    (t) => times.push(t),
    (p) => playing.push(p),
    () => assert.fail("play failed"),
    {
      requestAnimationFrame(fn) {
        frames.set(++id, fn);
        return id;
      },
      cancelAnimationFrame(n) {
        frames.delete(n);
      },
    },
  );
  const tick = () => {
    assert.equal(frames.size, 1);
    const [key, fn] = frames.entries().next().value;
    frames.delete(key);
    fn();
  };
  return { player, times, playing, tick, frames, stop };
}
test("audio clock draws once per position and schedules nothing after pause or cleanup", async () => {
  const { player, times, playing, tick, frames, stop } = mockTransport();
  assert.equal(frames.size, 0);
  await player.play();
  player.currentTime = 0.52;
  player.dispatchEvent(new Event("timeupdate"));
  tick();
  player.currentTime = 1.1;
  tick();
  player.pause();
  assert.deepEqual(times, [0, 0.52, 1.1]);
  assert.deepEqual(playing, [false, true, false]);
  assert.equal(frames.size, 0);
  player.currentTime = 5;
  player.dispatchEvent(new Event("seeked"));
  assert.equal(times.at(-1), 5);
  await player.play();
  stop();
  player.dispatchEvent(new Event("timeupdate"));
  assert.equal(frames.size, 0);
});
test("loop boundaries survive a skipped frame and an ended audio event", async () => {
  const { player, tick, frames, stop } = mockTransport(1250, 2250);
  await player.play();
  player.currentTime = 2.36;
  tick();
  assert.equal(player.currentTime, 1.25);
  player.currentTime = 2.36;
  player.ended = true;
  player.paused = true;
  player.dispatchEvent(new Event("ended"));
  assert.equal(player.currentTime, 1.25);
  assert.ok(!player.paused);
  assert.equal(frames.size, 1);
  stop();
});

test("timestamps fit on a 32 second ruler at compact and wide widths", () => {
  for (const width of [340, 419, 650, 910, 1392, 2610]) {
    for (const seconds of [2, 4, 8, 16, 32]) {
      const scale = (width - 48) / seconds;
      const step = rulerStep(scale);
      assert.ok(step * scale >= (step < 1 ? 67 : 48));
      assert.ok(step <= seconds);
    }
  }
  assert.equal(rulerStep(300), 0.25);
  assert.equal(rulerStep(98), 1);
});

test("dragging a selection in either direction honors the 250ms and media boundaries", () => {
  assert.deepEqual(regionBounds(1.75, 2, 8), { a: 1750, b: 2000, valid: true });
  assert.deepEqual(regionBounds(2, 1.75, 8), regionBounds(1.75, 2, 8));
  assert.deepEqual(regionBounds(-1, 1.1, 8), { a: 0, b: 1100, valid: true });
  assert.deepEqual(regionBounds(5, 4.75, 4.99986), {
    a: 4750,
    b: 4999,
    valid: false,
  });
});

test("drag hints check both endpoints without counting the moving note itself", () => {
  const notes = [hold, tap, other, pair];
  const ranges = rangeIndices(notes);
  const hint = (value, index = -1) =>
    gestureWarning(notes, ranges, index, value, 3);
  assert.equal(hint([0, 11, "0F", 0.7], 0), "");
  assert.equal(hint([0.4, 12, "0G", 0.45]), "至少 80 毫秒");
  assert.equal(hint([0.4, 11, "0F", 3]), "超出曲目范围");
  assert.equal(hint([1.04, 12, "01", 1.04]), "间隔不足 60 毫秒");
  assert.equal(hint([1.06, 12, "01", 1.06]), "");
  assert.equal(hint([1.2, 11, "0F", 1.54]), "间隔不足 60 毫秒");
});

test("density view preserves silence, partial end time and a peak in a long track", () => {
  assert.deepEqual(densityColumns([0, 4], 5.4, 2), [
    { from: 0, to: 2, height: 0 },
    { from: 2, to: 4, height: 4 },
    { from: 4, to: 5.4, height: 0 },
  ]);
  const bins = Array(600).fill(2);
  bins[7] = 11;
  bins[599] = 19;
  const compressed = densityColumns(bins, 1200, 2);
  assert.ok(compressed.length <= 80);
  assert.equal(compressed[0].height, 11);
  assert.equal(compressed.at(-1).height, 19);
  assert.equal(compressed.at(-1).to, 1200);
});

test("independent density is restored by value and uniform mode clears the override", () => {
  const original = {
    density: 100,
    features: ["holds"],
    level_density: [60, 100, 140],
  };
  const same = { ...original, level_density: [...original.level_density] };
  assert.ok(!pendingRecipe(same, original).unapplied);
  assert.ok(
    pendingRecipe({ ...same, level_density: [61, 100, 140] }, original)
      .unapplied,
  );
  const uniform = { density: 100, features: ["holds"] };
  assert.ok(pendingRecipe(uniform, original).unapplied);
  assert.ok(pendingRecipe(original, uniform).unapplied);
  assert.equal(
    { ...original, ...generation(uniform) }.level_density,
    undefined,
  );
});

import { importPlan } from "../web/src/importPlan.ts";

test("import ranges stay editable when metadata is absent, rounded or disagrees with the media", () => {
  const mix = {
    start: 15,
    length: 0,
    track: 1,
    manual_bpm: 0,
    stem: "mix",
    device: "auto",
  };
  assert.equal(importPlan(mix, null).clip, null);
  assert.ok(importPlan({ ...mix, manual_bpm: 10 }, null).canListen);
  assert.ok(!importPlan({ ...mix, start: -1 }, null).canListen);
  assert.equal(importPlan(mix, NaN).clip, null);
  assert.deepEqual(importPlan(mix, 1215), {
    begin: 15,
    canListen: true,
    clip: 1200,
    tooLong: false,
    tooShort: false,
    error: "",
  });
  assert.equal(importPlan(mix, 1216).tooLong, true);
  assert.equal(importPlan({ ...mix, length: 30 }, 1216).clip, 30);
  assert.equal(importPlan({ ...mix, length: 30 }, 33.5).clip, 18.5);
  assert.equal(importPlan(mix, 14.5).tooShort, true);
  assert.equal(importPlan(mix, 14.5).error, "");
  for (const patch of [
    { track: 0 },
    { track: 1.5 },
    { start: Infinity },
    { start: -1 },
    { start: NaN },
    { length: 2.999 },
    { length: 1200.1 },
    { length: NaN },
    { manual_bpm: 39.999 },
    { manual_bpm: 301 },
    { manual_bpm: 120, stem: "drums" },
  ]) {
    assert.ok(importPlan({ ...mix, ...patch }, 100).error);
  }
  for (const patch of [
    { track: 2 },
    { start: 0, length: 3 },
    { length: 1200 },
    { manual_bpm: 40 },
    { manual_bpm: 300 },
    { stem: "drums" },
  ]) {
    assert.equal(importPlan({ ...mix, ...patch }, 100).error, "");
  }
});

import { KeyTake, keyLane } from "../web/src/take.ts";

test("armed keys use the media clock, own each press and stop at B", () => {
  const take = new KeyTake({ a: 3000, b: 5500 });
  assert.equal(keyLane("KeyF"), 11);
  assert.equal(keyLane("KeyJ"), 12);
  assert.equal(keyLane("Space"), undefined);
  assert.equal(take.down(11, "KeyF", 2999.5), false);
  assert.ok(take.down(11, "KeyF", 3000.9));
  assert.ok(!take.down(11, "KeyF", 3050));
  assert.ok(!take.down(11, "pointer1", 3055));
  assert.ok(!take.up(11, "pointer1", 3070));
  assert.ok(take.pressed(11));
  assert.ok(take.down(12, "pointer2", 3320));
  assert.ok(take.up(12, "pointer2", 3392.7));
  assert.ok(take.up(11, "KeyF", 3600));
  assert.ok(!take.down(11, "KeyF", 3500));
  assert.ok(take.down(12, "KeyJ", 5200));
  assert.ok(!take.down(11, "KeyF", 5500));
  assert.deepEqual(take.finish(5550), {
    a: 3000,
    b: 5500,
    strokes: [
      [3000, 11, 3600],
      [3320, 12, 3392],
      [5200, 12, 5500],
    ],
  });
  assert.equal(take.pressed(12), false);
});

test("empty and premature recordings do not become destructive replacements", () => {
  const take = new KeyTake({ a: 1200, b: 8200 });
  assert.equal(take.finish(2300), null);
  assert.ok(!take.down(11, "KeyF", NaN));
  assert.ok(take.down(11, "KeyF", 1210));
  assert.equal(take.finish(1420), null);
  assert.ok(!take.up(11, "KeyF", Infinity));
  const partial = take.finish(2876.6);
  assert.deepEqual(partial, { a: 1200, b: 2876, strokes: [[1210, 11, 2876]] });
  assert.ok(take.down(12, "KeyJ", 3000));
  assert.equal(partial.strokes.length, 1);
});

import { changed, saveDelay, trackChanges } from "../web/src/recovery.ts";

test("recovery inactivity follows edits, stays bounded during continuous work and cannot go negative", () => {
  let period = trackChanges(null, 1, 1500);
  assert.equal(saveDelay(period, 1500), 60_000);
  assert.equal(trackChanges(period, 1, 33000), period);
  assert.equal(saveDelay(period, 33000), 28_500);
  for (let t = 50_000; t <= 300_000; t += 50_000)
    period = trackChanges(period, t, t);
  assert.equal(saveDelay(period, 300000), 1500);
  assert.equal(saveDelay(period, 340000), 0);
  const next = trackChanges(null, 200, 380000);
  assert.equal(saveDelay(next, 380000), 60000);
});
test("a main-file rename alone needs no recovery write, a saved edit still does", () => {
  const prev = {
    settings: {},
    charts: {},
    grids: {},
    markers: {},
    cover: "png",
    source: "a.mdc",
  };
  assert.equal(changed(prev, { ...prev, source: "b.mdc" }), false);
  for (const key of [
    "settings",
    "charts",
    "grids",
    "markers",
    "protected_ranges",
    "cover",
  ]) {
    assert.equal(
      changed(prev, { ...prev, [key]: key === "cover" ? "replaced" : {} }),
      true,
      key,
    );
  }
});

import { peakColumns, peakExcerpt } from "../web/src/loudness.ts";
test("loudness review clips use the export origin exactly once", () => {
  const input = { duration: 30, start: 12, peak_at: 13 };
  assert.deepEqual(peakExcerpt(input), { length: 8, offset: 0 });
  assert.deepEqual(peakExcerpt({ ...input, peak_at: 40 }), {
    length: 8,
    offset: 22,
  });
  assert.deepEqual(peakExcerpt({ ...input, peak_at: 22 }), {
    length: 8,
    offset: 6,
  });
  assert.deepEqual(peakExcerpt({ ...input, duration: 3.25 }), {
    length: 3.25,
    offset: 0,
  });
});
test("downsampling a long peak plot preserves its strongest transient", () => {
  const peaks = Array.from({ length: 1199 }, (_, i) =>
    i === 856 ? -1.1 : -14,
  );
  const values = peakColumns(peaks);
  assert.equal(values.length, 144);
  assert.equal(Math.max(...values), -1.1);
  assert.deepEqual(peakColumns([-23, -24, -5]), [-23, -24, -5]);
});

import {
  defaults as defaultsUI,
  restorePreferences,
  keyPair,
  themeName,
} from "../web/src/preferences.ts";
test("invalid stored choices cannot break boot or retain unrelated data", () => {
  for (const val of [
    "",
    null,
    "not json",
    "null",
    "true",
    "[]",
    '{"snap":17,"keys":"Enter","reverse":1,"span":0,"theme":"other","path":"secret"}',
  ]) {
    assert.deepEqual(restorePreferences(val), defaultsUI);
  }
  const prefs = restorePreferences(
    '{"snap":0,"keys":"SL","reverse":true,"theme":"system","span":32,"file":"private.mdc"}',
  );
  assert.equal(prefs.snap, 0);
  assert.equal(prefs.span, 32);
  assert.ok(!("file" in prefs));
  assert.equal(keyPair(prefs), "LS");
  assert.equal(keyLane("KeyL", keyPair(prefs)), 11);
  assert.equal(keyLane("KeyS", keyPair(prefs)), 12);
  assert.equal(keyLane("KeyJ", keyPair(prefs)), undefined);
  assert.equal(themeName(prefs.theme, true), "light");
  assert.equal(themeName(prefs.theme, false), "dark");
  assert.equal(themeName("dark", true), "dark");
});

import { readFileSync as readStyleSheet } from "node:fs";

test("both palettes keep readable text on the surfaces used by the editor", () => {
  const sheet = readStyleSheet(
    new URL("../web/src/palette.css", import.meta.url),
    "utf8",
  );
  const palettes = [
    ...sheet.matchAll(/:root(?:\[data-theme="light"\])?\s*\{([^}]*)\}/g),
  ].map((match) =>
    Object.fromEntries(
      [...match[1].matchAll(/--([\w-]+):\s*#([\da-f]{6});/gi)].map(
        ([, key, hex]) => [key, hex],
      ),
    ),
  );
  assert.equal(palettes.length, 2);
  assert.deepEqual(
    Object.keys(palettes[0]).sort(),
    Object.keys(palettes[1]).sort(),
  );
  const brightness = (hex) => {
    const [r, g, b] = hex.match(/../g).map((pair) => {
      const v = parseInt(pair, 16) / 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  for (const colors of palettes) {
    const verify = (fg, bg) => {
      const [a, b] = [colors[fg], colors[bg]]
        .map(brightness)
        .sort((x, y) => x - y);
      const ratio = (b + 0.05) / (a + 0.05);
      assert.ok(ratio >= 4.5, fg + " on " + bg + " " + ratio);
    };
    for (const fg of [
      "ink",
      "muted",
      "dim",
      "accent",
      "air",
      "ground",
      "lock",
      "warning",
      "difficult",
    ]) {
      for (const bg of [
        "base",
        "rail",
        "panel",
        "track",
        "dialog",
        "field",
        "toolbar",
        "surface",
        "soft",
        "highlight",
      ])
        verify(fg, bg);
    }
    for (const [fg, bg] of [
      ["on-accent", "accent"],
      ["on-accent", "primary-hover"],
      ["air", "aqua-surface"],
      ["ground", "coral-surface"],
      ["warning", "warning-bg"],
      ["error-ink", "error-bg"],
      ["warning", "error-bg"],
      ["air", "aqua-hover"],
      ["highlight-ink", "highlight"],
    ])
      verify(fg, bg);
  }
});

import { practiceIssue } from "../web/src/practice.ts";
test("practice controls reject fractional repeats and out-of-range timing before preview", () => {
  const spec = { speed: 100, repeats: 4, gapMs: 1000 };
  for (const patch of [
    {},
    { speed: 50, repeats: 1, gapMs: 250 },
    { speed: 125, repeats: 12, gapMs: 5000 },
  ])
    assert.equal(practiceIssue({ ...spec, ...patch }), "");
  for (const patch of [
    { speed: 49 },
    { speed: 126 },
    { speed: NaN },
    { repeats: 1.5 },
    { repeats: 13 },
    { gapMs: 0 },
    { gapMs: Infinity },
  ]) {
    assert.ok(practiceIssue({ ...spec, ...patch }));
  }
});

test("delayed and partial soundtracks use file time for start and samples for length", () => {
  const clip = {
    start: 0,
    length: 3,
    track: 2,
    manual_bpm: 0,
    stem: "mix",
    device: "auto",
  };
  const info = { start: 2.5, duration: 5, title: "short", artist: "" };
  assert.deepEqual(importPlan(clip, 12, info), {
    begin: 2.5,
    canListen: true,
    clip: 3,
    error: "",
    tooLong: false,
    tooShort: false,
  });
  assert.equal(
    importPlan({ ...clip, start: 4, length: 0 }, 12, info).clip,
    3.5,
  );
  assert.equal(importPlan({ ...clip, start: 6 }, 12, info).tooShort, true);
  assert.equal(importPlan({ ...clip, start: 8 }, 12, info).clip, 0);
  assert.equal(
    importPlan({ ...clip, length: 0 }, 12, { ...info, duration: null }).clip,
    9.5,
  );
});

import { summarize, remember } from "../web/src/archiveReport.ts";

test("only current archive checks display verified state and retain compact per-song totals", () => {
  const chart = {
    objects: 31,
    types: { "0F": 3, "0E": 2 },
    peak_groups: 7,
    buckets: [0, 2, 10],
  };
  const song = {
    title: "Orbit",
    bpm: 120,
    scene: "scene_01",
    charts: { 3: chart },
  };
  const path = "songs/Orbit.mdm";
  const one = summarize(path, song, 1);
  assert.equal(one.state, "saved");
  assert.deepEqual(one.tracks[0].levels, [
    { level: 3, groups: 31, holds: 3, doubles: 2, mash: 0, peak: 7 },
  ]);
  assert.ok(!JSON.stringify(one).includes("buckets"));
  const pass = summarize(
    path,
    {
      ...song,
      sha256: "a".repeat(64),
      file_bytes: 1024,
      preview_seconds: 4,
      demo_sha256: "demo",
    },
    2,
  );
  const entries = remember([one], pass);
  assert.equal(entries.length, 1);
  assert.equal(entries[0].state, "verified");
  assert.equal(entries[0].tracks[0].demo, "demo");
  assert.ok(
    remember(entries, { ...pass, checksum: "b".repeat(64) })[0].changed,
  );
  assert.ok(!remember(entries, pass)[0].changed);
  assert.equal(remember(entries, one)[0].checksum, undefined);
  const pack = summarize(
    "set.mdp",
    { title: "Set", albums: [song, song], members: ["A.mdm", "B.mdm"] },
    3,
  );
  assert.deepEqual(
    pack.tracks.map((row) => row.member),
    ["A.mdm", "B.mdm"],
  );
  const practice = summarize(
    "pass.mdm",
    {
      per_repeat: 10,
      groups: 30,
      level: 2,
      bpm: 90,
      title: "Trial",
      duration_seconds: 21,
    },
    4,
  );
  assert.deepEqual(practice.tracks[0].levels, [{ level: 2, groups: 30 }]);
  let recent = [];
  for (let i = 0; i < 12; i++)
    recent = remember(recent, { ...one, path: i + "/Orbit.mdm" });
  assert.equal(recent.length, 8);
  assert.equal(recent[0].path, "11/Orbit.mdm");
  assert.equal(recent[7].path, "4/Orbit.mdm");
  const failed = remember(recent, {
    path: recent[0].path,
    at: 5,
    state: "error",
    title: "bad",
    tracks: [],
    error: "gone",
  });
  assert.equal(failed[0].checksum, undefined);
  assert.equal(failed[0].tracks.length, 0);
});

import { compareChecksum } from "../web/src/archiveReport.ts";

test("a checksum comparison needs one complete hexadecimal digest", () => {
  const digest = "a1".repeat(32);
  assert.equal(compareChecksum(digest, ""), "empty");
  assert.equal(
    compareChecksum(digest, " " + digest.toUpperCase() + "\n"),
    "match",
  );
  assert.equal(compareChecksum(digest, "f".repeat(64)), "different");
  for (const invalid of [
    digest.slice(1),
    digest + "!",
    digest + "\n" + digest,
    "G".repeat(64),
  ])
    assert.equal(compareChecksum(digest, invalid), "invalid");
  const prior = { path: "album", state: "verified", checksum: digest };
  const unavailable = remember([prior], { path: "album", state: "error" });
  assert.equal(unavailable[0].checksum, undefined);
  assert.ok(
    remember(unavailable, { ...prior, checksum: "e".repeat(64) })[0].changed,
  );
});

test("edits are protected unless the user explicitly opts out", () => {
  assert.equal(restorePreferences(null).protectEdits, true);
  assert.equal(restorePreferences('{"theme":"light"}').protectEdits, true);
  assert.equal(
    restorePreferences('{"protectEdits":false}').protectEdits,
    false,
  );
});
