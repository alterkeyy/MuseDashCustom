import { TrialAudio, type Audition } from "./TrialAudio";
import {
  type ReactNode,
  useCallback,
  useRef,
  useState,
  type RefObject,
} from "react";
import {
  ArrowRight,
  Check,
  GitCompareArrows,
  LockKeyhole,
  Sparkles,
} from "lucide-react";
import { bound, clock, levels, range, type Note, type Song } from "./model";
import { features, styles } from "./recipe";
import "./Variation.css";

export type Target =
  { kind: "level" } | { kind: "region"; a: number; b: number };
export type Choice = {
  level: number;
  target: Target;
  density: number;
  style: string;
  features?: string[];
};
type Totals = {
  groups: number;
  holds: number;
  doubles: number;
  mashes: number;
};
export type Trial = {
  ticket: number | null;
  before: Totals;
  after: Totals;
  delta: {
    added: number;
    modified: number;
    lanes: number;
    holds: number;
    removed: number;
    first: number | null;
  };
  sample: {
    start: number;
    end: number;
    before: Note[];
    after: Note[];
    limited: boolean;
  };
};
type Props = {
  audition: Audition;
  volume: number;
  song: Song;
  level: number;
  target: Target;
  preview: (choice: Choice) => Promise<Trial | undefined>;
  accept: (ticket: number, at: number) => void;
  close: () => void;
};

const playStyles: Record<string, { name: string; enabled?: string[] }> = {
  current: { name: "沿用工程" },
  basic: { name: "基础点按", enabled: [] },
  sustain: { name: "长按与跨轨", enabled: ["holds", "cross"] },
  combination: { name: "双押与连打", enabled: ["doubles", "mash", "variants"] },
  full: { name: "全部玩法", enabled: Object.keys(features) },
};

function ShortChart({
  cursor,
  notes,
  start,
  end,
  title,
  counts,
}: {
  cursor: RefObject<SVGPathElement | null>;
  notes: Note[];
  start: number;
  end: number;
  title: string;
  counts: Totals;
}) {
  const px = (t: number) => sampleX((t - start) / (end - start));
  return (
    <div className="excerpt">
      <div>
        <strong>{title}</strong>
        <span>{counts.groups} 组</span>
        <span>{counts.holds} 长按</span>
        <span>{counts.doubles} 双押</span>
        <span>{counts.mashes} 连打</span>
      </div>
      <svg viewBox="0 0 600 58" role="img" aria-label={title + "双轨缩略图"}>
        <path d="M0 16H600 M0 42H600" stroke="var(--divider)" fill="none" />
        <path d="M0 29H600" stroke="var(--line)" />
        {notes.map(([time, lane, code, tail], i) => {
          const x = px(time),
            y = lane === 11 ? 16 : 42;
          const tone = lane === 11 ? "var(--air)" : "var(--ground)";
          if (code === "0E")
            return (
              <g key={i} fill="var(--accent)">
                <path
                  d={`M${x} 16V42`}
                  stroke="var(--focus-border)"
                  strokeWidth={2}
                />
                {[16, 42].map((pos) => (
                  <rect
                    key={pos}
                    x={x - 4}
                    y={pos - 4}
                    width={8}
                    height={8}
                    transform={`rotate(45 ${x} ${pos})`}
                  />
                ))}
              </g>
            );
          if (range(code))
            return (
              <g key={i} stroke={tone}>
                <path
                  d={`M${x} ${y}H${px(tail)}`}
                  strokeWidth={8}
                  strokeLinecap="round"
                  opacity={0.58}
                />
                {code === "0G" && (
                  <path
                    d={`M${x} ${y}H${px(tail)}`}
                    strokeWidth={5}
                    strokeDasharray="2 4"
                  />
                )}
                <circle cx={x} cy={y} r={4.5} fill={tone} />
                <circle
                  cx={px(tail)}
                  cy={y}
                  r={3.5}
                  fill="var(--track)"
                  strokeWidth={2}
                />
              </g>
            );
          return (
            <circle
              key={i}
              cx={x}
              cy={y}
              r={code === "04" ? 5 : 3.8}
              strokeWidth={2}
              stroke={["22", "23"].includes(code) ? "var(--lock)" : tone}
              fill={code === "01" ? "var(--track)" : tone}
            />
          );
        })}
        <path
          ref={cursor}
          className="trial-cursor"
          d="M0,0 V58"
          stroke="var(--ink)"
          transform="translate(-10,0)"
        />
      </svg>
    </div>
  );
}

const sampleX = (fraction: number) => 8 + bound(fraction, 0, 1) * 582;

