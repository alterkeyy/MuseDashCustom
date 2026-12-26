import { useMemo, useState } from "react";
import { AudioLines, Check, LocateFixed } from "lucide-react";
import { TrialAudio } from "./TrialAudio";
import { bound, clock } from "./model";
import { peakColumns, peakExcerpt, type MixReport } from "./loudness";
import "./LoudnessPanel.css";

export type MixActions = {
  report: MixReport;
  current: number;
  preview: (
    gain: number,
    offset: number,
    length: number,
  ) => Promise<ArrayBuffer | undefined>;
  apply: (gain: number) => void;
};
const decimal = (n: number) => (Math.abs(n) < 0.05 ? "0.0" : n.toFixed(1));
const gainText = (n: number) => (n >= 0.05 ? "+" : "") + decimal(n) + " dB";

function PeakPlot({ report, gain }: { report: MixReport; gain: number }) {
  const { input, ceiling } = report;
  const columns = useMemo(() => peakColumns(input.peaks), [input.peaks]);
  const w = 588;
  const step = w / columns.length;
  const y = (value: number) => 7 + bound((1 - value) / 42, 0, 1) * 62;
  const x = ((input.peak_at - input.start) / input.duration) * w;
  return (
    <div className="peak-plot">
      <div>
        <span>
          <AudioLines />
          建议增益下的真峰值
        </span>
        <span>
          {clock(input.start, false)} –{" "}
          {clock(input.start + input.duration, false)}
        </span>
      </div>
      <svg
        viewBox="0 0 600 76"
        role="img"
        aria-label={"建议增益下每秒真峰值，最高峰位于 " + clock(input.peak_at)}
      >
        <g transform="translate(6,0)">
          {[-36, -24, -12].map((db) => (
            <path key={db} d={"M0 " + y(db) + " H" + w} stroke="var(--line)" />
          ))}
          {columns.map((peak, i) => {
            const p = y(peak + gain);
            return (
              <rect
                key={i}
                x={step * i + 0.5}
                y={p}
                width={Math.max(1, step - 1)}
                height={Math.max(1, 70 - p)}
                fill={
                  Math.floor(x / step) === i ? "var(--ground)" : "var(--air)"
                }
                opacity={0.85}
                rx={1.3}
              />
            );
          })}
          <path
            d={"M0 " + y(ceiling) + " H" + w}
            stroke="var(--ground)"
            strokeDasharray="4 5"
            opacity=".65"
          />
          <path
            d={"M" + x + " 2 V73"}
            stroke="var(--ground)"
            strokeWidth="1.5"
          />
          <circle
            cx={x}
            cy={y(input.true_peak_dbtp + gain)}
            r="3.5"
            fill="var(--ground)"
          />
        </g>
      </svg>
    </div>
  );
}

export function LoudnessPanel({
  report,
  current,
  preview,
  apply,
  go,
  volume,
  close,
}: MixActions & {
  volume: number;
  go: (time: number) => void;
  close: () => void;
}) {
  const [target, select] = useState(-16);
  const { input, choices, ceiling } = report;
  const choice =
    choices.find((row) => row.target_lufs === target) ?? choices[0];
  const { gain_db: gain, limited_by: reason } = choice;
  const { offset, length } = peakExcerpt(input);
  const from = input.start + offset;
  const currentPeak = input.true_peak_dbtp + current;
  const same = Math.abs(current - gain) < 0.001;
  return (
    <>
      <div className="trial-body mix-body">
        <p>
          按导出范围测量，包含淡入淡出。建议值会替换当前增益，主播放条仍使用原曲。
        </p>
        <PeakPlot report={report} gain={gain} />
        <div className="mix-goals" role="group" aria-label="目标响度">
          <strong>目标响度 · LUFS</strong>
          {choices.map((row) => (
            <button
              key={row.target_lufs}
              aria-pressed={row.target_lufs === target}
              onClick={() => select(row.target_lufs)}
              data-goal={row.target_lufs}
            >
              {row.target_lufs}
            </button>
          ))}
        </div>
        <table className="levels-report" aria-label="片段增益比较">
          <thead>
            <tr>
              <th scope="col">导出设置</th>
              <th scope="col">固定增益</th>
              <th scope="col">预计响度</th>
              <th scope="col">预计真峰值</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">当前</th>
              <td>{gainText(current)}</td>
              <td>{decimal(input.integrated_lufs + current)} LUFS</td>
              <td data-hot={currentPeak > ceiling}>
                {decimal(currentPeak)} dBTP
              </td>
            </tr>
            <tr>
              <th scope="row">建议</th>
              <td>{gainText(gain)}</td>
              <td>{decimal(choice.estimated_lufs)} LUFS</td>
              <td>{decimal(choice.estimated_peak_dbtp)} dBTP</td>
            </tr>
          </tbody>
        </table>
        <p className="level-note" role="status" data-limited={!!reason}>
          {reason === "peak"
            ? "受真峰值限制，已降低建议增益。"
            : reason === "gain"
              ? "已达到可用增益范围。"
              : "按目标响度建议固定增益。"}
          以 {ceiling} dBTP 为编码前峰值上限，压缩后实测可能略有差异。
        </p>
        <div className="level-extra">
          <span>
            对比试听 · {clock(from)} – {clock(from + length)}
          </span>
          {input.range_lu !== null && (
            <span>响度范围 {decimal(input.range_lu)} LU</span>
          )}
        </div>
        <TrialAudio
          name="建议"
          first="当前"
          key={gain}
          volume={volume}
          length={length}
          load={(alternate) =>
            preview(alternate ? gain : current, offset, length)
          }
        />
        {volume === 0 && <p>主音量已静音。关闭窗口后可按 M 恢复声音。</p>}
      </div>
      <footer>
        <button
          className="text"
          onClick={() => go(input.peak_at)}
          data-action="go-peak"
        >
          <LocateFixed />
          定位峰值 {clock(input.peak_at)}
        </button>
        <button onClick={close}>取消</button>
        <button
          className="primary"
          data-action="apply-gain"
          disabled={same}
          onClick={() => apply(gain)}
        >
          <Check />
          {same ? "已是建议值" : "应用 " + gainText(gain)}
        </button>
      </footer>
    </>
  );
}
