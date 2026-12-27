import type { ArchiveActions } from "./useArchiveReports";
import type { InputAudio } from "./ImportForm";
import type { PracticeActions } from "./practice";
import type { PreviewAlignment } from "./AlignPanel";
import { PreferencesPanel } from "./PreferencesPanel";
import type { MixActions } from "./LoudnessPanel";
import type { Take, RecordedTrial } from "./take";
import type { Audition } from "./TrialAudio";
import * as Dialog from "@radix-ui/react-dialog";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { ArrowRight, FileMusic, FolderOpen, X } from "lucide-react";
import type { Capacity } from "./useTiming";
import { Variation, type Choice, type Target, type Trial } from "./Variation";
import { Preflight } from "./Preflight";
import { Toolbox, Shortcuts } from "./Toolbox";
import { DiagnosticReport, type Diagnostics } from "./Diagnostics";
import {
  basename,
  clock,
  currentGrid,
  levels,
  type Grid,
  type Options,
  type Probe,
  type Report,
  type Song,
} from "./model";

import type { BatchResult, QueueActions } from "./useBatch";
const ArchivePanel = lazy(() =>
  import("./ArchivePanel").then((m) => ({ default: m.ArchivePanel })),
);
const PracticePanel = lazy(() =>
  import("./PracticePanel").then((m) => ({ default: m.PracticePanel })),
);
const AlignPanel = lazy(() =>
  import("./AlignPanel").then((m) => ({ default: m.AlignPanel })),
);
const LoudnessPanel = lazy(() =>
  import("./LoudnessPanel").then((m) => ({ default: m.LoudnessPanel })),
);
const Recording = lazy(() =>
  import("./Recording").then((m) => ({ default: m.Recording })),
);
const ImportForm = lazy(() =>
  import("./ImportForm").then((m) => ({ default: m.ImportForm })),
);
const BatchSetup = lazy(() =>
  import("./BatchPanel").then((m) => ({ default: m.BatchSetup })),
);
const BatchResults = lazy(() =>
  import("./BatchPanel").then((m) => ({ default: m.BatchResults })),
);
export type Popup =
  | { kind: "preferences" }
  | { kind: "receipts" }
  | ({ kind: "practice" } & PracticeActions)
  | { kind: "align"; a: number; b: number; preview: PreviewAlignment }
  | ({ kind: "levels" } & MixActions)
  | { kind: "batchSetup"; files: string[] }
  | { kind: "trial"; target: Target }
  | { kind: "record"; src: string; a: number; b: number }
  | { kind: "import"; path: string; info: Probe; issue?: string }
  | { kind: "check"; report: Report }
  | { kind: "limits"; capacity: Capacity }
  | { kind: "grid" }
  | { kind: "pack"; files: string[] }
  | { kind: "tools" }
  | { kind: "keys" }
  | { kind: "doctor"; report: Diagnostics }
  | { kind: "batch"; result: BatchResult }
  | { kind: "preview"; url: string }
  | { kind: "discard"; next: () => void }
  | { kind: "overwrite"; path: string; next: () => void };

