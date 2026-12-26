// Pixel layout and painting only. No timers, subscriptions or document edits.
import {
  bound,
  clock,
  range,
  type Note,
  type Song,
  type tempoMap,
} from "./model";
import { crossingRange, lowerBound } from "./noteIndex";
import type { Scheme } from "./preferences";
import { rulerStep, type regionBounds } from "./timelineMath";

// Resolve once when the view changes. Playback never reads computed styles.
// Keep lane colors in six-digit hex so opacity can be applied to a gesture.
const palettes = {
  dark: {
    air: "#69e6cc",
    ground: "#ff987b",
    lavender: "#c4adff",
    selected: "#fff",
    outline: "#0c1022",
    fill: "#22213c",
    bonus: "#fcd287",
    hole: "#182336",
    symbol: "#1c1934",
    wave: "#747499",
    invalid: "#ff9a80",
    viewport: "#b29be8",
    viewportTint: "#b29af525",
    protected: "#f6c773",
    bookmark: "#ffdc87",
    split: "#ffffff15",
    trim: "#070b1990",
    protectionTint: "#ffc96515",
    tick: "#757695",
    rulerLabel: "#bec4dc",
    beat: "#ffffff0e",
    measure: "#d7ccff29",
    subdivision: "#b9c1df80",
    tempo: "#ffd788",
    marker: "#101426",
    collision: "#ff846f",
    conflict: "#ff9478",
    ghost: "#ebe6ff",
    flag: "#ffe08080",
    playhead: "#faf8ff",
  },
  light: {
    air: "#007363",
    ground: "#b84027",
    lavender: "#6645bf",
    selected: "#2d2448",
    outline: "#ffffff",
    fill: "#ffffff",
    bonus: "#8c5706",
    hole: "#f8f9ff",
    symbol: "#ffffff",
    wave: "#9c9cb2",
    invalid: "#b13120",
    viewport: "#8160d2",
    viewportTint: "#6441b91b",
    protected: "#875401",
    bookmark: "#9c5c0c",
    split: "#16224824",
    trim: "#c0c5d990",
    protectionTint: "#ffb42624",
    tick: "#666882",
    rulerLabel: "#515875",
    beat: "#39447812",
    measure: "#54498038",
    subdivision: "#49567b77",
    tempo: "#9e6010",
    marker: "#ffffff",
    collision: "#c23228",
    conflict: "#ad2c1e",
    ghost: "#6145ac",
    flag: "#8c57068c",
    playhead: "#272343",
  },
};
type Palette = typeof palettes.dark;
export const ruler = 30;
export const pad = 24;
function line(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  color: string,
) {
  ctx.fillStyle = color;
  ctx.fillRect(Math.floor(x), Math.floor(y), w, h);
}
function glyph(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  color: string,
  code: string,
  r: number,
  selected: boolean,
  width: number,
  palette: Palette,
) {
  ctx.save();
  ctx.translate(Math.round(x), Math.round(y));
  const dot = (cx: number, cy: number, radius: number, c: string) => {
    ctx.beginPath();
    ctx.arc(cx, cy, radius, 0, Math.PI * 2);
    ctx.fillStyle = c;
    ctx.fill();
  };
  const pill = (pad: number, height: number, c: string) => {
    ctx.fillStyle = c;
    ctx.beginPath();
    ctx.roundRect(-pad, -height / 2, w + pad * 2, height, height / 2);
    ctx.fill();
  };
  if (selected) pill(r + 5, r * 2 + 10, palette.selected);
  pill(r + 2, r * 2 + 4, palette.outline);
  if (range(code)) {
    pill(r, r * 2, color);
    pill(r - 3, r * 2 - 6, palette.fill);
    pill(r - 3, r * 2 - 6, color + "44");
    const step = code === "0G" ? 6 : 13;
    // Keep the pattern anchored to the head but never loop across off-screen bars.
    const start = r + 5 + Math.max(0, Math.floor((-x - r - 5) / step)) * step;
    for (let p = start; p < Math.min(w - r, width - x + 2); p += step) {
      line(ctx, p, -r * 0.42, code === "0G" ? 2 : 1, r * 0.84, color + "ba");
    }
    dot(w, 0, r - 2, color);
    dot(w, 0, r * 0.4, palette.fill);
  }
  if (code === "0E") {
    ctx.rotate(Math.PI / 4);
    line(ctx, -r * 0.82, -r * 0.82, r * 1.64, r * 1.64, color);
    line(ctx, -r * 0.39, -r * 0.39, r * 0.78, r * 0.78, palette.fill);
  } else {
    const bright = code === "22" || code === "23" ? palette.bonus : color;
    dot(0, 0, r, bright);
    if (code === "01" || code === "04" || code === "0F") {
      dot(0, 0, r * 0.57, palette.hole);
      if (code !== "01") dot(0, 0, r * 0.33, bright);
    } else {
      const chars: Record<string, string> = {
        "02": "↑",
        "03": "↓",
        "0H": "✹",
        "0A": "◆",
        "0G": "≡",
        "21": "◐",
        "22": "♥",
        "23": "♪",
      };
      ctx.font = "bold " + Math.round(r * 1.54) + "px sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = palette.symbol;
      ctx.fillText(chars[code] || "•", 0, 1);
    }
  }
  ctx.restore();
}

