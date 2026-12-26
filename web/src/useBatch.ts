import { useState } from "react";
import { Channel, invoke } from "@tauri-apps/api/core";
import {
  choose,
  chooseMany,
  probeForImport,
  type Probe,
  type Options,
  type Settings,
} from "./model";
import type { MixReport } from "./loudness";
import type { Popup } from "./Dialogs";

export type BatchResult = {
  id: number;
  directory: string;
  numbered: boolean;
  preset: boolean;
  target_lufs?: number;
  completed: number;
  failed: number;
  skipped: number;
  results: Array<
    { index: number; input: string; options?: Options } & (
      | { status: "pending" }
      | { status: "done"; path: string; gain?: MixReport["choices"][number] }
      | { status: "failed"; error: string }
    )
  >;
};
export type Progress = { position: number; total: number; name: string };
type Action =
  | {
      type: "start";
      files: string[];
      directory: string;
      numbered: boolean;
      preset?: Settings;
      targetLufs?: number;
    }
  | {
      type: "retry";
      id: number;
      index?: number;
      options?: Options;
      directory?: string;
      numbered?: boolean;
    }
  | { type: "forget"; id: number };
export type QueueActions = {
  last: BatchResult | null;
  files: () => Promise<string[] | null>;
  folder: () => Promise<string | null>;
  probe: (path: string) => Promise<Probe | undefined>;
  execute: (request: Action) => void;
};

export function useBatch(
  run: (
    name: string,
    work: () => Promise<void>,
    delayMs?: number,
  ) => Promise<boolean>,
  pick: <T>(work: () => Promise<T | null>) => Promise<T | null>,
  show: (popup: Popup | null) => void,
) {
  const [last, remember] = useState<BatchResult | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const queue: QueueActions = {
    last,
    files: () => pick(() => chooseMany("batch")),
    folder: () => pick(() => choose("folder")),
    async probe(path) {
      let info: Probe | undefined;
      await run("读取音轨信息", async () => {
        info = await probeForImport(path);
      });
      return info;
    },
    async execute(request) {
      const forget = request.type === "forget";
      await run(
        forget ? "清除批次记录" : "批量制谱",
        async () => {
          let current = true;
          const channel = new Channel<Progress>();
          channel.onmessage = (step) => {
            if (current) setProgress(step);
          };
          try {
            const result = await invoke<BatchResult | { cleared: true }>(
              "batch",
              { request, progress: channel },
            );
            if ("cleared" in result) {
              remember(null);
              show(null);
            } else {
              remember(result);
              show({ kind: "batch", result });
            }
          } finally {
            current = false;
            setProgress(null);
          }
        },
        forget ? 120 : 0,
      );
    },
  };
  return { queue, progress };
}

export const finishBatch = () => invoke<void>("finish_batch");