export function Variation({
  audition,
  volume,
  song,
  level,
  target,
  preview,
  accept,
  close,
}: Props) {
  const settings = song.settings;
  const [density, setDensity] = useState(
    settings.level_density?.[level - 1] ?? settings.density,
  );
  const [style, setStyle] = useState(settings.style);
  const [focus, setFocus] = useState("current");
  const [trial, show] = useState<Trial>();
  const locks = song.protected_ranges?.[level] ?? [];
  const local = target.kind === "region";
  async function generate() {
    show(undefined);
    show(
      await preview({
        level,
        target,
        style,
        density,
        features: playStyles[focus].enabled,
      }),
    );
  }
  return (
    <>
      <div className="trial-body">
        <div className="trial-intro">
          <strong>{levels[level - 1]}</strong>
          <span>
            {local
              ? clock(target.a / 1000) + " – " + clock(target.b / 1000)
              : "整档 · " + clock(song.duration)}
          </span>
          {!!locks.length && (
            <span>
              <LockKeyhole />
              保留 {locks.length} 段
            </span>
          )}
        </div>
        <div className="trial-config">
          <label>
            编排风格
            <select
              value={style}
              aria-label="试编风格"
              onChange={(e) => {
                setStyle(e.target.value);
                show(undefined);
              }}
            >
              {Object.entries(styles).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <label>
            玩法
            <select
              value={focus}
              aria-label="试编玩法"
              onChange={(e) => {
                setFocus(e.target.value);
                show(undefined);
              }}
            >
              {Object.entries(playStyles).map(([key, v]) => (
                <option
                  key={key}
                  value={key}
                  disabled={
                    (key === "sustain" && (level === 1 || !!settings.pulse)) ||
                    (key === "combination" && level === 1)
                  }
                >
                  {v.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            密度 · {density}%
            <input
              type="range"
              aria-label="试编密度"
              min={40}
              max={180}
              value={density}
              onChange={(e) => {
                setDensity(+e.target.value);
                show(undefined);
              }}
            />
          </label>
        </div>
        {trial ? (
          <TrialComparison
            trial={trial}
            local={local}
            audition={audition}
            volume={volume}
            name="试编"
          />
        ) : (
          <div className="trial-empty">
            <GitCompareArrows aria-hidden />
            <strong>先预览，再决定是否替换</strong>
            <p>选择新的风格、玩法或密度，比较两版的上下轨和长按位置。</p>
          </div>
        )}
        <p>
          应用只改{local ? "此难度的选区" : "当前难度"}
          ，保留跨界持续段和保护区，不改变全局制谱参数。可撤销。下次重制三档时请先保护想保留的片段。
        </p>
      </div>
      <footer>
        <button type="button" onClick={close}>
          取消
        </button>
        <button
          type="button"
          className={trial?.ticket ? "" : "primary"}
          data-action="preview"
          onClick={generate}
        >
          <Sparkles />
          预览变化
        </button>
        <button
          type="button"
          className={trial?.ticket ? "primary" : ""}
          data-action="accept"
          disabled={!trial?.ticket}
          onClick={() => {
            if (trial?.ticket) accept(trial.ticket, trial.delta.first ?? 0);
          }}
        >
          {trial?.ticket ? <Check /> : <ArrowRight />}
          {local ? "应用到选区" : "应用到本档"}
        </button>
      </footer>
    </>
  );
}

export function TrialComparison({
  trial,
  local,
  audition,
  volume,
  name,
  summary,
}: {
  trial: Trial;
  local: boolean;
  audition: Audition;
  volume: number;
  name: "试编" | "录入" | "校准";
  summary?: ReactNode;
}) {
  const oldCursor = useRef<SVGPathElement>(null);
  const newCursor = useRef<SVGPathElement>(null);
  const follow = useCallback((fraction: number) => {
    const transform = "translate(" + sampleX(fraction) + ",0)";
    oldCursor.current?.setAttribute("transform", transform);
    newCursor.current?.setAttribute("transform", transform);
  }, []);
  const { sample } = trial;
  return (
    <>
      <div className="delta">
        {summary ??
          (trial.ticket === null ? (
            <span>
              {name === "试编"
                ? "编排没有变化，可调整风格或密度再试。"
                : "录入结果与原谱一致。"}
            </span>
          ) : (
            <>
              <span>
                新增 <strong>{trial.delta.added}</strong>
              </span>
              <span>
                替换 <strong>{trial.delta.modified}</strong>
              </span>
              <span>
                移除 <strong>{trial.delta.removed}</strong>
              </span>
              <span>
                换轨 {trial.delta.lanes} · 长按变化 {trial.delta.holds}
              </span>
            </>
          ))}
        <span>
          片段 {clock(sample.start)} – {clock(sample.end)}
        </span>
      </div>
      <ShortChart
        {...sample}
        cursor={oldCursor}
        notes={sample.before}
        counts={trial.before}
        title="原谱"
      />
      <ShortChart
        {...sample}
        cursor={newCursor}
        notes={sample.after}
        counts={trial.after}
        title={name}
      />
      {trial.ticket !== null && (
        <TrialAudio
          name={name}
          key={trial.ticket}
          follow={follow}
          length={sample.end - sample.start}
          volume={volume}
          load={(alternate) => audition(trial.ticket!, alternate)}
        />
      )}
      <p>
        {trial.ticket !== null &&
          (volume === 0
            ? "主音量已静音。"
            : "试听使用原曲和编辑时刻的击打提示。")}
        数量按{local ? "所选区间" : "当前整档"}统计，缩略图展示
        {trial.ticket ? "首次变化附近" : "开头"}最多 8 秒的编辑谱面。
        {sample.limited && "每排仅显示前 128 组。"}
      </p>
    </>
  );
}
