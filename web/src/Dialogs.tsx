import * as Dialog from "@radix-ui/react-dialog";
import { useState, type ReactNode } from "react";
import { ArrowRight, FileMusic, FolderOpen, X } from "lucide-react";
import type { Capacity } from "./useTiming";
import { Numeric } from "./Inspector";
import { DiagnosticReport, type Diagnostics } from "./Diagnostics";
import {
  albums,
  basename,
  clock,
  defaults,
  currentGrid,
  levels,
  type Grid,
  type BatchResult,
  type Options,
  type Probe,
  type Report,
  type Song,
} from "./model";

export type Popup =
  | { kind: "import"; path: string; info: Probe }
  | { kind: "check"; report: Report }
  | { kind: "limits"; capacity: Capacity }
  | { kind: "grid" }
  | { kind: "pack"; files: string[] }
  | { kind: "tools" }
  | { kind: "doctor"; report: Diagnostics }
  | { kind: "batch"; result: BatchResult }
  | { kind: "preview"; url: string }
  | { kind: "discard"; next: () => void }
  | { kind: "overwrite"; path: string; next: () => void };

function Sheet({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="shade" />
        <Dialog.Content className="modal" aria-describedby={undefined}>
          <header>
            <Dialog.Title>{title}</Dialog.Title>
            <Dialog.Close asChild>
              <button aria-label="关闭" className="icon">
                <X />
              </button>
            </Dialog.Close>
          </header>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
export function Dialogs({
  popup,
  close,
  song,
  level,
  load,
  write,
  pack,
  collect,
  grid,
  go,
  volume,
  trim,
  recovery,
  tool,
}: {
  popup: Popup;
  close: () => void;
  song: Song | null;
  level: number;
  load: (path: string, member?: string, options?: Options) => void;
  write: (ext: string, after?: () => void) => void;
  collect: (files: string[]) => void;
  pack: (files: string[], title: string, color: string) => void;
  grid: (value: Grid | null) => void;
  go: (time: number, level: number) => void;
  volume: number;
  trim: (end: number, resetPreview: boolean) => void;
  recovery: string;
  tool: (id: string) => void;
}) {
  const [options, set] = useState(defaults);
  const [title, setTitle] = useState("我的曲包"),
    [color, setColor] = useState("#b9a7ff");
  const [files, setFiles] = useState(popup.kind === "pack" ? popup.files : []);
  const [changes, setChanges] = useState(
    (song ? currentGrid(song, level) : undefined)?.changes
      .map((row) => row.join(" "))
      .join("\n") ?? "",
  );
  const [error, fail] = useState("");
  const sheet = (title: string, body: ReactNode) => (
    <Sheet close={close} title={title}>
      {body}
    </Sheet>
  );
  switch (popup.kind) {
    case "discard":
      return sheet(
        "当前工程有未保存的修改",
        <>
          <p>
            工程文件会保留三档谱面、歌曲、曲绘和书签。导出的谱包无法完整恢复编辑记录。
          </p>
          <footer>
            <button onClick={close}>取消</button>
            <button
              onClick={() => {
                close();
                popup.next();
              }}
            >
              放弃修改
            </button>
            <button
              className="primary"
              onClick={() => {
                close();
                write("mdc", popup.next);
              }}
            >
              先保存工程
            </button>
          </footer>
        </>,
      );
    case "overwrite":
      return sheet(
        "确认替换文件",
        <>
          <p>{popup.path}</p>
          <p>这个位置已有同名文件，替换后将无法恢复。</p>
          <footer>
            <button onClick={close}>取消</button>
            <button
              className="warn"
              onClick={() => {
                close();
                popup.next();
              }}
            >
              确认覆盖
            </button>
          </footer>
        </>,
      );
    case "import": {
      const { path, info } = popup;
      if (info.members)
        return sheet(
          info.title || "选择曲目",
          <div className="list">
            {info.members.map((member) => (
              <button key={member} onClick={() => load(path, member)}>
                <FileMusic />
                {member}
              </button>
            ))}
          </div>,
        );
      return sheet(
        "导入音视频",
        <>
          <p>{basename(path)}</p>
          <label>
            音轨
            <select
              onChange={(e) => set({ ...options, track: +e.target.value })}
            >
              {(info.tracks?.length ? info.tracks : ["首条音轨"]).map(
                (track, i) => (
                  <option key={i} value={i + 1}>
                    {track}
                  </option>
                ),
              )}
            </select>
          </label>
          <div className="pair">
            <Numeric
              name="从第几秒截取"
              value={options.start}
              min={0}
              max={999999}
              step={0.1}
              onChange={(n) => set({ ...options, start: n })}
            />
            <Numeric
              name="长度 · 秒，0 到结尾"
              value={options.length}
              min={0}
              max={1200}
              step={0.1}
              onChange={(n) => set({ ...options, length: n })}
            />
          </div>
          <label>
            分析音源
            <select
              value={options.stem}
              onChange={(e) =>
                set({ ...options, stem: e.target.value, manual_bpm: 0 })
              }
            >
              <option value="mix">原曲 · 本地分析</option>
              <option value="drums">Demucs · 鼓组</option>
              <option value="bass">Demucs · 贝斯</option>
              <option value="vocals">Demucs · 人声</option>
              <option value="other">Demucs · 其他</option>
            </select>
          </label>
          {options.stem === "mix" ? (
            <Numeric
              name="手动铺拍 BPM · 0 自动识别"
              value={options.manual_bpm}
              min={0}
              max={300}
              step={0.1}
              onChange={(n) => set({ ...options, manual_bpm: n })}
            />
          ) : (
            <p>
              需另装 Demucs 和 htdemucs
              模型。首次使用可能下载权重。分轨仅用于分析。
            </p>
          )}
          <p>支持 3 秒到 20 分钟的本地片段。弱节拍曲目可指定 40–300 BPM。</p>
          <footer>
            <button onClick={close}>取消</button>
            <button
              className="primary"
              onClick={() => load(path, undefined, options)}
            >
              分析并制谱 <ArrowRight />
            </button>
          </footer>
        </>,
      );
    }
    case "preview":
      return sheet(
        "试听导出效果",
        <>
          <audio
            controls
            autoPlay
            src={popup.url}
            ref={(node) => {
              if (node) node.volume = volume;
            }}
          />
          <p>已应用裁剪、增益和淡入淡出设置。关闭窗口结束试听。</p>
        </>,
      );
    case "grid":
      return sheet(
        levels[level - 1] + " · 分段变速",
        <>
          <p>
            每行填写一个小节号和 BPM，中间用空格分隔。小节号从 2
            开始，按升序排列，BPM 为 40–255 的整数。网格以当前裁剪起点为准。
          </p>
          <textarea
            aria-label="变速表"
            rows={6}
            placeholder={"4 142\n6 91"}
            value={changes}
            onChange={(e) => setChanges(e.target.value)}
          />
          {error && <p role="alert">{error}</p>}
          <footer>
            <button onClick={() => grid(null)}>恢复自动估计</button>
            <button
              className="primary"
              onClick={() => {
                const list = changes.trim()
                  ? changes
                      .trim()
                      .split(/\n/)
                      .map((l) => l.trim().split(/\s+/).map(Number))
                  : [];
                let last = 1;
                for (const row of list) {
                  if (
                    row.length !== 2 ||
                    !row.every(Number.isInteger) ||
                    row[0] <= last ||
                    row[0] > 999 ||
                    row[1] < 40 ||
                    row[1] > 255
                  ) {
                    fail("请检查小节顺序、BPM 和每行数字个数");
                    return;
                  }
                  last = row[0];
                }
                grid({
                  bpm: song!.settings.bpm,
                  origin: song!.settings.start,
                  changes: list as [number, number][],
                });
              }}
            >
              保存变速表
            </button>
          </footer>
        </>,
      );
    case "pack":
      return sheet(
        "创建 MDP 曲包",
        <>
          <div className="pair">
            <label>
              曲包标题
              <input
                value={title}
                maxLength={120}
                onChange={(e) => setTitle(e.target.value)}
              />
            </label>
            <label>
              标题颜色
              <input
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value)}
              />
            </label>
          </div>
          <button
            className="wide"
            onClick={async () => {
              const paths = await albums();
              if (paths) setFiles([...new Set([...files, ...paths])]);
            }}
          >
            <FolderOpen />
            添加 MDM 谱包
          </button>
          <div className="list">
            {files.map((p) => (
              <button
                key={p}
                title="从曲包中移除"
                onClick={() => setFiles(files.filter((f) => f !== p))}
              >
                {basename(p)}
                <X />
              </button>
            ))}
          </div>
          <p>曲包会原样保留各首歌曲的谱面，最多 256 首。</p>
          <footer>
            <button onClick={close}>取消</button>
            <button
              disabled={!files.length || !title.trim()}
              className="primary"
              onClick={() => pack(files, title, color)}
            >
              打包 {files.length} 首
            </button>
          </footer>
        </>,
      );
    case "limits": {
      const { max_bars, levels: usage, suggested_end: end } = popup.capacity;
      const settings = song!.settings;
      const reset =
        end !== null &&
        settings.preview >= 0 &&
        settings.preview >= end - settings.start - 0.1;
      return sheet(
        "导出区间超过 " + max_bars + " 小节",
        <>
          <p>
            以下难度的音符超出谱面上限。点击时间定位到原曲中第一个越界音符。
          </p>
          <div className="limit-list">
            {Object.entries(usage).map(([id, row]) =>
              row.first_overflow === null ? null : (
                <div key={id}>
                  <strong>{levels[+id - 1]}</strong>
                  <button
                    className="text"
                    onClick={() => go(row.first_overflow!, +id)}
                  >
                    {clock(row.first_overflow)} <ArrowRight />
                  </button>
                </div>
              ),
            )}
          </div>
          {end !== null ? (
            <>
              <p>
                建议将导出终点设为 <strong>{clock(end)}</strong>（
                {end.toFixed(3)}{" "}
                秒）。原曲和手工音符都会保留，跨过终点的长按、连打整组不导出。
              </p>
              {reset && (
                <p className="trim-hint">
                  试听起点已超出新区间，采用建议时将恢复自动选段。
                </p>
              )}
            </>
          ) : (
            <p>
              未找到各档都有可用音符的安全终点。请在音频页调整起点，或降低 BPM
              并重新制谱。
            </p>
          )}
          <footer>
            <button onClick={close}>继续编辑</button>
            {end !== null && (
              <button className="primary" onClick={() => trim(end, reset)}>
                采用建议终点
              </button>
            )}
          </footer>
        </>,
      );
    }
    case "check": {
      const report = popup.report;
      return sheet(
        "导出前检查",
        <>
          <p>
            {report.title} · {clock(report.duration_seconds)} · CustomAlbums /
            MDM
          </p>
          {Object.entries(report.charts).map(([level, stats]) => (
            <section key={level} className="report">
              <h2>
                {levels[+level - 1]} · {stats.objects} 组{" "}
                <span>
                  {stats.types["0F"] || 0} 长按　{stats.types["0E"] || 0} 双押　
                  {stats.types["0G"] || 0} 连打
                </span>
              </h2>
              <p>
                第 {stats.last_bar} 小节结束 · 裁掉 {stats.trimmed} 个事件 ·{" "}
                {stats.tempo_changes} 次变速
              </p>
              <button
                className="text"
                onClick={() => go(stats.peak_at + song!.settings.start, +level)}
              >
                最密 2 秒有 {stats.peak_groups} 组，跳到{" "}
                {clock(stats.peak_at + song!.settings.start, false)}
              </button>
            </section>
          ))}
          <footer>
            <button onClick={close}>继续编辑</button>
            <button className="primary" onClick={() => write("mdm")}>
              导出 MDM <ArrowRight />
            </button>
          </footer>
        </>,
      );
    }
    case "batch": {
      const { completed, failed, skipped, results } = popup.result;
      const included = results.flatMap((r) => (r.path ? [r.path] : []));
      return sheet(
        "批量制谱结果",
        <>
          <h2>
            完成 {completed} 首　失败 {failed} 首　未处理 {skipped} 首
          </h2>
          <div className="list">
            {results.map((row, i) => (
              <p key={i} title={row.path ?? row.input}>
                {row.path
                  ? "✓ " + basename(row.path)
                  : "× " + basename(row.input) + " · " + row.error}
              </p>
            ))}
          </div>
          <footer>
            <button onClick={close}>关闭</button>
            <button
              className="primary"
              disabled={!completed}
              onClick={() => collect(included)}
            >
              将成功曲目打包为 MDP
            </button>
          </footer>
        </>,
      );
    }
    case "doctor":
      return sheet(
        "运行环境检查",
        <DiagnosticReport
          report={popup.report}
          recheck={() => tool("doctor")}
        />,
      );
    case "tools":
      return sheet(
        "工作室工具",
        <>
          <div className="list">
            {[
              ["import", "高级导入 · 选择音轨、截取片段或指定 BPM"],
              ...(song
                ? [
                    [
                      "recover",
                      recovery
                        ? "关闭恢复副本 · " + basename(recovery)
                        : "启用恢复副本 · 停止编辑 60 秒后保存",
                    ],
                    [
                      "guide",
                      "导出" + levels[level - 1] + "校对音频 · 含双轨击打提示",
                    ],
                  ]
                : []),
              ["demo", "切换到 Orbit 示例"],
              ["batch", "批量制谱 · 原曲自动分析，同名文件保留"],
              ["pack", "创建多曲包 MDP"],
              ["verify", "深度校验 MDM / MDP 音频和谱面"],
              ["doctor", "运行环境检查"],
            ].map(([id, label]) => (
              <button data-tool={id} key={id} onClick={() => tool(id)}>
                {label}
                <ArrowRight />
              </button>
            ))}
          </div>
          <h2>快捷操作</h2>
          <div className="shortcuts">
            {[
              ["空格", "播放 / 暂停"],
              ["← →", "前后音符"],
              ["Shift + ← →", "微调 10 毫秒"],
              ["Delete", "删除整组"],
              ["Ctrl + Z / Y", "撤销 / 重做"],
              ["Ctrl + O / S", "打开 / 保存"],
              ["Ctrl + E", "导出前检查"],
              ["− / =", "缩放时间轴"],
            ].map(([key, label]) => (
              <span key={key}>
                <kbd>{key}</kbd>
                {label}
              </span>
            ))}
          </div>
        </>,
      );
  }
}
