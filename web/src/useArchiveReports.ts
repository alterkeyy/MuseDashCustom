import { useState } from "react";
import { basename, choose, rpc, albumSound } from "./model";
import {
  remember,
  summarize,
  type ArchiveResult,
  type Receipt,
  type SongResult,
} from "./archiveReport";
import type { Popup } from "./Dialogs";

export type ArchiveActions = {
  entries: Receipt[];
  clear: () => void;
  verify: (file?: string) => Promise<void>;
  play: (path: string, track: SongResult) => Promise<ArrayBuffer | undefined>;
};

type Run = (
  name: string,
  work: () => Promise<void>,
  delayMs?: number,
  onFailure?: (error: string) => void,
) => Promise<boolean>;

function failed(path: string, error: string): Receipt {
  return {
    path,
    at: Date.now(),
    title: basename(path),
    state: "error",
    tracks: [],
    error,
  };
}

export function useArchiveReports(
  run: Run,
  pick: <T>(work: () => Promise<T | null>) => Promise<T | null>,
  player: HTMLAudioElement,
  show: (popup: Popup | null) => void,
) {
  const [entries, setEntries] = useState<Receipt[]>([]);
  function record(item: Receipt) {
    setEntries((previous) => remember(previous, item));
  }
  async function verify(file?: string) {
    const path = file ?? (await pick(() => choose("verify")));
    if (!path) return;
    let result: Receipt | undefined;
    await run(
      "完整解码并检查文件",
      async () => {
        const report = await rpc<ArchiveResult>({ type: "check", path });
        result = summarize(path, report, Date.now());
      },
      0,
      (message) => {
        result = failed(path, message);
      },
    );
    if (result) {
      record(result);
      show({ kind: "receipts" });
    }
  }
  async function play(path: string, track: SongResult) {
    if (!track.demo) return;
    player.pause();
    let bytes: ArrayBuffer | undefined;
    const expected = track.demo;
    await run(
      "读取已校验的选曲片段",
      async () => {
        bytes = await albumSound(path, track.member, expected);
      },
      100,
      (message) => record(failed(path, message)),
    );
    return bytes;
  }
  return {
    saved: (path: string, result: ArchiveResult) =>
      record(summarize(path, result, Date.now())),
    reports: {
      entries,
      verify,
      play,
      clear: () => {
        setEntries([]);
        show(null);
      },
    } satisfies ArchiveActions,
  };
}
