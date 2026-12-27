import { useState } from "react";
import { Check, Magnet, LockKeyhole } from "lucide-react";
import { clock, levels } from "./model";
import { Numeric } from "./Numeric";
import { useAppearance } from "./Appearance";
import { subdivisions, snapLabel } from "./preferences";
import type { Audition } from "./TrialAudio";
import { TrialComparison, type Trial } from "./Variation";
import "./AlignPanel.css";

type Params = {
  snap: number;
  strength: number;
  toleranceMs: number;
  shiftMs: number;
  anchorMs?: number;
};
export type AlignedTrial = Trial & {
  alignment: {
    selected: number;
    moved: number;
    unchanged: number;
    protected: number;
    boundary: number;
    conflicts: number;
    max_ms: number;
  };
};
export type PreviewAlignment = (
  params: Params,
) => Promise<AlignedTrial | undefined>;
type Props = {
  suggested?: number | null;
  a: number;
  b: number;
  level: number;
  audition: Audition;
  volume: number;
  preview: PreviewAlignment;
  accept: (ticket: number, at: number) => void;
  close: () => void;
};

export function AlignPanel({
  suggested,
  a,
  b,
  level,
  preview,
  accept,
  close,
  volume,
  audition,
}: Props) {
  const { preferences } = useAppearance();
  const [params, set] = useState<Params>({
    snap: preferences.snap,
    strength: 80,
    toleranceMs: 45,
    shiftMs: 0,
  });
  const [result, show] = useState<{ request: Params; plan?: AlignedTrial }>();
  // An in-flight response belongs to exactly the controls that requested it.
  const trial = result?.request === params ? result.plan : undefined;
  const { snap, strength, toleranceMs, shiftMs } = params;
  function patch(fields: Partial<Params>) {
    if (
      Object.entries(fields).every(([k, v]) => params[k as keyof Params] === v)
    )
      return;
    show(undefined);
    set((prev) => ({ ...prev, ...fields }));
  }
  const stats = trial?.alignment;
  return (
    <>
      <div className="trial-body align-body">
        <div className="trial-intro">
          <strong>{levels[level - 1]}</strong>
          <span>
            {clock(a / 1000)} – {clock(b / 1000)}
          </span>
          <span>
            <LockKeyhole />
            保留音符组合
          </span>
        </div>
        <div className="align-grid">
          <label>
            节拍网格
            <select
              aria-label="校准网格"
              value={snap}
              onChange={(e) =>
                patch({
                  snap: +e.target.value,
                  anchorMs: +e.target.value ? params.anchorMs : undefined,
                })
              }
            >
              {subdivisions.map((n) => (
                <option key={n} value={n}>
                  {n ? snapLabel(n) : "只平移"}
                </option>
              ))}
            </select>
          </label>
          <Numeric
            name="平移 · 毫秒"
            min={-250}
            max={250}
            value={shiftMs}
            onChange={(shiftMs) => patch({ shiftMs })}
          />
          <fieldset disabled={!snap}>
            <Numeric
              name="容差 · 毫秒"
              min={1}
              max={250}
              value={toleranceMs}
              onChange={(toleranceMs) => patch({ toleranceMs })}
            />
          </fieldset>
          <label>
            吸附力度 · {strength}%
            <input
              aria-label="吸附力度"
              type="range"
              min={0}
              max={100}
              step={5}
              value={strength}
              onChange={(e) => patch({ strength: +e.target.value })}
              disabled={!snap}
            />
          </label>
        </div>
        <div className="anchor-line">
          <label className="tick">
            <input
              type="checkbox"
              disabled={!snap}
              checked={params.anchorMs !== undefined}
              onChange={(e) =>
                patch({
                  anchorMs: e.target.checked ? (suggested ?? a) : undefined,
                })
              }
            />
            指定局部首拍
          </label>
          {params.anchorMs !== undefined ? (
            <Numeric
              name="原曲位置 · 毫秒"
              min={a}
              max={b - 1}
              value={params.anchorMs}
              onChange={(anchorMs) => patch({ anchorMs })}
            />
          ) : (
            <span>
              {suggested != null
                ? "建议用强起音 " + clock(suggested / 1000) + " 作为基准"
                : "以选区内的一拍为基准，其他变速段保持原网格"}
            </span>
          )}
        </div>
        <p>
          先平移，负值提前。
          {snap
            ? "再把容差内的起点向最近的节拍线移动。100% 表示完全吸附。"
            : "当前不吸附到节拍线。"}{" "}
          长按和连打的时长保持不变。
        </p>
        {trial && stats ? (
          <>
            <TrialComparison
              trial={trial}
              local
              audition={audition}
              volume={volume}
              name="校准"
              summary={
                <>
                  <span>
                    移动{" "}
                    <strong>
                      {stats.moved} / {stats.selected}
                    </strong>{" "}
                    组
                  </span>
                  <span>
                    最大调整 <strong>{stats.max_ms.toFixed(1)} ms</strong>
                  </span>
                </>
              }
            />
            <p className="kept-notes" role="status">
              {stats.moved === stats.selected ? (
                "区间内所有音符已调整，音符总数不变。"
              ) : (
                <>
                  {stats.moved === 0
                    ? "没有需要移动的音符，可调整平移或容差。"
                    : "保留原位的音符"}
                  {stats.unchanged > 0 && (
                    <span>无需调整 {stats.unchanged}</span>
                  )}
                  {stats.protected > 0 && (
                    <span>保护或跨界 {stats.protected}</span>
                  )}
                  {stats.boundary > 0 && <span>移动越界 {stats.boundary}</span>}
                  {stats.conflicts > 0 && (
                    <span>间距冲突 {stats.conflicts}</span>
                  )}
                </>
              )}
            </p>
          </>
        ) : (
          <div className="trial-empty">
            <Magnet aria-hidden />
            <strong>只调时间，保留每一组音符</strong>
            <p>不跨越 A/B、保护区或裁剪边界。可能导致冲突的音符会留在原位。</p>
          </div>
        )}
      </div>
      <footer>
        <button onClick={close}>取消</button>
        <button
          data-action="align-preview"
          className={trial?.ticket ? "" : "primary"}
          onClick={async () => {
            show(undefined);
            show({ request: params, plan: await preview(params) });
          }}
        >
          <Magnet />
          预览校准
        </button>
        <button
          data-action="align-accept"
          className={trial?.ticket ? "primary" : ""}
          disabled={!trial?.ticket}
          onClick={() => {
            if (trial?.ticket)
              accept(trial.ticket, trial.delta.first ?? a / 1000);
          }}
        >
          <Check />
          应用到选区
        </button>
      </footer>
    </>
  );
}
