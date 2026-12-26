import { useEffect, useRef, useState } from "react";
import { Headphones, Pause, Play } from "lucide-react";
import { toast } from "sonner";
import { bound } from "./model";
import { observePlayback } from "./playback";

export type Audition = (
  ticket: number,
  alternate: boolean,
) => Promise<ArrayBuffer | undefined>;

// At most two short excerpts belong to one review. Keep a single player so
// switching takes or closing the dialog cannot leave a second clip playing.
export function TrialAudio({
  name,
  first = "原谱",
  disabled = false,
  follow,
  volume,
  length,
  load,
}: {
  name:
    "录入" | "试编" | "建议" | "校准" | "练习片段" | "所选音轨" | "选曲片段";
  disabled?: boolean;
  first?: string | null;
  follow?: (fraction: number) => void;
  volume: number;
  length: number;
  load: (alternate: boolean) => Promise<ArrayBuffer | undefined>;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const position = useRef<HTMLInputElement>(null);
  const clock = useRef<HTMLTimeElement>(null);
  const [side, select] = useState<boolean | null>(null);
  const [playing, setPlaying] = useState(false);
  const [duration, measure] = useState<number>();
  const cache = useRef(new Map<boolean, string>());

  useEffect(() => {
    if (audio.current) audio.current.volume = volume;
  }, [volume]);
  useEffect(() => {
    const player = audio.current!;
    const urls = cache.current;
    const stop = observePlayback(
      player,
      { a: null, b: null },
      (time) => {
        if (player.hasAttribute("src")) follow?.(time / length);
        if (position.current) position.current.value = String(time);
        if (clock.current)
          clock.current.textContent =
            time.toFixed(1) +
            " / " +
            (Number.isFinite(player.duration)
              ? player.duration
              : length
            ).toFixed(1) +
            "s";
      },
      setPlaying,
      () => {},
    );
    return () => {
      stop();
      player.pause();
      player.removeAttribute("src");
      player.load();
      for (const url of urls.values()) URL.revokeObjectURL(url);
      urls.clear();
    };
  }, [length, follow]);

  async function toggle(alternate: boolean) {
    const player = audio.current;
    if (!player) return;
    if (side === alternate && !player.paused) {
      player.pause();
      return;
    }
    if (side !== alternate) {
      player.pause();
      let url = cache.current.get(alternate);
      if (!url) {
        const bytes = await load(alternate);
        if (!bytes || player !== audio.current) return;
        url = URL.createObjectURL(new Blob([bytes], { type: "audio/ogg" }));
        cache.current.set(alternate, url);
      }
      select(alternate);
      player.src = url;
      player.load();
    }
    try {
      if (player.ended) player.currentTime = 0;
      await player.play();
    } catch (error) {
      if (
        audio.current !== player ||
        (error instanceof DOMException && error.name === "AbortError")
      )
        return;
      toast.error(
        error instanceof DOMException && error.name === "NotAllowedError"
          ? "片段已就绪，请再次点击播放"
          : "无法试听，请检查系统 Vorbis 解码支持",
      );
    }
  }
  return (
    <div
      className="trial-audio"
      role="group"
      aria-label={
        first === null ? "试听" + name : first + "和" + name + "对比试听"
      }
    >
      <Headphones aria-hidden />
      {(first === null ? [true] : [false, true]).map((alt) => {
        const active = alt === side && playing;
        const title = alt || first === null ? name : first;
        return (
          <button
            key={title}
            type="button"
            aria-label={(active ? "暂停" : "试听") + title}
            disabled={disabled}
            data-side={alt ? "after" : "before"}
            aria-pressed={active}
            onClick={() => toggle(alt)}
          >
            {active ? (
              <Pause fill="currentColor" />
            ) : (
              <Play fill="currentColor" />
            )}
            {title}
          </button>
        );
      })}
      <input
        ref={position}
        type="range"
        disabled={disabled || side === null}
        aria-label={first === null ? name + "试听位置" : "对比试听位置"}
        min={0}
        max={duration ?? length}
        step={0.01}
        defaultValue={0}
        onChange={(e) => {
          if (audio.current)
            audio.current.currentTime = bound(
              e.target.valueAsNumber,
              0,
              duration ?? length,
            );
        }}
      />
      <time ref={clock} />
      <audio
        ref={audio}
        hidden
        onLoadedMetadata={(event) => {
          const seconds = event.currentTarget.duration;
          measure(
            Number.isFinite(seconds) && seconds > 0 ? seconds : undefined,
          );
        }}
      />
    </div>
  );
}
