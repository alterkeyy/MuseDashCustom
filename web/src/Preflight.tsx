import { useMemo, useState } from "react";
import {
  ChevronDown,
  CornerDownRight,
  Download,
  LocateFixed,
  Repeat2,
  Star,
} from "lucide-react";
import { bound, clock, levels, type Report } from "./model";
import { densityColumns } from "./density";
import "./Preflight.css";

type Stats = Report["charts"][number];
type Seek = (seconds: number) => void;

function Density({
  stats,
  duration,
  start,
  scale,
  level,
  seek,
}: {
  stats: Stats;
  duration: number;
  start: number;
  scale: number;
  level: number;
  seek: Seek;
}) {
  const graph = useMemo(
    () => densityColumns(stats.buckets, duration, stats.bucket_seconds),
    [stats, duration],
  );
  const [at, hover] = useState<number | null>(null);
  const x = (seconds: number) => bound((seconds / duration) * 100, 0, 100);
  const cursor = (button: HTMLButtonElement, clientX: number) => {
    const rect = button.getBoundingClientRect();
    return bound((clientX - rect.left) / rect.width, 0, 1) * (duration - 0.001);
  };
  // Pointer positions refer to cropped seconds. Jumping goes back to original time.
  const take = at ?? stats.peak_at;
  return (
    <button
      type="button"
      className="density"
      data-action="density"
      aria-label={
        levels[level - 1] +
        "密度图，方向键按两秒移动，回车定位到 " +
        clock(start + take)
      }
      onClick={(e) =>
        seek(e.detail ? cursor(e.currentTarget, e.clientX) : take)
      }
      onFocus={() => hover(stats.peak_at)}
      onBlur={() => hover(null)}
      onKeyDown={(e) => {
        if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(e.key)) return;
        e.preventDefault();
        const next =
          e.key === "Home"
            ? 0
            : e.key === "End"
              ? duration
              : take + (e.key === "ArrowLeft" ? -1 : 1) * stats.bucket_seconds;
        hover(bound(next, 0, duration - 0.001));
      }}
      onPointerMove={(e) => hover(cursor(e.currentTarget, e.clientX))}
      onPointerLeave={() => hover(null)}
    >
      <svg viewBox="0 0 640 38" preserveAspectRatio="none" aria-hidden>
        {graph.map(({ from, to, height }) => {
          const h = height ? Math.max(3, (height / scale) * 34) : 1;
          const hot = stats.peak_at >= from && stats.peak_at < to;
          return (
            <rect
              key={from}
              x={x(from) * 6.4 + 1}
              width={Math.max(1, ((to - from) * 640) / duration - 2)}
              y={37 - h}
              height={h}
              rx={1.5}
              fill="currentColor"
              opacity={hot ? 1 : height ? 0.66 : 0.35}
            />
          );
        })}
      </svg>
      <i className="density-cue" style={{ left: x(take) + "%" }} aria-hidden />
      {at !== null && (
        <span
          className="density-tip"
          style={{ left: bound(x(at), 8, 92) + "%" }}
        >
          {clock(start + at)}
        </span>
      )}
    </button>
  );
}

