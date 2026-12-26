import type { Markers } from "./model";

type Scheduler = Pick<Window, "requestAnimationFrame" | "cancelAnimationFrame">;

// Follow the media clock, never integrate a frame delta. A seek or playback
// rate change must move the notes and the readout to the same sample time.
export function observePlayback(
  player: HTMLMediaElement,
  { a, b }: Pick<Markers, "a" | "b">,
  render: (seconds: number) => void,
  onState: (playing: boolean) => void,
  onError: () => void,
  animation: Scheduler = window,
) {
  let frame: number | null = null;
  let last: number | null = null;
  let playing: boolean | null = null;
  function tick() {
    frame = null;
    sync();
  }
  function sync() {
    const active = !player.paused && !player.ended;
    if (active && a !== null && b !== null && player.currentTime * 1000 >= b) {
      player.currentTime = a / 1000;
    }
    const time = player.currentTime;
    if (time !== last) {
      last = time;
      render(time);
    }
    if (active !== playing) {
      playing = active;
      onState(active);
    }
    if (active && frame === null) frame = animation.requestAnimationFrame(tick);
    else if (!active && frame !== null) {
      animation.cancelAnimationFrame(frame);
      frame = null;
    }
  }
  function restart() {
    // The media can end between two frames, including when an A/B loop ends
    // exactly at the duration. Resume only if both markers are present.
    if (a !== null && b !== null) {
      player.currentTime = a / 1000;
      void player.play().catch(onError);
    }
    sync();
  }
  const events = [
    "play",
    "pause",
    "seeked",
    "seeking",
    "loadedmetadata",
    "emptied",
    "timeupdate",
  ];
  player.addEventListener("ended", restart);
  for (const event of events) player.addEventListener(event, sync);
  sync();
  return () => {
    if (frame !== null) animation.cancelAnimationFrame(frame);
    player.removeEventListener("ended", restart);
    for (const event of events) player.removeEventListener(event, sync);
  };
}