function sizeCanvas(canvas: HTMLCanvasElement) {
  const { width, height } = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  if (
    canvas.width !== Math.round(width * dpr) ||
    canvas.height !== Math.round(height * dpr)
  ) {
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
  }
  const ctx = canvas.getContext("2d")!;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  return { ctx, width, height };
}

// One alpha mask per waveform and viewport. Playback only moves the
// selection tint, viewport boundaries and playhead over this surface.
export function renderWave(
  canvas: HTMLCanvasElement,
  wave: number[],
  scheme: Scheme,
) {
  const palette = palettes[scheme];
  const { width, height } = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const layer = document.createElement("canvas");
  layer.width = Math.max(1, Math.round(width * dpr));
  layer.height = Math.max(1, Math.round(height * dpr));
  const ctx = layer.getContext("2d")!;
  ctx.scale(dpr, dpr);
  for (let x = 0; x < width; x += 3) {
    const start = Math.floor((x / width) * wave.length);
    const stop = Math.min(
      wave.length,
      Math.ceil(((x + 3) / width) * wave.length),
    );
    let power = 0;
    for (let i = start; i < stop; i++) power = Math.max(power, wave[i]);
    const h = Math.max(2, Math.min(1, Math.sqrt(power)) * height * 0.84);
    line(ctx, x, (height - h) * 0.5, 2, h, palette.wave);
  }
  return layer;
}

type Scene = {
  scheme: Scheme;
  protections: [number, number][];
  song: Song;
  notes: Note[];
  holds: number[];
  map: ReturnType<typeof tempoMap>;
  span: number;
  selected: number;
  ghost: Note | null;
  drag: { index: number; origin: number } | null;
  warning: string;
  brush: string;
  snap: number;
  tentative: ReturnType<typeof regionBounds> | null;
  looping: boolean;
};