function Sheet({
  title,
  kind,
  blocked,
  close,
  children,
}: {
  title: string;
  kind: Popup["kind"];
  blocked: boolean;
  close: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open && !blocked) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="shade" />
        <Dialog.Content
          className="modal"
          inert={blocked}
          data-panel={kind}
          aria-describedby={undefined}
          onOpenAutoFocus={(e) => {
            const field = (e.target as HTMLElement).querySelector<HTMLElement>(
              "[data-focus]",
            );
            if (field) {
              e.preventDefault();
              field.focus();
            }
          }}
        >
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
  queue,
  playTrial,
  inputAudio,
  reports,
  openArchive,
  openPractice,
  previewChart,
  previewRecording,
  acceptChart,
  popup,
  pickAlbums,
  blocked,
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
  queue: QueueActions;
  playTrial: Audition;
  inputAudio: InputAudio;
  reports: ArchiveActions;
  openArchive: (path: string, member?: string) => void;
  openPractice: (level: number, a: number, b: number, report?: Report) => void;
  previewRecording: (take: Take) => Promise<RecordedTrial | undefined>;
  previewChart: (choice: Choice) => Promise<Trial | undefined>;
  acceptChart: (ticket: number, time: number) => void;
  pickAlbums: () => Promise<string[] | null>;
  blocked: boolean;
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
    <Sheet blocked={blocked} close={close} title={title} kind={popup.kind}>
      {body}
    </Sheet>
  );
  switch (popup.kind) {
    case "receipts":
      return sheet(
        "最近谱包",
        <Suspense fallback={<p>读取校验记录…</p>}>
          <ArchivePanel
            key={reports.entries[0]?.at}
            actions={reports}
            volume={volume}
            open={openArchive}
          />
        </Suspense>,
      );
    case "preferences":
      return sheet("偏好设置", <PreferencesPanel close={close} />);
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
        <Suspense fallback={<p>准备导入设置…</p>}>
          <ImportForm
            inputAudio={inputAudio}
            path={path}
            info={info}
            issue={popup.issue}
            submit={(options) => load(path, undefined, options)}
            close={close}
          />
        </Suspense>,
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
              const paths = await pickAlbums();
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
    case "levels":
      return sheet(
        "响度与峰值",
        <Suspense fallback={<p>正在整理测量结果…</p>}>
          <LoudnessPanel
            {...popup}
            close={close}
            volume={volume}
            go={(t) => go(t, level)}
          />
        </Suspense>,
      );
    case "practice":
      return sheet(
        "导出练习谱",
        <Suspense fallback={<p>读取选区…</p>}>
          <PracticePanel {...popup} volume={volume} close={close} />
        </Suspense>,
      );
    case "align":
      return sheet(
        "选区节拍校准",
        <Suspense fallback={<p>准备选区…</p>}>
          <AlignPanel
            suggested={
              song?.sections.find((s) => s.a === popup.a && s.b === popup.b)
                ?.anchor
            }
            {...popup}
            level={level}
            audition={playTrial}
            volume={volume}
            accept={acceptChart}
            close={close}
          />
        </Suspense>,
      );
    case "record":
      return sheet(
        "选区跟拍",
        <Suspense fallback={<p>准备跟拍…</p>}>
          <Recording
            level={level}
            src={popup.src}
            a={popup.a}
            b={popup.b}
            guards={
              (song?.protected_ranges?.[level] ?? []).filter(
                ([start, end]) => start < popup.b && end > popup.a,
              ).length
            }
            audition={playTrial}
            volume={volume}
            preview={previewRecording}
            accept={acceptChart}
            close={close}
          />
        </Suspense>,
      );
    case "trial":
      return sheet(
        popup.target.kind === "region" ? "试编选区" : "试编当前难度",
        <Variation
          song={song!}
          level={level}
          target={popup.target}
          audition={playTrial}
          volume={volume}
          preview={previewChart}
          accept={acceptChart}
          close={close}
        />,
      );
    case "check":
      return sheet(
        "导出前检查",
        <Preflight
          practice={(level, [a, b]) => openPractice(level, a, b, popup.report)}
          report={popup.report}
          start={song!.settings.start}
          stars={song!.settings.stars}
          go={go}
          close={close}
          save={() => write("mdm")}
        />,
      );
    case "batchSetup":
      return sheet(
        "批量制谱",
        <Suspense fallback={<p>加载队列…</p>}>
          <BatchSetup
            inputs={popup.files}
            song={song}
            queue={queue}
            close={close}
          />
        </Suspense>,
      );
    case "batch":
      return sheet(
        "批量制谱 · 结果与重试",
        <Suspense fallback={<p>读取结果…</p>}>
          <BatchResults
            verify={reports.verify}
            inputAudio={inputAudio}
            key={popup.result.id}
            result={popup.result}
            queue={queue}
            pack={collect}
          />
        </Suspense>,
      );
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
        <Toolbox
          level={level}
          hasSong={!!song}
          previous={queue.last}
          recent={reports.entries.length}
          hasRegion={
            !!song && song.markers.a !== null && song.markers.b !== null
          }
          recovery={recovery}
          run={tool}
        />,
      );
    case "keys":
      return sheet("快捷键", <Shortcuts />);
  }
}
