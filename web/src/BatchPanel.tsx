import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  CircleDashed,
  FileAudio,
  Files,
  FolderOpen,
  ListMusic,
  PackagePlus,
  RefreshCcw,
  X,
} from "lucide-react";
import { basename, type Song, type Probe, type Options } from "./model";
import { ImportForm, type InputAudio } from "./ImportForm";
import { Numeric } from "./Numeric";
import { HintButton } from "./HintButton";
import type { BatchResult, QueueActions } from "./useBatch";
import "./BatchPanel.css";

function Folder({
  path,
  choose,
  queue,
}: {
  path: string;
  choose: (folder: string) => void;
  queue: QueueActions;
}) {
  return (
    <button
      type="button"
      className="batch-folder"
      data-action="folder"
      title={path || "选择输出目录"}
      onClick={async () => {
        const next = await queue.folder();
        if (next) choose(next);
      }}
    >
      <FolderOpen />
      <span>{path || "选择输出目录"}</span>
      {path && <small>更换</small>}
    </button>
  );
}

function Numbering({
  value,
  set,
}: {
  value: boolean;
  set: (v: boolean) => void;
}) {
  return (
    <label className="tick" title="目标已存在时自动添加 (2)、(3) 等编号">
      <input
        type="checkbox"
        checked={value}
        onChange={(e) => set(e.target.checked)}
        aria-label="同名自动编号"
      />
      同名自动编号
    </label>
  );
}

export function BatchSetup({
  inputs,
  song,
  queue,
  close,
}: {
  inputs: string[];
  song: Song | null;
  queue: QueueActions;
  close: () => void;
}) {
  const [files, replace] = useState(inputs);
  const [folder, setFolder] = useState("");
  const [numbered, number] = useState(false);
  const [custom, customize] = useState(false);
  const [matched, setMatched] = useState(false);
  const [target, setTarget] = useState(-16);
  const badTarget = matched && !(target >= -24 && target <= -10);
  const cfg = song?.settings;
  const valid = !!cfg && !cfg.unapplied && !!cfg.levels.length;
  const duplicate =
    files.length -
    new Set(
      files.map((f) =>
        basename(f)
          .replace(/(.+)\.[^.]*$/, "$1")
          .toLowerCase(),
      ),
    ).size;
  async function add() {
    const selected = await queue.files();
    if (selected?.length)
      replace((prev) => [...new Set([...prev, ...selected])]);
  }
  return (
    <>
      <div className="batch-body">
        <div className="batch-summary">
          <strong>
            <ListMusic />
            已选 {files.length} 首
          </strong>
          <button onClick={add} data-action="batch-add">
            <Files />
            添加文件
          </button>
        </div>
        <div className="batch-list" aria-label="待制谱文件">
          {!files.length && (
            <button className="batch-empty" type="button" onClick={add}>
              <FileAudio />
              选择多个音视频、MDC 或 MDM
            </button>
          )}
          {files.map((file, i) => (
            <div className="batch-row" key={file}>
              <small>{i + 1}</small>
              <strong title={file}>{basename(file)}</strong>
              <HintButton
                className="icon"
                aria-label={"移除第 " + (i + 1) + " 首"}
                onClick={() => replace(files.filter((f) => f !== file))}
              >
                <X />
              </HintButton>
            </div>
          ))}
        </div>
        <Folder path={folder} choose={setFolder} queue={queue} />
        <div className="batch-options">
          <Numbering value={numbered} set={number} />
          <label className="tick">
            <input
              aria-label="采用当前编排"
              type="checkbox"
              checked={custom && valid}
              disabled={!valid}
              onChange={(e) => customize(e.target.checked)}
            />
            新媒体采用当前编排和难度
          </label>
        </div>
        <div className="batch-match">
          <label className="tick">
            <input
              type="checkbox"
              aria-label="批量匹配响度"
              checked={matched}
              onChange={(e) => setMatched(e.target.checked)}
            />
            统一目标响度
          </label>
          {matched ? (
            <Numeric
              strict
              name="目标 · LUFS"
              value={target}
              min={-24}
              max={-10}
              step={0.5}
              onChange={setTarget}
            />
          ) : (
            <span>沿用各曲原增益</span>
          )}
        </div>
        {matched && (
          <p>
            {badTarget
              ? "目标响度应为 −24 至 −10 LUFS。"
              : "逐首测量所选片段，包含已有工程与单曲。将替换输出增益，受峰值限制时保留余量。重试沿用本批目标。"}
          </p>
        )}
        {!!duplicate && !numbered && (
          <p className="batch-warning">
            有 {duplicate} 首输出同名。可启用自动编号，或稍后逐首重试。
          </p>
        )}
        <p>
          {custom && valid
            ? "沿用风格、玩法、密度、变速模式、难度、场景和谱师。速度与歌曲标签由各自的原曲决定。"
            : "新媒体按第一条音轨自动制谱。"}
          已有工程与单曲保留原谱，不启用分轨，不覆盖已有文件。
        </p>
        {!!queue.last && (
          <p>开始新批次会替换本次会话的上次列表。已输出的文件保留。</p>
        )}
      </div>
      <footer>
        <button onClick={close}>取消</button>
        <button
          className="primary"
          data-action="batch-start"
          disabled={!files.length || !folder || badTarget}
          onClick={() =>
            queue.execute({
              type: "start",
              files,
              directory: folder,
              numbered,
              preset: custom && valid ? cfg : undefined,
              targetLufs: matched ? target : undefined,
            })
          }
        >
          开始制谱
        </button>
      </footer>
    </>
  );
}

