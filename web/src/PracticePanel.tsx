import { useState } from "react";
import { CheckCheck, Download, Repeat2, Timer } from "lucide-react";
import { Numeric } from "./Numeric";
import { clock, levels } from "./model";
import { TrialAudio } from "./TrialAudio";
import {
  practiceIssue,
  type Practice,
  type PracticeActions,
  type PracticeReport,
} from "./practice";
import "./PracticePanel.css";

function Pattern({ report }: { report: PracticeReport }) {
  return (
    <div className="practice-plan" role="status">
      <strong title={report.title}>{report.title}</strong>
      <div
        className="loop-strip"
        role="img"
        aria-label={
          "准备 2 秒，每轮 " +
          report.clip_seconds.toFixed(2) +
          " 秒，休息 " +
          report.rest_seconds.toFixed(2) +
          " 秒"
        }
      >
        <i style={{ flex: report.lead_seconds }} />
        {Array.from({ length: report.repeats }, (_, i) => (
          <div
            key={i}
            style={{ flex: report.clip_seconds + report.rest_seconds }}
          >
            <b style={{ flex: report.clip_seconds }} />
            <i style={{ flex: report.rest_seconds }} />
          </div>
        ))}
      </div>
      <div className="pass-labels">
        <span>
          <Timer />
          准备 2 秒
        </span>
        <span>每轮 {report.clip_seconds.toFixed(2)} 秒</span>
        <span>
          {report.repeats} 轮 · {clock(report.duration_seconds)}
        </span>
      </div>
      <dl className="practice-counts">
        <div>
          <dt>每轮音符</dt>
          <dd>{report.per_repeat} 组</dd>
        </div>
        <div>
          <dt>总计</dt>
          <dd>{report.groups} 组</dd>
        </div>
        <div>
          <dt>固定 BPM</dt>
          <dd>{report.bpm}</dd>
        </div>
        <div>
          <dt>末音小节</dt>
          <dd>{report.last_bar} / 999</dd>
        </div>
      </dl>
    </div>
  );
}

export function PracticePanel({
  initial,
  supplemented,
  back,
  inspect,
  listen,
  write,
  close,
  volume,
}: PracticeActions & { close: () => void; volume: number }) {
  const [spec, set] = useState(initial);
  const [checked, store] = useState<{
    spec: Practice;
    result?: PracticeReport | string;
  }>();
  const result = checked?.spec === spec ? checked.result : undefined;
  const report = typeof result === "string" ? undefined : result;
  const issue = practiceIssue(spec);
  const patch = (update: Partial<Practice>) => {
    if (
      Object.entries(update).every(
        ([key, value]) => value === spec[key as keyof Practice],
      )
    )
      return;
    set((current) => ({ ...current, ...update }));
    store(undefined);
  };
  return (
    <>
      <div className="trial-body practice-body">
        <div className="trial-intro">
          <strong>
            {levels[spec.level - 1]} · {supplemented ? "自动补编" : "练习"}
          </strong>
          <span>
            {clock(spec.a / 1000)} – {clock(spec.b / 1000)}
          </span>
          <span>
            <Repeat2 />
            {back ? "练习最密段" : "独立单档 MDM"}
          </span>
        </div>
        <div className="trial-config">
          <Numeric
            strict
            name="速度 · %"
            value={spec.speed}
            min={50}
            max={125}
            onChange={(speed) => patch({ speed })}
          />
          <Numeric
            strict
            name="轮数"
            value={spec.repeats}
            min={1}
            max={12}
            onChange={(repeats) => patch({ repeats })}
          />
          <Numeric
            strict
            name="每轮休息 · 毫秒"
            value={spec.gapMs}
            min={250}
            max={5000}
            onChange={(gapMs) => patch({ gapMs })}
          />
        </div>
        <div className="pace-presets" role="group" aria-label="常用练习速度">
          {[50, 75, 90, 100, 110, 125].map((speed) => (
            <button
              type="button"
              data-rate={speed}
              key={speed}
              aria-pressed={speed === spec.speed}
              onClick={() => patch({ speed })}
            >
              {speed}%
            </button>
          ))}
        </div>
        <p
          className={issue ? "practice-note" : ""}
          role={issue ? "alert" : undefined}
        >
          {issue ||
            (back
              ? "已选取最密两秒附近的片段，尽量保留完整长按与连打。沿用导出增益，变速时音高也会改变。"
              : "只取当前难度的 A/B 片段，沿用导出增益。每轮结束后留出休息时间。变速时音高也会改变。")}
        </p>
        {report ? (
          <>
            <Pattern report={report} />
            {report.omitted_ranges > 0 && (
              <p role="status" className="practice-note">
                有 {report.omitted_ranges}{" "}
                组长按或连打跨越边界，未加入练习谱。移动 A/B 点可保留完整组合。
              </p>
            )}
            <TrialAudio
              first={null}
              name="练习片段"
              volume={volume}
              length={Math.min(8, report.duration_seconds)}
              load={() => listen(spec)}
            />
            <p>
              {volume === 0 && "主音量已静音。"}试听开头最多 8
              秒，包含准备时间和击打提示。正式导出的练习谱不含提示音。
            </p>
          </>
        ) : typeof result === "string" ? (
          <div className="trial-empty" role="alert">
            <Repeat2 aria-hidden />
            <strong>暂时无法生成练习谱</strong>
            <p className="practice-note">{result}</p>
          </div>
        ) : (
          <div className="trial-empty">
            <Repeat2 aria-hidden />
            <strong>把难点做成独立的练习谱</strong>
            <p>
              检查每轮音符、总时长和跨界长按。保留当前工程、原曲和手改内容。
            </p>
          </div>
        )}
      </div>
      <footer>
        <button onClick={back ?? close}>{back ? "返回预检" : "取消"}</button>
        <button
          data-action="practice-check"
          className={!report ? "primary" : ""}
          disabled={!!issue}
          onClick={async () => {
            store(undefined);
            store({ spec, result: await inspect(spec) });
          }}
        >
          <CheckCheck />
          检查练习谱
        </button>
        <button
          data-action="practice-export"
          className={report ? "primary" : ""}
          disabled={!report}
          onClick={() => {
            if (report) write(spec, report.title);
          }}
        >
          <Download />
          导出练习谱
        </button>
      </footer>
    </>
  );
}
