import { useEffect, useRef, useState, type RefObject } from "react";
import { toast } from "sonner";
import { basename, rpc, type Song } from "./model";
import {
  changed,
  saveDelay,
  trackChanges,
  type Checkpoint,
  type Waiting,
} from "./recovery";

type Run = (
  name: string,
  work: () => Promise<void>,
  delay?: number,
  onFailure?: (message: string) => void,
) => Promise<boolean>;

export function useRecovery(
  song: Song | null,
  locked: boolean,
  active: RefObject<boolean>,
  run: Run,
) {
  const [copy, store] = useState<Checkpoint | null>(null);
  const waiting = useRef<Waiting<Song> | null>(null);
  const latest = useRef(song);
  latest.current = song;
  const pending = !!copy && !!song && changed(copy.written, song);
  const path = copy?.path ?? "";

  function clear() {
    waiting.current = null;
    store(null);
  }
  async function stop() {
    if (!copy || active.current) return;
    if (
      await run(
        "关闭恢复副本",
        async () => {
          await rpc({ type: "forgetRecovery" });
        },
        100,
      )
    ) {
      clear();
      toast.info("已停止自动更新，已有恢复文件会保留");
    }
  }
  async function write(target: string, overwrite: boolean, manual = false) {
    if (!song || latest.current !== song || active.current) return;
    const done = await run("更新恢复副本", async () => {
      await rpc({
        type: "write",
        path: target,
        settings: song.settings,
        markers: song.markers,
        recovery: true,
        overwrite,
      });
    });
    if (done) {
      waiting.current = null;
      store({ path: target, written: song, time: Date.now(), paused: false });
      if (!overwrite || manual)
        toast.success(
          (overwrite ? "恢复副本已更新" : "已启用恢复副本") +
            " · " +
            basename(target),
        );
    } else if (overwrite) {
      // Never silently arm a fresh overwrite after a failed revision check.
      // Keep the old path reserved until the user explicitly changes it.
      store((prev) =>
        prev?.path === target ? { ...prev, paused: true } : prev,
      );
    }
  }
  useEffect(() => {
    if (!pending || !path || !song || copy?.paused) {
      waiting.current = null;
      return;
    }
    const now = performance.now();
    waiting.current = trackChanges(waiting.current, song, now);
    if (locked) return;
    let timer = window.setTimeout(capture, saveDelay(waiting.current, now));
    function capture() {
      if (active.current || document.querySelector(".drag-readout")) {
        timer = window.setTimeout(capture, 500);
        return;
      }
      void write(path, true);
    }
    return () => window.clearTimeout(timer);
  }, [song, copy, pending, path, locked]);
  return {
    copy,
    path,
    pending,
    clear,
    stop,
    enable: (file: string) => write(file, false),
    update: () =>
      copy && !copy.paused && pending
        ? write(copy.path, true, true)
        : undefined,
  };
}