export function BatchResults({
  verify,
  inputAudio,
  result,
  queue,
  pack,
}: {
  result: BatchResult;
  verify: (path: string) => void;
  inputAudio: InputAudio;
  queue: QueueActions;
  pack: (files: string[]) => void;
}) {
  const [filter, select] = useState<"all" | "open" | "done">("all");
  const [directory, choose] = useState(result.directory);
  const [numbered, number] = useState(result.numbered);
  const { id, completed, failed, skipped, results } = result;
  const open = failed + skipped;
  const retry = (index?: number, options?: Options) =>
    queue.execute({ type: "retry", id, index, directory, numbered, options });
  type Row = BatchResult["results"][number];
  const [editing, edit] = useState<{ row: Row; info: Probe }>();
  async function adjust(row: Row) {
    const info = await queue.probe(row.input);
    if (info) edit({ row, info });
  }
  if (editing) {
    const { row, info } = editing;
    return (
      <ImportForm
        batch
        inputAudio={inputAudio}
        path={row.input}
        info={info}
        issue={row.status === "failed" ? row.error : undefined}
        initial={row.options}
        close={() => edit(undefined)}
        submit={(options) => retry(row.index, options)}
      />
    );
  }
  const shown = results.filter(
    (row) =>
      filter === "all" || (filter === "done") === (row.status === "done"),
  );
  return (
    <>
      <div className="batch-body">
        <div className="batch-summary">
          <div className="seg" role="group" aria-label="筛选批次">
            <button
              type="button"
              aria-pressed={filter === "all"}
              onClick={() => select("all")}
            >
              全部 {results.length}
            </button>
            <button
              type="button"
              aria-pressed={filter === "open"}
              onClick={() => select("open")}
              disabled={!open}
            >
              未完成 {open}
            </button>
            <button
              type="button"
              aria-pressed={filter === "done"}
              onClick={() => select("done")}
              disabled={!completed}
            >
              已生成 {completed}
            </button>
          </div>
          <span>
            {result.target_lufs !== undefined && (
              <>目标 {result.target_lufs} LUFS　</>
            )}
            {failed} 失败　{skipped} 未处理
          </span>
        </div>
        <div className="batch-list" aria-label="制谱结果">
          {shown.map((row) => {
            const done = row.status === "done";
            return (
              <div
                className="batch-row"
                key={row.index}
                data-result={row.status}
              >
                {done ? (
                  <CheckCircle2 aria-label="已生成" />
                ) : row.status === "pending" ? (
                  <CircleDashed aria-label="未处理" />
                ) : (
                  <AlertCircle aria-label="失败" />
                )}
                <div>
                  <strong title={row.input}>{basename(row.input)}</strong>
                  {done ? (
                    <>
                      <small title={row.path}>{basename(row.path)}</small>
                      {row.gain && (
                        <small className="batch-gain">
                          增益 {row.gain.gain_db > 0 ? "+" : ""}
                          {row.gain.gain_db.toFixed(1)} dB · 预计{" "}
                          {row.gain.estimated_lufs.toFixed(1)} LUFS
                          {row.gain.limited_by === "peak"
                            ? " · 峰值受限"
                            : row.gain.limited_by
                              ? " · 增益受限"
                              : ""}
                        </small>
                      )}
                    </>
                  ) : row.status === "failed" ? (
                    <p>{row.error}</p>
                  ) : (
                    <small>未处理</small>
                  )}
                </div>
                {!done && !/\.md[cmp]$/i.test(row.input) && (
                  <button
                    type="button"
                    data-adjust={row.index}
                    onClick={() => adjust(row)}
                    aria-label={"调整导入 " + basename(row.input)}
                    className="text"
                  >
                    调整导入
                  </button>
                )}
                {done && (
                  <button
                    className="text"
                    type="button"
                    data-verify={row.index}
                    aria-label={"校验 " + basename(row.path)}
                    onClick={() => verify(row.path)}
                  >
                    校验
                  </button>
                )}
                {!done && (
                  <button
                    type="button"
                    className="text"
                    data-retry={row.index}
                    onClick={() => retry(row.index)}
                  >
                    <RefreshCcw />
                    重试
                  </button>
                )}
              </div>
            );
          })}
        </div>
        {open > 0 && (
          <>
            <div className="batch-options">
              <strong>重试输出位置</strong>
              <Numbering value={numbered} set={number} />
            </div>
            <Folder path={directory} choose={choose} queue={queue} />
            <p>
              仅处理未完成的曲目。已生成的文件不会移动或重写。
              {result.preset && "继续使用本批次开始时的编排设置。"}
            </p>
          </>
        )}
        <p>
          关掉窗口前，可从工具菜单回到本次结果。清除列表会忘记这批文件路径，保留已生成的文件。
        </p>
      </div>
      <footer>
        <button
          className="text"
          data-action="forget"
          onClick={() => queue.execute({ type: "forget", id })}
        >
          清除列表
        </button>
        {open > 0 && (
          <button data-action="retry-all" onClick={() => retry()}>
            <RefreshCcw />
            重试未完成
          </button>
        )}
        <button
          className="primary"
          disabled={!completed}
          data-action="pack-batch"
          onClick={() =>
            pack(results.flatMap((r) => (r.status === "done" ? [r.path] : [])))
          }
        >
          <PackagePlus />
          打包 {completed} 首为 MDP
        </button>
      </footer>
    </>
  );
}
