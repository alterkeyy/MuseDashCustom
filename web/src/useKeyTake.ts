import { useAppearance } from "./Appearance";
import { useCallback, useEffect, useRef, useState } from "react";
import { bound, clock } from "./model";
import { KeyTake, keyLane, type Lane, type Recorded, type Span } from "./take";

type Indicator = { air: boolean; ground: boolean; count: number };
const idle: Indicator = { air: false, ground: false, count: 0 };
type Phase = "idle" | "loading" | "lead" | "live";

// This second player uses the current, already local URL. It neither changes
// the editor playhead nor inherits its A/B loop.
export function useKeyTake(
  { a, b }: Span,
  onFinish: (result: Recorded) => void,
) {
  const { keys: binding } = useAppearance();
  const audio = useRef<HTMLAudioElement>(null);
  const progress = useRef<HTMLProgressElement>(null);
  const display = useRef<HTMLTimeElement>(null);
  const active = useRef<KeyTake | null>(null);
  const completed = useRef(onFinish);
  completed.current = onFinish;
  const frame = useRef<number | null>(null);
  const [ready, setReady] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [issue, warn] = useState("");
  const [keys, mark] = useState(idle);

  const finish = useCallback((at?: number, reason?: string) => {
    const capture = active.current;
    active.current = null;
    if (frame.current !== null) cancelAnimationFrame(frame.current);
    frame.current = null;
    audio.current?.pause();
    setPhase("idle");
    mark(idle);
    if (reason) {
      warn(reason);
      return;
    }
    if (!capture || at === undefined) return;
    const result = capture.finish(at);
    if (result) completed.current(result);
    else warn("未录到有效按键。请在 A 点后敲击，至少录入 0.25 秒。");
  }, []);

  const readKey = useCallback((lane: Lane, id: string, down: boolean) => {
    const capture = active.current,
      player = audio.current;
    if (!capture || !player) return;
    const at = player.currentTime * 1000;
    if (down && (player.seeking || player.paused || player.readyState < 2))
      return;
    const changed = down
      ? capture.down(lane, id, at)
      : capture.up(lane, id, at);
    if (changed)
      mark({
        air: capture.pressed(11),
        ground: capture.pressed(12),
        count: capture.strokes.length,
      });
  }, []);

  useEffect(() => {
    const player = audio.current!;
    const key = (e: KeyboardEvent) => {
      if (!active.current || e.isComposing) return;
      const lane = keyLane(e.code, binding);
      if (!lane) return;
      const down = e.type === "keydown";
      if (down && (e.ctrlKey || e.altKey || e.metaKey)) return;
      e.preventDefault();
      e.stopPropagation();
      if (!down || !e.repeat) readKey(lane, e.code, down);
    };
    const blur = () => {
      if (active.current)
        finish(undefined, "窗口失去焦点，已停止本次录入。原谱保持不变。");
    };
    const hidden = () => {
      if (document.hidden) blur();
    };
    const end = () => {
      if (active.current)
        finish(Math.min(player.currentTime * 1000, active.current.b));
    };
    const paused = () => {
      if (active.current && player.paused && !player.ended)
        finish(undefined, "原曲播放中断，已停止录入。原谱保持不变。");
    };
    const fail = () => {
      setReady(false);
      finish(undefined, "无法播放原曲，请关闭窗口后检查本机音频支持。");
    };
    const loaded = () => setReady(true);
    window.addEventListener("keydown", key, true);
    window.addEventListener("keyup", key, true);
    window.addEventListener("blur", blur);
    document.addEventListener("visibilitychange", hidden);
    player.addEventListener("ended", end);
    player.addEventListener("pause", paused);
    player.addEventListener("error", fail);
    player.addEventListener("loadedmetadata", loaded);
    if (player.error) fail();
    else if (player.readyState >= 1) loaded();
    return () => {
      window.removeEventListener("keydown", key, true);
      window.removeEventListener("keyup", key, true);
      window.removeEventListener("blur", blur);
      document.removeEventListener("visibilitychange", hidden);
      player.removeEventListener("ended", end);
      player.removeEventListener("pause", paused);
      player.removeEventListener("error", fail);
      player.removeEventListener("loadedmetadata", loaded);
      active.current = null;
      if (frame.current !== null) cancelAnimationFrame(frame.current);
      player.pause();
      player.removeAttribute("src");
      player.load();
    };
  }, [finish, readKey, binding]);

  async function start(rate: number, volume: number, lead: boolean) {
    const player = audio.current;
    if (!player || active.current || !ready) return;
    const capture = new KeyTake({ a, b });
    active.current = capture;
    warn("");
    mark(idle);
    setPhase("loading");
    if (progress.current) progress.current.value = 0;
    let live = false;
    const tick = () => {
      if (active.current !== capture) return;
      const at = player.currentTime * 1000;
      if (at >= b) {
        finish(b);
        return;
      }
      if (!live && at >= a) {
        live = true;
        setPhase("live");
      }
      if (display.current)
        display.current.textContent =
          at < a ? "−" + ((a - at) / 1000).toFixed(1) + " s" : clock(at / 1000);
      if (progress.current)
        progress.current.value = bound((at - a) / (b - a), 0, 1);
      frame.current = requestAnimationFrame(tick);
    };
    try {
      player.volume = volume;
      player.playbackRate = rate;
      player.currentTime = Math.max(0, a / 1000 - (lead ? 1.5 : 0));
      await player.play();
      if (active.current !== capture) return;
      setPhase("lead");
      tick();
    } catch {
      if (active.current === capture)
        finish(undefined, "播放未启动。请重新开始录入，或检查试听音频。");
    }
  }
  return {
    audio,
    display,
    progress,
    ready,
    phase,
    issue,
    keys,
    readKey,
    start,
    stop: () => finish((audio.current?.currentTime ?? 0) * 1000),
  };
}