function ChartReview({
  practice,
  level,
  stars,
  stats,
  start,
  duration,
  scale,
  seek,
}: {
  practice: () => void;
  level: number;
  stars: number;
  stats: Stats;
  start: number;
  duration: number;
  scale: number;
  seek: Seek;
}) {
  const [more, toggle] = useState(false);
  const gap = stats.min_lane_gap;
  const run = stats.dense;
  const jump = (kind: string, name: string, value: string, time: number) => (
    <button
      className="text measure"
      type="button"
      data-action={kind}
      data-time={clock(time + start)}
      title={"定位到原曲 " + clock(time + start)}
      onClick={() => seek(time)}
    >
      {name}
      <strong>{value}</strong>
      <CornerDownRight aria-hidden />
    </button>
  );
  return (
    <article className="report" data-level={level}>
      <div className="summary-row">
        <h2>
          {levels[level - 1]}
          <span>
            <Star fill="currentColor" aria-hidden />
            {stars}
          </span>
        </h2>
        <strong>{stats.objects} 组</strong>
        <span>长按 {stats.types["0F"] || 0}</span>
        <span>双押 {stats.types["0E"] || 0}</span>
        <span>连打 {stats.types["0G"] || 0}</span>
        <span className="chart-end">
          {stats.last_bar} 小节 · {stats.tempo_changes} 次变速
        </span>
        <button
          type="button"
          data-action="practice-peak"
          className="practice-peak"
          onClick={practice}
          title={
            "练习 " +
            clock(stats.practice_range_ms[0] / 1000) +
            " – " +
            clock(stats.practice_range_ms[1] / 1000)
          }
          aria-label={"练习" + levels[level - 1] + "档最密段"}
        >
          <Repeat2 aria-hidden />
          练习最密段
        </button>
      </div>
      <Density {...{ level, stats, start, duration, scale, seek }} />
      <div className="measure-row">
        {jump("peak", "最密 2 秒", stats.peak_groups + " 组", stats.peak_at)}
        {gap &&
          jump(
            "lane",
            "同轨最短",
            Math.round(gap.seconds * 1000) + " ms",
            gap.at,
          )}
        {stats.gap_seconds > 0 &&
          jump(
            "rest",
            "最长间歇",
            stats.gap_seconds.toFixed(2) + " 秒",
            stats.gap_at,
          )}
        {stats.trimmed > 0 && (
          <span className="trim-count">裁掉 {stats.trimmed} 事件</span>
        )}
        <button
          type="button"
          className="text expand"
          aria-expanded={more}
          aria-controls={"detail-" + level}
          onClick={() => toggle(!more)}
        >
          {more ? "收起" : "详情"}
          <ChevronDown aria-hidden />
        </button>
      </div>
      <div className="chart-details" id={"detail-" + level} hidden={!more}>
        <div className="lane-counts">
          <span>空中 {stats.air_groups} 组</span>
          <div aria-hidden>
            <i
              style={{
                width:
                  (100 * stats.air_groups) /
                    Math.max(1, stats.air_groups + stats.ground_groups) +
                  "%",
              }}
            />
          </div>
          <span>地面 {stats.ground_groups} 组</span>
        </div>
        <p>
          长按共 {stats.hold_seconds.toFixed(2)} 秒 · 跨轨点按{" "}
          {stats.cross_taps} 次 · 连打共 {stats.mash_seconds.toFixed(2)} 秒 ·
          齿轮 {stats.types["0H"] || 0} 个
        </p>
        {run &&
          jump(
            "dense",
            "最长快段",
            run.groups + " 组 / " + run.seconds.toFixed(2) + " 秒",
            run.at,
          )}
        <p>
          双押在两轨各计一次，总数计一组。同轨间隔从上个动作结束计起。连续至少四组起点间隔不超过
          250 毫秒，记为快段。
        </p>
      </div>
    </article>
  );
}

export function Preflight({
  practice,
  report,
  start,
  stars,
  go,
  close,
  save,
}: {
  report: Report;
  practice: (level: number, range: [number, number]) => void;
  start: number;
  stars: number[];
  go: (time: number, level: number) => void;
  close: () => void;
  save: () => void;
}) {
  const charts = Object.entries(report.charts);
  const scale = Math.max(1, ...charts.flatMap(([, stats]) => stats.buckets));
  return (
    <>
      <div className="review-intro">
        <strong title={report.title}>{report.title}</strong>
        <span>{clock(report.duration_seconds)}</span>
        <span>CustomAlbums · MDM</span>
      </div>
      <div className="review-charts">
        {charts.map(([level, stats]) => (
          <ChartReview
            practice={() => practice(+level, stats.practice_range_ms)}
            key={level}
            level={+level}
            stars={stars[+level - 1]}
            stats={stats}
            start={start}
            duration={report.duration_seconds}
            scale={scale}
            seek={(time) => go(time + start, +level)}
          />
        ))}
      </div>
      <footer>
        <span>
          <LocateFixed aria-hidden />
          点击密度图或指标定位到原曲
        </span>
        <button onClick={close}>继续编辑</button>
        <button className="primary" onClick={save}>
          <Download /> 导出 MDM
        </button>
      </footer>
    </>
  );
}
