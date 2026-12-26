import {
  useLayoutEffect,
  useRef,
  useState,
  useMemo,
  type PointerEvent,
  type RefObject,
} from "react";
import {
  bound,
  clock,
  labels,
  range,
  snapTime,
  tempoMap,
  currentGrid,
  type Note,
  type Song,
} from "./model";

import { crossingRange, hitNote, lowerBound, rangeIndices } from "./noteIndex";

type Props = {
  song: Song;
  level: number;
  looping: boolean;
  player: HTMLAudioElement;
  draw: RefObject<((time: number) => void) | null>;
  zoom: number;
  selected: number;
  brush: string;
  snap: number;
  seek: (time: number) => void;
  select: (index: number) => void;
  change: (index: number | null, note: Note | null) => void;
  onZoom: (inward: boolean) => void;
  pause: () => void;
};
type Drag = {
  x: number;
  t: number;
  lane: number;
  index: number;
  origin: number;
  resize: boolean;
  pointerId: number;
  chart: Note[];
};
const air = "#69e6cc",
  ground = "#ff987b",
  lavender = "#c4adff";
const ruler = 30;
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
  if (selected) pill(r + 5, r * 2 + 10, "#fff");
  pill(r + 2, r * 2 + 4, "#0c1022");
  if (range(code)) {
    pill(r, r * 2, color);
    pill(r - 3, r * 2 - 6, "#22213c");
    pill(r - 3, r * 2 - 6, color + "44");
    const step = code === "0G" ? 6 : 13;
    // Keep the pattern anchored to the head but never loop across off-screen bars.
    const start = r + 5 + Math.max(0, Math.floor((-x - r - 5) / step)) * step;
    for (let p = start; p < Math.min(w - r, width - x + 2); p += step) {
      line(ctx, p, -r * 0.42, code === "0G" ? 2 : 1, r * 0.84, color + "ba");
    }
    dot(w, 0, r - 2, color);
    dot(w, 0, r * 0.4, "#22213c");
  }
  if (code === "0E") {
    ctx.rotate(Math.PI / 4);
    line(ctx, -r * 0.82, -r * 0.82, r * 1.64, r * 1.64, color);
    line(ctx, -r * 0.39, -r * 0.39, r * 0.78, r * 0.78, "#22213c");
  } else {
    const bright = code === "22" || code === "23" ? "#fcd287" : color;
    dot(0, 0, r, bright);
    if (code === "01" || code === "04" || code === "0F") {
      dot(0, 0, r * 0.57, "#182336");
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
      ctx.fillStyle = "#1c1934";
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
function renderWave(canvas: HTMLCanvasElement, wave: number[]) {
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
    line(ctx, x, (height - h) * 0.5, 2, h, "#747499");
  }
  return layer;
}

export function Timeline({
  song,
  level,
  player,
  looping,
  draw: paintRef,
  zoom,
  selected,
  brush,
  snap,
  seek,
  select,
  change,
  onZoom,
  pause,
}: Props) {
  const overview = useRef<HTMLCanvasElement>(null),
    canvas = useRef<HTMLCanvasElement>(null);
  const layer = useRef<HTMLCanvasElement | null>(null);
  const [rev, paint] = useState(0);
  const [pointer, setDrag] = useState<Drag | null>(null),
    [ghost, setGhost] = useState<Note | null>(null);
  const cfg = song.settings,
    notes = song.charts[level],
    max = song.duration;
  const holds = useMemo(() => rangeIndices(notes), [notes]);
  const drag = pointer?.chart === notes ? pointer : null;
  const map = useMemo(
    () => tempoMap(cfg, currentGrid(song, level)),
    [cfg, song.grids, song.estimated, level],
  );
  const span = Math.min(max, zoom);
  const viewport = useRef(0);
  useLayoutEffect(() => {
    const resize = new ResizeObserver(() => paint((v) => v + 1));
    resize.observe(canvas.current!);
    resize.observe(overview.current!);
    const invalidate = () => paint((v) => v + 1);
    window.addEventListener("resize", invalidate);
    return () => {
      resize.disconnect();
      window.removeEventListener("resize", invalidate);
    };
  }, []);
  useLayoutEffect(() => {
    layer.current = renderWave(overview.current!, song.wave);
  }, [rev, song.wave]);
  useLayoutEffect(() => {
    setGhost(null);
    setDrag(null);
  }, [notes, span]);
  useLayoutEffect(() => {
    const scope = sizeCanvas(overview.current!);
    const track = sizeCanvas(canvas.current!);
    // On a long song the overview advances just a few pixels per second.
    // Redraw only when a visible pixel changes. A resize, trim or marker
    // change creates a new renderer, so it always refreshes immediately.
    let overviewTime = -1;
    let overviewStart = -1;
    let overviewEnd = -1;
    function drawOverview(time: number, origin: number) {
      const { ctx, width, height } = scope;
      const px = width / max;
      const cursor = Math.floor(time * px);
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
      if (layer.current) ctx.drawImage(layer.current, 0, 0, width, height);
      ctx.save();
      ctx.globalCompositeOperation = "source-atop";
      line(ctx, origin * px, 0, span * px, height, "#b29be8");
      line(ctx, 0, 0, cursor, height, lavender);
      ctx.globalCompositeOperation = "destination-over";
      line(ctx, origin * px, 0, span * px, height, "#b29af525");
      ctx.restore();
      for (const t of [origin, origin + span])
        line(ctx, bound(t * px, 0, width - 1), 0, 1, height, lavender);
      const { a, b, bookmarks } = song.markers;
      if (a !== null && b !== null)
        line(
          ctx,
          (a / 1000) * px,
          0,
          ((b - a) / 1000) * px,
          3,
          looping ? air : lavender,
        );
      for (const [ms] of bookmarks)
        line(ctx, ms * 0.001 * px, 0, 2, height, "#ffdc87");
      for (const t of [cfg.start, cfg.end || max])
        if (t > 0 && t < max) line(ctx, t * px, 0, 2, height, ground);
      line(ctx, bound(cursor, 0, width - 2), 0, 2, height, "white");
    }
    function drawChart(time: number, origin: number) {
      const { ctx, width, height } = track;
      ctx.clearRect(0, 0, width, height);
      if (height <= ruler || width < 100) return;
      const h = (height - ruler) / 2;
      const pad = 24,
        scale = (width - pad * 2) / span;
      const x = (t: number) => pad + (t - origin) * scale;
      const y = (lane: number) => ruler + (lane - 10.5) * h;
      const r = bound(Math.min(scale * 0.09, h * 0.132), 5, 13);
      for (const lane of [11, 12]) {
        const c = lane === 11 ? air : ground;
        line(ctx, 0, y(lane) - h / 2, width, h, c + "07");
        line(ctx, 0, y(lane), width, 1, c + "60");
        line(ctx, 0, y(lane) - h / 2, width, 1, "#ffffff15");
      }
      const tick = scale < 46 ? 2 : scale > 185 ? 0.5 : 1;
      ctx.font = "11px ui-monospace, monospace";
      ctx.textAlign = "center";
      for (
        let t = Math.floor(origin / tick) * tick;
        t <= origin + span + tick;
        t += tick
      ) {
        ctx.fillStyle = "#adafc9";
        ctx.fillText(
          clock(t, false) + (tick < 1 && t % 1 ? ".5" : ""),
          x(t),
          17,
        );
        line(ctx, x(t), 23, 1, 6, "#757695");
      }
      for (let i = 0; i < map.length; i++) {
        const s = map[i],
          step = 60 / bound(s.bpm, 40, 300);
        const end = Math.min(
          origin + span + pad / scale,
          map[i + 1]?.time ?? max,
        );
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
            beat % 4 ? "#ffffff0e" : "#d7ccff29",
          );
          if (beat % 4 === 0) line(ctx, left, ruler, 1, 6, lavender);
        }
        if (i) line(ctx, x(s.time), ruler, 1, height - ruler, "#ffd788");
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
        ctx.globalAlpha = alpha;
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
              selected === index,
              width,
            );
        } else
          glyph(
            ctx,
            x(t),
            y(l),
            Math.max(0, x(end) - x(t)),
            l === 11 ? air : ground,
            code,
            rad,
            selected === index,
            width,
          );
        ctx.globalAlpha = 1;
      };
      const crossing = crossingRange(notes, holds, first, from);
      if (crossing >= 0) draw(notes[crossing], crossing);
      for (let i = first; i < notes.length && x(notes[i][0]) <= width + 16; i++)
        draw(notes[i], i);
      if (ghost && drag) draw(ghost, -2);
      for (const [ms] of song.markers.bookmarks)
        line(ctx, x(ms * 0.001), ruler, 1, height - ruler, "#ffe08080");
      const cursor = x(time);
      line(ctx, cursor, 22, 1.5, height - 22, "#faf8ff");
      ctx.beginPath();
      ctx.moveTo(cursor - 5, 22);
      ctx.lineTo(cursor + 5, 22);
      ctx.lineTo(cursor, 30);
      ctx.fillStyle = "#faf8ff";
      ctx.fill();
    }
    function redraw(time: number) {
      const origin = drag?.origin ?? bound(time - span * 0.28, 0, max - span);
      viewport.current = origin;
      drawOverview(time, origin);
      drawChart(time, origin);
    }
    paintRef.current = redraw;
    redraw(player.currentTime);
    return () => {
      paintRef.current = null;
    };
  }, [
    rev,
    player,
    paintRef,
    looping,
    song.wave,
    span,
    notes,
    holds,
    cfg,
    ghost,
    drag,
    selected,
    map,
    song.markers,
    max,
  ]);
  function position(event: PointerEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect(),
      x = event.clientX - rect.left,
      y = event.clientY - rect.top;
    const scale = Math.max(1, rect.width - 48) / span;
    const origin = viewport.current;
    const cursor = origin + (x - 24) / scale;
    const t = bound(cursor, 0, max);
    const lane =
      y < ruler || y > rect.height
        ? 0
        : y < (rect.height + ruler) / 2
          ? 11
          : 12;
    const index = hitNote(notes, holds, cursor, lane, 12 / scale);
    return {
      t,
      x,
      lane,
      index,
      origin,
      chart: notes,
      pointerId: event.pointerId,
      resize:
        index !== -1 &&
        range(notes[index][2]) &&
        Math.abs(cursor - notes[index][3]) * scale < 11 &&
        Math.abs(cursor - notes[index][3]) < Math.abs(cursor - notes[index][0]),
    };
  }
  function begin(e: PointerEvent<HTMLCanvasElement>) {
    if (!e.isPrimary || drag) return;
    const p = position(e);
    if (e.button === 2) {
      if (p.index >= 0) change(p.index, null);
      return;
    }
    if (e.button !== 0) return;
    if (!p.lane) {
      seek(p.t);
      return;
    }
    if (brush || p.index !== -1) pause();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag(p);
    select(p.index);
  }
  function preview(e: PointerEvent<HTMLCanvasElement>): Note | null {
    if (!drag || drag.pointerId !== e.pointerId) return null;
    const p = position(e),
      snapTo = (v: number) => bound(snapTime(v, snap, map), 0, max - 0.001);
    if (drag.index !== -1) {
      if (Math.abs(p.x - drag.x) < 3 && p.lane === drag.lane) return null;
      const [a, l, c, b] = notes[drag.index];
      if (drag.resize) return [a, l, c, snapTo(p.t)];
      const t = snapTo(a + p.t - drag.t);
      return [t, p.lane || l, c, t + (b - a)];
    }
    if (!brush) return null;
    const t = snapTo(drag.t);
    if (!range(brush)) return [t, drag.lane, brush, t];
    const end =
      Math.abs(p.x - drag.x) > 3
        ? snapTo(p.t)
        : t + 60 / bound(cfg.bpm, 40, 300);
    return [Math.min(t, end), drag.lane, brush, Math.max(t, end)];
  }
  function finish(e: PointerEvent<HTMLCanvasElement>) {
    if (!drag || drag.pointerId !== e.pointerId || e.button !== 0) return;
    const note = preview(e);
    if (note) change(drag.index === -1 ? null : drag.index, note);
    else seek(drag.index === -1 ? drag.t : notes[drag.index][0]);
    setDrag(null);
    setGhost(null);
  }
  function jump(e: PointerEvent<HTMLCanvasElement>) {
    const r = e.currentTarget.getBoundingClientRect();
    seek(bound((e.clientX - r.left) / r.width, 0, 1) * max);
  }
  return (
    <>
      <div className="scope">
        <div className="scope-head">
          <span>全曲波形</span>
          <span>{clock(max, false)}</span>
        </div>
        <canvas
          ref={overview}
          aria-label="全曲波形，点击或拖动定位"
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            jump(e);
          }}
          onPointerMove={(e) => {
            if (e.buttons === 1) jump(e);
          }}
        />
      </div>
      <div
        className="timeline"
        onWheel={(e) => {
          if (e.ctrlKey || e.metaKey) onZoom(e.deltaY < 0);
          else
            seek(
              player.currentTime +
                Math.sign(e.deltaY || e.deltaX) * span * 0.075,
            );
        }}
      >
        <div className="lanes">
          <div>
            空中<span>11</span>
          </div>
          <div>
            地面<span>12</span>
          </div>
        </div>
        <canvas
          ref={canvas}
          aria-label="双轨时间轴"
          tabIndex={0}
          style={{ cursor: brush ? "crosshair" : "pointer" }}
          onContextMenu={(e) => e.preventDefault()}
          onPointerDown={begin}
          onPointerMove={(e) => {
            if (!e.isPrimary) return;
            if (drag) setGhost(preview(e));
            else {
              const { index: i, resize } = position(e);
              const tip =
                i >= 0
                  ? labels[notes[i][2]] +
                    " · " +
                    clock(notes[i][0]) +
                    (resize ? " · 拖动尾部调整时长" : "")
                  : "";
              const cursor = resize
                ? "ew-resize"
                : i >= 0
                  ? "grab"
                  : brush
                    ? "crosshair"
                    : "pointer";
              if (e.currentTarget.title !== tip) e.currentTarget.title = tip;
              if (e.currentTarget.style.cursor !== cursor)
                e.currentTarget.style.cursor = cursor;
            }
          }}
          onPointerUp={finish}
          onLostPointerCapture={(e) => {
            if (e.isPrimary) {
              setDrag(null);
              setGhost(null);
            }
          }}
          onPointerCancel={(e) => {
            if (e.isPrimary) {
              setDrag(null);
              setGhost(null);
            }
          }}
        />
      </div>
    </>
  );
}
