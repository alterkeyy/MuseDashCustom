import { LockKeyhole, LockKeyholeOpen } from "lucide-react";
import { HintButton } from "./HintButton";
import { clock, levels, type ProtectedRanges } from "./model";

export function Protections({
  level,
  spans,
  duration,
  open,
  remove,
}: {
  level: number;
  spans: ProtectedRanges[number];
  duration: number;
  open: (a: number, b: number) => void;
  remove: (index: number) => void;
}) {
  if (!spans.length) return null;
  return (
    <section className="protections">
      <h2>
        <LockKeyhole />
        {levels[level - 1]}保护区{" "}
        <span className="muted">{spans.length} 段</span>
      </h2>
      <p>重制时保留本段音符与空白，包括跨边界的长按。手动编辑仍可用。</p>
      <div className="protection-list">
        {spans.map(([from, to], index) => {
          const a = Math.max(0, from),
            b = Math.min(Math.floor(duration * 1000), to);
          const inside = b - a >= 250;
          const label = inside
            ? clock(a / 1000) + " – " + clock(b / 1000)
            : "校准后超出可选范围";
          return (
            <div key={from + "-" + to}>
              <button
                type="button"
                className="text"
                title={
                  inside
                    ? "选中此区间并定位到起点"
                    : "可调整校准偏移后再选中此段"
                }
                disabled={!inside}
                onClick={() => open(a, b)}
              >
                {label}
              </button>
              <HintButton
                type="button"
                className="icon"
                aria-label={"解除第 " + (index + 1) + " 段保护"}
                onClick={() => remove(index)}
              >
                <LockKeyholeOpen />
              </HintButton>
            </div>
          );
        })}
      </div>
    </section>
  );
}
