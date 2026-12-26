import * as Dialog from "@radix-ui/react-dialog";
import { useState } from "react";
import { LoaderCircle } from "lucide-react";
import { toast } from "sonner";
import { cancel } from "./model";
import { finishBatch, type Progress } from "./useBatch";

// The active task must remain keyboard-accessible even when launched from
// another modal (export report, queue results, or variation comparison).
export function Busy({
  name,
  progress,
}: {
  name: string;
  progress: Progress | null;
}) {
  const [stopping, stop] = useState<"now" | "next" | null>(null);
  async function request(immediate: boolean) {
    if (stopping === "now" || (!immediate && stopping)) return;
    stop(immediate ? "now" : "next");
    try {
      await (immediate ? cancel() : finishBatch());
    } catch (reason) {
      stop(null);
      toast.error("无法请求停止 · " + String(reason));
    }
  }
  return (
    <Dialog.Root open>
      <Dialog.Portal>
        <Dialog.Overlay className="busy-mask" />
        <Dialog.Content
          className="busy"
          aria-describedby={undefined}
          onPointerDownOutside={(e) => e.preventDefault()}
          onEscapeKeyDown={(e) => {
            e.preventDefault();
            void request(true);
          }}
        >
          <Dialog.Title role="status">
            <LoaderCircle />
            {name}
            {progress && (
              <span>
                {progress.position} / {progress.total}
              </span>
            )}
          </Dialog.Title>
          {progress && (
            <>
              <p className="job-name" title={progress.name}>
                {progress.name}
              </p>
              <progress
                aria-label="批量进度"
                value={progress.position - 1}
                max={progress.total}
              />
            </>
          )}
          <div className="busy-actions">
            {progress && progress.position < progress.total && (
              <button
                type="button"
                data-action="finish-batch"
                disabled={!!stopping}
                onClick={() => request(false)}
              >
                {stopping === "next" ? "本首完成后停止" : "完成本首后停止"}
              </button>
            )}
            <button
              type="button"
              data-action="cancel"
              disabled={stopping === "now"}
              onClick={() => request(true)}
            >
              {stopping === "now"
                ? "正在取消…"
                : progress
                  ? "立即停止"
                  : "取消"}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
