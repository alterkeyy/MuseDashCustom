import { useState } from "react";
import { CheckCircle2, CircleAlert, Copy, RefreshCw } from "lucide-react";
import { toast } from "sonner";

export type Diagnostics = {
  ok: boolean;
  version: string;
  platform: string;
  arch: string;
  checks: { name: string; ok: boolean; required: boolean; detail: string }[];
};

export function DiagnosticReport({
  report,
  recheck,
}: {
  report: Diagnostics;
  recheck: () => void;
}) {
  const [manual, setManual] = useState(false);
  const platform =
    report.platform === "windows"
      ? "Windows"
      : report.platform === "linux"
        ? "Linux"
        : report.platform;
  const supports = !!document
    .createElement("audio")
    .canPlayType('audio/ogg; codecs="vorbis"');
  const rows = [
    ...report.checks,
    {
      name: "窗口试听",
      ok: supports,
      required: false,
      detail: supports
        ? "系统 WebView 声明支持 OGG Vorbis，未检测扬声器。"
        : report.platform === "linux"
          ? "未确认 Vorbis 支持。可检查 GStreamer 的 Ogg 和 Vorbis 插件。"
          : "未确认 Vorbis 支持。可更新 WebView2 运行时。",
    },
  ];
  const summary = report.ok ? "基础转码可用" : "基础转码需要修复";
  const status = (item: Diagnostics["checks"][number]) =>
    item.ok ? "通过" : item.required ? "未通过" : "可选";
  const lines = [
    "MuseDashCustom Studio " +
      report.version +
      " · " +
      platform +
      " " +
      report.arch,
    summary,
    ...rows.map((r) => "[" + status(r) + "] " + r.name + "  " + r.detail),
  ].join("\n");
  async function copy() {
    try {
      await navigator.clipboard.writeText(lines);
      setManual(false);
      toast.success("已复制诊断结果");
    } catch {
      setManual(true);
    }
  }
  return (
    <>
      <div className="diagnosis-summary">
        <strong>{summary}</strong>
        <span>
          {platform} {report.arch} · v{report.version}
        </span>
      </div>
      <dl className="diagnosis">
        {rows.map((item) => (
          <div key={item.name} data-status={item.ok ? "ok" : "issue"}>
            <dt>
              {item.ok ? <CheckCircle2 /> : <CircleAlert />}
              {item.name}
              <span>{status(item)}</span>
            </dt>
            <dd>{item.detail}</dd>
          </div>
        ))}
      </dl>
      <p>
        仅使用本地静音样本，不读取歌曲、用户名或游戏目录。复制内容不含文件路径。
      </p>
      {manual && (
        <label>
          请按 Ctrl+C 复制
          <textarea
            readOnly
            aria-label="诊断文本"
            rows={5}
            value={lines}
            ref={(el) => el?.select()}
          />
        </label>
      )}
      <footer>
        <button onClick={recheck}>
          <RefreshCw />
          重新检查
        </button>
        <button className="primary" onClick={copy}>
          <Copy />
          复制结果
        </button>
      </footer>
    </>
  );
}