// Build the drawing context once per layout or edit. Subsequent frames only
// supply the audio clock and get back the origin actually shown for hit tests.
export function createPainter(
  slider: HTMLCanvasElement,
  trackCanvas: HTMLCanvasElement,
  layer: HTMLCanvasElement | null,
  scene: Scene,
) {
  const {
    song,
    notes,
    holds,
    map,
    span,
    selected,
    ghost,
    drag,
    warning,
    brush,
    snap,
    tentative,
    looping,
  } = scene;
  const palette = palettes[scene.scheme];
  const { air, ground, lavender } = palette;
  const { duration: max, settings: cfg } = song;
  const scope = sizeCanvas(slider);
  const track = sizeCanvas(trackCanvas);
  // On a long song the overview advances just a few pixels per second.
  // Redraw only when a visible pixel changes. A resize, trim or marker
  // change creates a new renderer, so it always refreshes immediately.
  const region = tentative ?? song.markers;
  const regionColor =
    tentative && !tentative.valid
      ? palette.invalid
      : looping || tentative
        ? air
        : lavender;
  let overviewTime = -1;
  let overviewStart = -1;
  let overviewEnd = -1;
  function drawOverview(time: number, origin: number) {
    const { ctx, width, height } = scope;
    const px = width / max;
    const cursor = Math.floor(time * px);
    if (overviewTime !== cursor || document.activeElement === slider) {
      const safeTime = bound(time, 0, max);
      slider.setAttribute("aria-valuenow", String(Math.floor(safeTime * 1000)));
      slider.setAttribute("aria-valuetext", clock(safeTime));
    }
    const start = Math.floor(origin * px);
    const end = Math.floor((origin + span) * px);
    if (
      cursor === overviewTime &&
      start === overviewStart &&
      end === overviewEnd
    )
      return;
    overviewTime = cursor;
    overviewStart = start;
    overviewEnd = end;
    ctx.clearRect(0, 0, width, height);
    if (layer) ctx.drawImage(layer, 0, 0, width, height);
    ctx.save();
    ctx.globalCompositeOperation = "source-atop";
    line(ctx, origin * px, 0, span * px, height, palette.viewport);
    line(ctx, 0, 0, cursor, height, lavender);
    ctx.globalCompositeOperation = "destination-over";
    line(ctx, origin * px, 0, span * px, height, palette.viewportTint);
    ctx.restore();
    for (const t of [origin, origin + span])
      line(ctx, bound(t * px, 0, width - 1), 0, 1, height, lavender);
    const { a, b } = region;
    const { bookmarks } = song.markers;
    for (const [from, to] of scene.protections) {
      const start = bound((from / 1000) * px, 0, width);
      const stop = bound((to / 1000) * px, 0, width);
      if (stop > start)
        line(
          ctx,
          start,
          height - 4,
          Math.max(2, stop - start),
          4,
          palette.protected,
        );
    }
    if (a !== null && b !== null)
      line(ctx, (a / 1000) * px, 0, ((b - a) / 1000) * px, 3, regionColor);
    for (const [ms] of bookmarks)
      line(ctx, ms * 0.001 * px, 0, 2, height, palette.bookmark);
    for (const t of [cfg.start, cfg.end || max])
      if (t > 0 && t < max) line(ctx, t * px, 0, 2, height, ground);
    line(ctx, bound(cursor, 0, width - 2), 0, 2, height, palette.playhead);
  }
  function drawChart(time: number, origin: number) {
    const { ctx, width, height } = track;
    ctx.clearRect(0, 0, width, height);
    if (height <= ruler || width < 100) return;
    const h = (height - ruler) / 2;
    const scale = (width - pad * 2) / span;
    const x = (t: number) => pad + (t - origin) * scale;
    const y = (lane: number) => ruler + (lane - 10.5) * h;
    const r = bound(Math.min(scale * 0.09, h * 0.132), 5, 13);
    for (const lane of [11, 12]) {
      const c = lane === 11 ? air : ground;
      line(ctx, 0, y(lane) - h / 2, width, h, c + "07");
      line(ctx, 0, y(lane), width, 1, c + "60");
      line(ctx, 0, y(lane) - h / 2, width, 1, palette.split);
    }
    // Draw the output range and A/B selection underneath the notes.
    if (cfg.start > 0)
      line(
        ctx,
        0,
        ruler,
        bound(x(cfg.start), 0, width),
        height - ruler,
        palette.trim,
      );
    if (cfg.end > 0 && cfg.end < max) {
      const right = bound(x(cfg.end), 0, width);
      line(ctx, right, ruler, width - right, height - ruler, palette.trim);
    }
    if (region.a !== null && region.b !== null) {
      const left = bound(x(region.a / 1000), 0, width);
      const right = bound(x(region.b / 1000), 0, width);
      if (right > left) {
        line(
          ctx,
          left,
          ruler,
          right - left,
          height - ruler,
          regionColor + "10",
        );
        line(ctx, left, ruler, right - left, 3, regionColor + "ab");
      }
    }
    for (const [from, to] of scene.protections) {
      const left = bound(x(from / 1000), 0, width);
      const right = bound(x(to / 1000), 0, width);
      if (right <= left) continue;
      line(
        ctx,
        left,
        ruler,
        right - left,
        height - ruler,
        palette.protectionTint,
      );
      line(ctx, left, height - 4, right - left, 4, palette.protected);
      if (right - left > 63 && height > 175) {
        ctx.font = "12px sans-serif";
        ctx.textAlign = "left";
        ctx.fillStyle = palette.protected;
        ctx.fillText("已保护", left + 6, height - 10);
      }
    }
    const tick = rulerStep(scale);
    ctx.font = "11px ui-monospace, monospace";
    ctx.textAlign = "center";
    for (
      let t = Math.floor(origin / tick) * tick;
      t <= origin + span + tick;
      t += tick
    ) {
      const center = x(t);
      if (center < 0 || center > width || t > max) continue;
      line(ctx, center, 23, 1, 6, palette.tick);
      const margin = tick < 1 && t % 1 ? 28 : 18;
      if (center < margin || center > width - margin) continue;
      ctx.fillStyle = palette.rulerLabel;
      ctx.fillText(
        clock(t, false) +
          (tick < 1 && t % 1
            ? (t % 1).toFixed(2).slice(1).replace(/0$/, "")
            : ""),
        center,
        17,
      );
    }
    for (let i = 0; i < map.length; i++) {
      const s = map[i],
        step = 60 / bound(s.bpm, 40, 300);
      const end = Math.min(
        origin + span + pad / scale,
        map[i + 1]?.time ?? max,
      );
      if (s.time > origin + span + pad / scale) break;
      if (end < origin - pad / scale) continue;
      for (
        let beat = Math.max(
          0,
          Math.floor((origin - pad / scale - s.time) / step),
        );
        s.time + beat * step < end;
        beat++
      ) {
        const left = x(s.time + beat * step);
        line(
          ctx,
          left,
          ruler,
          1,
          height - ruler,
          beat % 4 ? palette.beat : palette.measure,
        );
        if (beat % 4 === 0) line(ctx, left, ruler, 1, 6, lavender);
        if ((drag || brush) && snap > 1 && (step * scale) / snap >= 9) {
          for (let slot = 1; slot < snap; slot++) {
            const at = s.time + (beat + slot / snap) * step;
            if (at >= end) break;
            line(ctx, x(at), ruler, 1, 4, palette.subdivision);
          }
        }
      }
      if (i) line(ctx, x(s.time), ruler, 1, height - ruler, palette.tempo);
    }
    ctx.font = "bold 11px ui-monospace, monospace";
    for (const [mark, ms] of [
      ["A", region.a],
      ["B", region.b],
    ] as const) {
      if (ms === null) continue;
      const marker = x(ms / 1000);
      if (marker < 0 || marker > width) continue;
      line(ctx, marker, ruler, 1, height - ruler, regionColor + "9a");
      const tag = bound(marker + (mark === "A" ? -16 : 2), 0, width - 14);
      line(ctx, tag, ruler + 2, 14, 15, regionColor);
      ctx.fillStyle = palette.marker;
      ctx.fillText(mark, tag + 7, ruler + 14);
    }
    const from = origin - (pad + 20) / scale;
    const first = lowerBound(notes, from);
    const draw = ([t, l, code, end]: Note, index: number) => {
      const alpha =
        t < cfg.start || end >= (cfg.end || max)
          ? 0.24
          : end < time - 0.015
            ? 0.57
            : 1;
      const moving = index === -2;
      ctx.globalAlpha = moving
        ? 1
        : ghost && drag?.index === index
          ? 0.3
          : index === selected
            ? 1
            : alpha;
      const outline = moving || (!ghost && selected === index);
      const rad = code === "04" || code === "0A" ? r + 2 : r;
      if (code === "0E") {
        line(ctx, x(t) - 1, y(11), 2, h, lavender + "8f");
        for (const lane of [11, 12])
          glyph(
            ctx,
            x(t),
            y(lane),
            0,
            lavender,
            code,
            r,
            outline,
            width,
            palette,
          );
      } else
        glyph(
          ctx,
          x(t),
          y(l),
          Math.max(0, x(end) - x(t)),
          moving && warning ? palette.collision : l === 11 ? air : ground,
          code,
          rad,
          outline,
          width,
          palette,
        );
      ctx.globalAlpha = 1;
    };
    const crossing = crossingRange(notes, holds, first, from);
    if (crossing >= 0) draw(notes[crossing], crossing);
    for (let i = first; i < notes.length && x(notes[i][0]) <= width + 16; i++)
      draw(notes[i], i);
    if (ghost && drag) {
      const color = warning ? palette.conflict : palette.ghost;
      line(ctx, x(ghost[0]), ruler, 1, height - ruler, color);
      if (ghost[3] !== ghost[0])
        line(ctx, x(ghost[3]), ruler, 1, height - ruler, color);
      draw(ghost, -2);
    }
    for (const [ms] of song.markers.bookmarks)
      line(ctx, x(ms * 0.001), ruler, 1, height - ruler, palette.flag);
    const cursor = x(time);
    line(ctx, cursor, 22, 1.5, height - 22, palette.playhead);
    ctx.beginPath();
    ctx.moveTo(cursor - 5, 22);
    ctx.lineTo(cursor + 5, 22);
    ctx.lineTo(cursor, 30);
    ctx.fillStyle = palette.playhead;
    ctx.fill();
  }
  return function redraw(time: number) {
    const origin = drag?.origin ?? bound(time - span * 0.28, 0, max - span);
    drawOverview(time, origin);
    drawChart(time, origin);
    return origin;
  };
}
