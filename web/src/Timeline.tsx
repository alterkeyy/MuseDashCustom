import { useAppearance } from "./Appearance";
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

import { toast } from "sonner";
import { createPainter, pad, renderWave, ruler } from "./timelineCanvas";
import { regionBounds } from "./timelineMath";
import { gestureWarning, hitNote, rangeIndices } from "./noteIndex";

type Props = {
  song: Song;
  level: number;
  looping: boolean;
  locked: boolean;
  selectRegion: (a: number, b: number) => void;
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
export function Timeline({
  song,
  level,
  player,
  looping,
  locked,
  selectRegion,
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
  const { scheme } = useAppearance();
  const [rev, paint] = useState(0);
  const [rangeEnd, setRangeEnd] = useState<number | null>(null);
  const [pointer, setDrag] = useState<Drag | null>(null),
    [ghost, setGhost] = useState<Note | null>(null);
  const cfg = song.settings,
    notes = song.charts[level],
    max = song.duration;
  const holds = useMemo(() => rangeIndices(notes), [notes]);
  const drag = pointer?.chart === notes ? pointer : null;
  const tentative = useMemo(
    () =>
      drag?.lane === 0 ? regionBounds(drag.t, rangeEnd ?? drag.t, max) : null,
    [drag, rangeEnd, max],
  );
  const warning =
    ghost && drag ? gestureWarning(notes, holds, drag.index, ghost, max) : "";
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
    layer.current = renderWave(overview.current!, song.wave, scheme);
  }, [rev, song.wave, scheme]);
  function cancelGesture() {
    setGhost(null);
    setDrag(null);
    setRangeEnd(null);
  }
  useLayoutEffect(cancelGesture, [notes, span, locked, brush]);
  useLayoutEffect(() => {
    if (!drag) return;
    const surface = canvas.current;
    function cancelOnEscape(event: KeyboardEvent) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      cancelGesture();
    }
    window.addEventListener("keydown", cancelOnEscape, true);
    window.addEventListener("blur", cancelGesture);
    return () => {
      window.removeEventListener("keydown", cancelOnEscape, true);
      window.removeEventListener("blur", cancelGesture);
      if (surface?.hasPointerCapture(drag.pointerId))
        surface.releasePointerCapture(drag.pointerId);
    };
  }, [drag]);
  useLayoutEffect(() => {
    const render = createPainter(
      overview.current!,
      canvas.current!,
      layer.current,
      {
        song,
        scheme,
        protections: song.protected_ranges?.[level] ?? [],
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
      },
    );
    const redraw = (time: number) => {
      viewport.current = render(time);
    };
    paintRef.current = redraw;
    redraw(player.currentTime);
    return () => {
      paintRef.current = null;
    };
  }, [
    rev,
    scheme,
    player,
    paintRef,
    song,
    level,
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
  ]);
  function position(event: PointerEvent<HTMLCanvasElement>) {
    const rect = event.currentTarget.getBoundingClientRect(),
      x = event.clientX - rect.left,
      y = event.clientY - rect.top;
    const scale = Math.max(1, rect.width - 2 * pad) / span;
    const origin = viewport.current;
    const cursor = origin + (x - pad) / scale;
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
  function markerAt(time: number) {
    return bound(snapTime(time, snap, map), 0, max);
  }
  function begin(e: PointerEvent<HTMLCanvasElement>) {
    if (locked || !e.isPrimary || drag) return;
    const p = position(e);
    if (e.button === 2) {
      if (p.index >= 0) change(p.index, null);
      return;
    }
    if (e.button !== 0) return;
    if (!p.lane && !e.shiftKey) {
      seek(p.t);
      return;
    }
    if (!p.lane) p.t = markerAt(p.t);
    if (!p.lane || brush || p.index !== -1) pause();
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
    if (!drag.lane) {
      const { a, b, valid } = regionBounds(
        drag.t,
        markerAt(position(e).t),
        max,
      );
      cancelGesture();
      if (!valid) {
        toast.warning("请在时间尺上选取至少 0.25 秒，原标记已保留");
        return;
      }
      selectRegion(a, b);
      return;
    }
    const note = preview(e);
    if (note) change(drag.index === -1 ? null : drag.index, note);
    else seek(drag.index === -1 ? drag.t : notes[drag.index][0]);
    cancelGesture();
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
          <span className="range-hint">
            {song.markers.a !== null && song.markers.b !== null
              ? (looping ? "循环 " : "选区 ") +
                clock(song.markers.a / 1000) +
                " – " +
                clock(song.markers.b / 1000)
              : "Shift + 拖动时间尺选择区间"}
          </span>
          <span>{clock(max, false)}</span>
        </div>
        <canvas
          ref={overview}
          aria-label="全曲波形，点击或拖动定位"
          role="slider"
          tabIndex={0}
          aria-valuemin={0}
          aria-valuemax={Math.floor(max * 1000)}
          aria-valuenow={0}
          onKeyDown={(e) => {
            if (locked || e.ctrlKey || e.altKey || e.metaKey) return;
            const pos = player.currentTime;
            const step = e.shiftKey ? 5 : 1;
            const targets: Record<string, number> = {
              ArrowLeft: pos - step,
              ArrowDown: pos - step,
              ArrowRight: pos + step,
              ArrowUp: pos + step,
              PageDown: pos - span,
              PageUp: pos + span,
              Home: 0,
              End: max,
            };
            const target = targets[e.key];
            if (typeof target !== "number") return;
            e.preventDefault();
            seek(bound(target, 0, max));
          }}
          onPointerDown={(e) => {
            if (e.button !== 0 || !e.isPrimary || locked) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            jump(e);
          }}
          onPointerMove={(e) => {
            if (
              e.buttons === 1 &&
              e.currentTarget.hasPointerCapture(e.pointerId)
            )
              jump(e);
          }}
        />
      </div>
      <div
        className="timeline"
        onWheel={(e) => {
          if (locked || drag) return;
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
        {drag && (ghost || tentative) && (
          <output
            className="drag-readout"
            data-invalid={!!warning || (!!tentative && !tentative.valid)}
          >
            {tentative ? (
              <>
                <strong>A/B</strong>
                <span>
                  {clock(tentative.a / 1000)} – {clock(tentative.b / 1000)}
                </span>
                <span>
                  {tentative.valid
                    ? ((tentative.b - tentative.a) / 1000).toFixed(3) + " 秒"
                    : "至少 0.25 秒"}
                </span>
              </>
            ) : (
              ghost && (
                <>
                  <strong>{labels[ghost[2]]}</strong>
                  <span>
                    {clock(ghost[0])}
                    {range(ghost[2]) && " – " + clock(ghost[3])}
                  </span>
                  <span>
                    {warning ||
                      (range(ghost[2])
                        ? Math.round((ghost[3] - ghost[0]) * 1000) + " ms"
                        : ghost[2] === "0E"
                          ? "双轨"
                          : ghost[1] === 11
                            ? "空中"
                            : "地面")}
                  </span>
                </>
              )
            )}
          </output>
        )}
        <canvas
          ref={canvas}
          aria-label="双轨时间轴"
          tabIndex={0}
          style={{ cursor: brush ? "crosshair" : "pointer" }}
          onContextMenu={(e) => e.preventDefault()}
          onPointerDown={begin}
          onPointerMove={(e) => {
            if (!e.isPrimary) return;
            if (drag) {
              if (drag.pointerId !== e.pointerId) return;
              if (!drag.lane) setRangeEnd(markerAt(position(e).t));
              else setGhost(preview(e));
            } else {
              const { index: i, resize, lane } = position(e);
              const tip =
                i >= 0
                  ? labels[notes[i][2]] +
                    " · " +
                    clock(notes[i][0]) +
                    (resize ? " · 拖动尾部调整时长" : "")
                  : !lane
                    ? "点击定位 · Shift + 拖动选择 A/B 区间"
                    : "";
              const cursor = !lane
                ? e.shiftKey
                  ? "crosshair"
                  : "pointer"
                : resize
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
            if (drag?.pointerId === e.pointerId) cancelGesture();
          }}
          onPointerCancel={(e) => {
            if (drag?.pointerId === e.pointerId) cancelGesture();
          }}
        />
      </div>
    </>
  );
}
