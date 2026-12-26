import { useAppearance } from "./Appearance";
import { subdivisions, snapLabel } from "./preferences";
import { useEffect, useLayoutEffect, useState, useRef } from "react";
import {
  ArrowDownUp,
  ChevronsLeft,
  ChevronsRight,
  MousePointer2,
  Pause,
  Pencil,
  Play,
  Redo2,
  SkipBack,
  SkipForward,
  Trash2,
  Undo2,
  Volume2,
  VolumeX,
  FolderOpen,
  ZoomIn,
  ZoomOut,
  TriangleAlert,
} from "lucide-react";
import { toast } from "sonner";
import { type Capacity, overflowed } from "./useTiming";
import { lowerBound, neighbor } from "./noteIndex";
import { observePlayback } from "./playback";
import { HintButton } from "./HintButton";
import { Timeline } from "./Timeline";
import { bound, clock, labels, levels, type Song, type Note } from "./model";

type Props = {
  song: Song;
  player: HTMLAudioElement;
  level: number;
  setLevel: (n: number) => void;
  edit: (data: object) => Promise<boolean>;
  cover: () => void;
  openMedia: () => void;
  looping: boolean;
  toggleLoop: () => void;
  selectRegion: (a: number, b: number) => void;
  locked: boolean;
  capacity?: Capacity;
  limits: () => void;
};
export function Workspace({
  song,
  player,
  level,
  setLevel,
  edit,
  cover,
  openMedia,
  looping,
  toggleLoop,
  selectRegion,
  locked,
  capacity,
  limits,
}: Props) {
  const [playing, setPlaying] = useState(false);
  const display = useRef<HTMLTimeElement>(null);
  const draw = useRef<((time: number) => void) | null>(null);
  const [rate, setRate] = useState(player.defaultPlaybackRate),
    [volume, setVolume] = useState(player.volume);
  const [selected, select] = useState(-1),
    [brush, setBrush] = useState(""),
    [last, setLast] = useState("01");
  const { preferences } = useAppearance();
  const [snap, setSnap] = useState<number>(preferences.snap),
    [zoom, setZoom] = useState<number>(preferences.span);
  useEffect(() => setSnap(preferences.snap), [preferences.snap]);
  useEffect(() => setZoom(preferences.span), [preferences.span]);
  const filled = (difficulty: number) =>
    song.album_levels && !song.album_levels.includes(difficulty);
  const cfg = song.settings,
    chart = song.charts[level],
    picked = chart[selected];
  const { a, b } = looping ? song.markers : { a: null, b: null };
  const loopReady = song.markers.a !== null && song.markers.b !== null;
  const previousVolume = useRef(player.volume || 1);
  function adjustVolume(value: number) {
    if (value > 0) previousVolume.current = value;
    player.volume = value;
    setVolume(value);
  }
  function mute() {
    adjustVolume(player.volume ? 0 : previousVolume.current);
  }
  function renderPosition(time: number) {
    draw.current?.(time);
    if (display.current) display.current.textContent = clock(time);
  }
  useEffect(
    () =>
      observePlayback(player, { a, b }, renderPosition, setPlaying, () =>
        toast.error("无法开始区间循环"),
      ),
    [player, a, b, song.duration],
  );
  const selectedAfterEdit = useRef<number | null>(null);
  useLayoutEffect(() => {
    const next = selectedAfterEdit.current;
    const index = next === null ? -1 : lowerBound(chart, next - 1e-7);
    select(
      next !== null && chart[index] && Math.abs(chart[index][0] - next) < 1e-7
        ? index
        : -1,
    );
    selectedAfterEdit.current = null;
  }, [level, chart]);
  const seek = (t: number) => {
    player.currentTime = bound(t, 0, song.duration);
    renderPosition(player.currentTime);
  };
  const play = () => {
    if (!player.paused) {
      player.pause();
      return;
    }

    if (player.ended || player.currentTime >= song.duration - 0.001) seek(0);
    if (
      a !== null &&
      b !== null &&
      (player.currentTime * 1000 < a || player.currentTime * 1000 >= b)
    )
      seek(a / 1000);
    player
      .play()
      .catch(() =>
        toast.error("无法播放 Ogg，请检查系统音频设备和 Vorbis 解码器"),
      );
  };
  const change = (index: number | null, value: Note | null) => {
    player.pause();
    selectedAfterEdit.current = value?.[0] ?? null;
    edit({ op: "note", level, index, value }).then((ok) => {
      if (!ok) selectedAfterEdit.current = null;
    });
  };
  const history = (op: string) => {
    player.pause();
    edit({ op });
  };
  const nudge = (delta: number) => {
    if (picked) {
      const [s, l, c, e] = picked;
      change(selected, [s + delta, l, c, e + delta]);
    }
  };
  const resize = (more: boolean) =>
    setZoom((z) => bound(z * (more ? 0.5 : 2), 2, 32));
  function next(direction: number) {
    const i = neighbor(chart, player.currentTime, direction);
    if (chart[i]) {
      select(i);
      seek(chart[i][0]);
    }
  }
  useLayoutEffect(() => {
    function key(e: KeyboardEvent) {
      if (
        locked ||
        e.defaultPrevented ||
        e.isComposing ||
        e.altKey ||
        (e.target instanceof HTMLElement && e.target.isContentEditable) ||
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLSelectElement ||
        e.target instanceof HTMLTextAreaElement
      )
        return;
      const mod = e.ctrlKey || e.metaKey;
      if (mod && !["KeyZ", "KeyY"].includes(e.code)) return;
      if (
        e.target instanceof Element &&
        e.target.closest('[role="tablist"]') &&
        ["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)
      )
        return;
      if (
        e.code === "Space" &&
        e.target instanceof Element &&
        e.target.closest("button,summary")
      )
        return;
      if (e.repeat && ["Space", "KeyL", "KeyM", "Delete"].includes(e.code)) {
        e.preventDefault();
        return;
      }
      if (e.code === "KeyM") mute();
      else if (e.code === "KeyL" && loopReady) toggleLoop();
      else if (e.code === "Space") play();
      else if (mod && e.code === "KeyZ") history(e.shiftKey ? "redo" : "undo");
      else if (mod && e.code === "KeyY") history("redo");
      else if (e.key === "Delete" && picked) change(selected, null);
      else if (e.key === "Escape") {
        setBrush("");
        select(-1);
      } else if (["ArrowLeft", "ArrowRight"].includes(e.key)) {
        const dir = e.key === "ArrowLeft" ? -1 : 1;
        if (e.shiftKey && picked) nudge(dir * 0.01);
        else next(dir);
      } else if (e.key === "Home") seek(0);
      else if (e.key === "-" || e.key === "=") resize(e.key === "=");
      else return;
      e.preventDefault();
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [locked, song, selected, level, looping]);
  return (
    <main className="workspace">
      <div className="transport">
        <button className="sleeve" title="更换曲绘" onClick={cover}>
          <img src={song.cover} alt="歌曲封面" />
        </button>
        <div className="identity">
          <div className="eyebrow" data-supplement={!!filled(level)}>
            {filled(level)
              ? "自动补编"
              : song.album_levels
                ? "原包已有"
                : song.source
                  ? "当前曲目"
                  : "内置示例"}
            <span>·</span>
            {cfg.bpm} BPM
          </div>
          <h1 title={cfg.title}>{cfg.title || "未命名歌曲"}</h1>
          {!song.source && cfg.author === "MuseDashCustom" ? (
            <button
              className="text source-link"
              onClick={openMedia}
              aria-label="打开本地歌曲"
            >
              <FolderOpen />
              <span>拖入歌曲或打开文件</span>
            </button>
          ) : (
            <div className="artist" title={cfg.author}>
              {cfg.author || "未知艺术家"}
            </div>
          )}
        </div>
        <div className="player">
          <div className="group">
            <HintButton
              shortcut="Home"
              aria-keyshortcuts="Home"
              className="icon"
              aria-label="回到开头"
              onClick={() => seek(0)}
            >
              <SkipBack fill="currentColor" />
            </HintButton>
            <HintButton
              shortcut="空格"
              aria-keyshortcuts="Space"
              className="play"
              aria-label={playing ? "暂停" : "播放"}
              onClick={play}
            >
              {playing ? (
                <Pause fill="currentColor" />
              ) : (
                <Play fill="currentColor" />
              )}
            </HintButton>
            <HintButton
              shortcut="→"
              aria-keyshortcuts="ArrowRight"
              className="icon"
              aria-label="下一个音符"
              onClick={() => next(1)}
            >
              <SkipForward fill="currentColor" />
            </HintButton>
          </div>
          <div className="clock">
            <time ref={display} /> <span>/ {clock(song.duration, false)}</span>
          </div>
        </div>
        <div className="sound">
          <select
            aria-label="播放速度"
            value={rate}
            onChange={(e) => {
              setRate(+e.target.value);
              player.defaultPlaybackRate = player.playbackRate =
                +e.target.value;
            }}
          >
            {[0.5, 0.75, 0.9, 1, 1.25, 1.5].map((n) => (
              <option key={n} value={n}>
                {n.toFixed(2)} ×
              </option>
            ))}
          </select>
          <div className="group">
            <HintButton
              className="icon mute"
              aria-label={volume ? "静音" : "取消静音"}
              aria-pressed={volume === 0}
              aria-keyshortcuts="M"
              shortcut="M"
              onClick={mute}
            >
              {volume ? <Volume2 /> : <VolumeX />}
            </HintButton>
            <input
              type="range"
              min={0}
              max={1}
              step={0.01}
              value={volume}
              aria-label="音量"
              onChange={(e) => adjustVolume(+e.target.value)}
            />
          </div>
        </div>
      </div>
      <div className="editor">
        <div className="editor-head">
          <div className="seg" aria-label="编辑难度">
            {levels.map((name, i) => (
              <button
                key={name}
                data-supplement={!!filled(i + 1)}
                title={
                  filled(i + 1)
                    ? name + "档由工作室在打开时自动补编"
                    : undefined
                }
                aria-label={
                  filled(i + 1)
                    ? name + " " + cfg.stars[i] + " 星，原谱未收录，自动补编"
                    : undefined
                }
                aria-pressed={level === i + 1}
                onClick={() => setLevel(i + 1)}
              >
                {name}
                <span>{cfg.stars[i]}</span>
              </button>
            ))}
          </div>
          <span className="count">{chart.length} 组音符</span>
          {capacity &&
            (overflowed(capacity) ? (
              <button
                className="capacity-alert"
                aria-label="检查越界音符"
                onClick={limits}
              >
                <TriangleAlert />
                超出 {capacity.max_bars} 小节
              </button>
            ) : capacity.levels[level]?.last_bar != null ? (
              <span
                className="bar-count"
                title="所选导出区间内最后一个音符的小节"
              >
                {capacity.levels[level].last_bar} / {capacity.max_bars} 小节
              </span>
            ) : null)}
          <div className="group zoom">
            <HintButton
              shortcut="−"
              aria-keyshortcuts="-"
              className="icon"
              aria-label="缩小"
              disabled={zoom >= 32}
              onClick={() => resize(false)}
            >
              <ZoomOut />
            </HintButton>
            <span>{zoom} 秒</span>
            <HintButton
              shortcut="="
              aria-keyshortcuts="="
              className="icon"
              disabled={zoom <= 2}
              aria-label="放大"
              onClick={() => resize(true)}
            >
              <ZoomIn />
            </HintButton>
          </div>
        </div>
        <Timeline
          {...{
            song,
            draw,
            player,
            looping,
            locked,
            selectRegion,
            level,
            zoom,
            selected,
            brush,
            snap,
            seek,
            select,
            change,
          }}
          onZoom={resize}
          pause={() => player.pause()}
        />
        <div className="tools">
          <div className="seg">
            <button aria-pressed={!brush} onClick={() => setBrush("")}>
              <MousePointer2 />
              选择
            </button>
            <button aria-pressed={!!brush} onClick={() => setBrush(last)}>
              <Pencil />
              绘制
            </button>
          </div>
          <select
            value={brush || ""}
            aria-label="音符画笔"
            onChange={(e) => {
              setBrush(e.target.value);
              setLast(e.target.value);
            }}
          >
            <option value="" disabled>
              选画笔
            </option>
            {[
              "01",
              "04",
              "0F",
              "0E",
              "0G",
              "0H",
              "0A",
              "21",
              "22",
              "23",
              "02",
              "03",
            ].map((code) => (
              <option key={code} value={code}>
                {labels[code]}
              </option>
            ))}
          </select>
          <select
            value={snap}
            onChange={(e) => setSnap(+e.target.value)}
            aria-label="网格吸附"
          >
            {subdivisions.map((n) => (
              <option key={n} value={n}>
                {snapLabel(n)}
              </option>
            ))}
          </select>
          <div className="group undo">
            <HintButton
              shortcut="Ctrl Z"
              aria-keyshortcuts="Control+z"
              className="icon"
              aria-label="撤销"
              disabled={!song.history[0]}
              onClick={() => history("undo")}
            >
              <Undo2 />
            </HintButton>
            <HintButton
              shortcut="Ctrl Y"
              aria-keyshortcuts="Control+y"
              className="icon"
              aria-label="重做"
              disabled={!song.history[1]}
              onClick={() => history("redo")}
            >
              <Redo2 />
            </HintButton>
          </div>
        </div>
        <div className="selection">
          {picked ? (
            <>
              <span>
                {labels[picked[2]]} · {clock(picked[0])}
                {picked[3] > picked[0] ? " — " + clock(picked[3]) : ""}
              </span>
              <div className="group">
                <HintButton
                  shortcut="Shift ←"
                  aria-keyshortcuts="Shift+ArrowLeft"
                  hint="提前 10 毫秒"
                  className="icon"
                  aria-label="提前"
                  onClick={() => nudge(-0.01)}
                >
                  <ChevronsLeft />
                </HintButton>
                <HintButton
                  shortcut="Shift →"
                  aria-keyshortcuts="Shift+ArrowRight"
                  hint="推后 10 毫秒"
                  className="icon"
                  aria-label="推后"
                  onClick={() => nudge(0.01)}
                >
                  <ChevronsRight />
                </HintButton>
                <HintButton
                  className="icon"
                  aria-label="换轨"
                  disabled={picked[2] === "0E"}
                  onClick={() =>
                    change(selected, [
                      picked[0],
                      23 - picked[1],
                      picked[2],
                      picked[3],
                    ])
                  }
                >
                  <ArrowDownUp />
                </HintButton>
                <HintButton
                  shortcut="Delete"
                  aria-keyshortcuts="Delete"
                  hint="删除整组"
                  className="icon"
                  aria-label="删除"
                  onClick={() => change(selected, null)}
                >
                  <Trash2 />
                </HintButton>
              </div>
            </>
          ) : (
            <span>
              {brush
                ? "在轨道空白处绘制" +
                  labels[brush] +
                  "，长按和连打可拖出持续时间"
                : "点击波形定位，拖动音符调整时间或换轨，右键删除"}
            </span>
          )}
        </div>
      </div>
    </main>
  );
}
