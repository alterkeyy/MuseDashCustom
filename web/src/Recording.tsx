import { useAppearance } from "./Appearance";
import { subdivisions, snapLabel } from "./preferences";
import { useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  CircleDot,
  Headphones,
  LockKeyhole,
  Square,
  RotateCcw,
} from "lucide-react";
import { clock, levels } from "./model";
import { Numeric } from "./Numeric";
import { TrialComparison } from "./Variation";
import type { Audition } from "./TrialAudio";
import type { Lane, Recorded, RecordedTrial, Span, Take } from "./take";
import { useKeyTake } from "./useKeyTake";
import "./Recording.css";

type Props = Span & {
  src: string;
  level: number;
  guards: number;
  volume: number;
  audition: Audition;
  preview: (take: Take) => Promise<RecordedTrial | undefined>;
  accept: (ticket: number, at: number) => void;
  close: () => void;
};

export function Recording({
  a,
  b,
  src,
  level,
  volume,
  guards,
  preview,
  accept,
  audition,
  close,
}: Props) {
  const { keys: binding, preferences } = useAppearance();
  const [recorded, save] = useState<Recorded>();
  const [rate, speed] = useState(1);
  const [lead, preRoll] = useState(true);
  const [trial, show] = useState<RecordedTrial>();
  const [settings, configure] = useState<
    Pick<Take, "snap" | "holds" | "mode" | "adjustMs">
  >({ snap: preferences.snap, holds: true, mode: "layer", adjustMs: 0 });
  const body = useRef<HTMLDivElement>(null);
  const capture = useKeyTake({ a, b }, (data) => {
    show(undefined);
    save(data);
  });
  const { audio, keys, phase, ready, issue } = capture;
  const running = phase !== "idle";
  const ended = recorded && !running;
  const { mode, snap, adjustMs, holds } = settings;
  const replace = mode === "replace";
  const change = (patch: Partial<typeof settings>) => {
    show(undefined);
    configure((prev) => ({ ...prev, ...patch }));
  };
  useEffect(() => {
    if (body.current) body.current.scrollTop = 0;
  }, [running, trial]);
  async function review() {
    if (recorded && !running) {
      show(undefined);
      show(await preview({ ...recorded, level, ...settings }));
    }
  }
  function pad(lane: Lane) {
    const air = lane === 11;
    const pressed = air ? keys.air : keys.ground;
    const key = air ? binding[0] : binding[1];
    return (
      <button
        className="lane-pad"
        type="button"
        data-lane={lane}
        aria-keyshortcuts={key}
        aria-pressed={pressed}
        disabled={!running}
        onKeyDown={(e) => {
          if (e.key === " " || e.key === "Enter") {
            e.preventDefault();
            if (!e.repeat) capture.readKey(lane, "button", true);
          }
        }}
        onKeyUp={(e) => {
          if (e.key === " " || e.key === "Enter") {
            e.preventDefault();
            capture.readKey(lane, "button", false);
          }
        }}
        onBlur={() => capture.readKey(lane, "button", false)}
        onPointerDown={(e) => {
          if (e.button !== 0) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          capture.readKey(lane, "pointer" + e.pointerId, true);
        }}
        onLostPointerCapture={(e) =>
          capture.readKey(lane, "pointer" + e.pointerId, false)
        }
        onPointerUp={(e) =>
          capture.readKey(lane, "pointer" + e.pointerId, false)
        }
        onPointerCancel={(e) =>
          capture.readKey(lane, "pointer" + e.pointerId, false)
        }
      >
        <kbd>{key}</kbd>
        {air ? <ArrowUp /> : <ArrowDown />}
        {air ? "空中" : "地面"}
      </button>
    );
  }
  const n = trial?.recording;
  return (
    <>
      <div className="trial-body capture-body" ref={body}>
        <audio preload="auto" ref={audio} src={src} />
        <div className="trial-intro">
          <strong>{levels[level - 1]}</strong>
          <span>
            {clock(a / 1000)} – {clock(ended ? recorded.b / 1000 : b / 1000)}
          </span>
          {guards > 0 && (
            <span>
              <LockKeyhole />
              保留 {guards} 段
            </span>
          )}
        </div>
        {trial && n ? (
          <>
            <div className="take-results" role="status">
              <strong>
                {n.keys} 次按键 · 录入 {n.accepted} 组
              </strong>
              <span>{replace ? "替换录入区间" : "仅补充空位"}</span>
              {(n.skipped > 0 || n.blocked > 0) && (
                <p>
                  {n.skipped > 0 &&
                    "间距不足或补偿越界，跳过 " + n.skipped + " 组。"}
                  {n.blocked > 0 &&
                    "与保留内容或保护区冲突，跳过 " + n.blocked + " 组。"}
                </p>
              )}
            </div>
            <TrialComparison
              trial={trial}
              local
              audition={audition}
              name="录入"
              volume={volume}
            />
            <p>
              {replace
                ? "仅替换本次录入范围内未受保护的音符。"
                : "全部原有音符都会保留。"}{" "}
              可一次撤销，其他难度不变。
            </p>
          </>
        ) : (
          <>
            <div className="take-console" data-phase={phase}>
              <div className="take-meter">
                <strong role="status">
                  <CircleDot />
                  {phase === "lead"
                    ? "预听 · 等待 A 点"
                    : phase === "loading"
                      ? "准备播放"
                      : phase === "live"
                        ? "录入中"
                        : ended
                          ? "录入完成"
                          : "准备跟拍"}
                </strong>
                <time ref={capture.display}>
                  {running ? "" : clock((ended ? recorded.b : a) / 1000)}
                </time>
                <span>
                  {running ? keys.count : (recorded?.strokes.length ?? 0)}{" "}
                  次按键
                </span>
              </div>
              <progress
                ref={capture.progress}
                aria-label="跟拍进度"
                max={1}
                value={
                  running ? undefined : ended ? (recorded.b - a) / (b - a) : 0
                }
              />
              <div className="pair">
                {pad(11)}
                {pad(12)}
              </div>
            </div>
            {issue && (
              <p role="alert" className="take-warning">
                {issue}
              </p>
            )}
            {volume === 0 && (
              <p className="take-warning">
                主音量已静音。关闭窗口后按 M 恢复声音。
              </p>
            )}
            <p>
              到达 A 点后按 {binding[0]}、{binding[1]} 或点击按键。两轨相差 45
              毫秒以内记为双押。
              {holds
                ? "持续按住 240 毫秒记为长按，双押优先。"
                : "已关闭长按识别。"}
              只记录按键时间，不使用麦克风。
            </p>
            <fieldset className="take-settings" disabled={running}>
              <div className="trial-config take-config">
                <label>
                  跟拍速度
                  <select
                    aria-label="跟拍速度"
                    value={rate}
                    onChange={(e) => speed(+e.target.value)}
                  >
                    {[1, 0.75, 0.5].map((v) => (
                      <option key={v} value={v}>
                        {v} ×
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  节拍吸附
                  <select
                    aria-label="录入吸附"
                    value={snap}
                    onChange={(e) => change({ snap: +e.target.value })}
                  >
                    {subdivisions.map((v) => (
                      <option key={v} value={v}>
                        {snapLabel(v)}
                      </option>
                    ))}
                  </select>
                </label>
                <Numeric
                  name="补偿 · 毫秒"
                  min={-250}
                  max={250}
                  value={adjustMs}
                  onChange={(adjustMs) => change({ adjustMs })}
                />
              </div>
              <div className="take-rules">
                <label className="tick">
                  <input
                    type="checkbox"
                    checked={lead && a > 0}
                    disabled={a === 0}
                    onChange={(e) => preRoll(e.target.checked)}
                  />
                  提前预听（最多 1.5 秒）
                </label>
                <label className="tick">
                  <input
                    type="checkbox"
                    checked={holds}
                    onChange={(e) => change({ holds: e.target.checked })}
                  />
                  识别长按
                </label>
                <label className="tick">
                  <input
                    data-action="take-replace"
                    type="checkbox"
                    checked={replace}
                    onChange={(e) =>
                      change({ mode: e.target.checked ? "replace" : "layer" })
                    }
                  />
                  替换区间原谱
                </label>
              </div>
              <p className={replace ? "take-warning" : ""}>
                {replace
                  ? "仅替换录入范围，跨界长按和保护区会保留。"
                  : "默认只补充空位，已有音符全部保留。"}
                补偿为负数可提前音符，试听前可反复调整。
              </p>
            </fieldset>
          </>
        )}
      </div>
      <footer>
        <button onClick={close}>取消</button>
        {running ? (
          <button
            data-action="take-stop"
            className="stop-take"
            onClick={capture.stop}
          >
            <Square />
            结束录入
          </button>
        ) : trial ? (
          <>
            <button onClick={() => show(undefined)} data-action="take-edit">
              调整录入
            </button>
            <button
              className="primary"
              data-action="take-accept"
              disabled={!trial.ticket}
              onClick={() => {
                if (trial.ticket)
                  accept(trial.ticket, trial.delta.first ?? a / 1000);
              }}
            >
              <Check />
              应用到选区
            </button>
          </>
        ) : (
          <>
            <button
              data-action="take-start"
              className={recorded ? "" : "primary"}
              disabled={!ready}
              onClick={() => capture.start(rate, volume, lead)}
            >
              {recorded ? <RotateCcw /> : <CircleDot />}
              {recorded ? "重新跟拍" : "开始跟拍"}
            </button>
            {recorded && (
              <button
                className="primary"
                data-action="take-review"
                onClick={review}
              >
                <Headphones />
                预览录入
              </button>
            )}
          </>
        )}
      </footer>
    </>
  );
}
