import { useRef, useState } from "react";
import {
  CheckCircle2,
  AlertCircle,
  Disc3,
  FileCheck2,
  FolderOpen,
  Copy,
  Files,
  LibraryBig,
  Trash2,
  RefreshCw,
} from "lucide-react";
import { toast } from "sonner";
import type { ArchiveActions } from "./useArchiveReports";
import {
  compareChecksum,
  type Receipt,
  type SongResult,
} from "./archiveReport";
import { basename, clock, levels } from "./model";
import { TrialAudio } from "./TrialAudio";
import "./ArchivePanel.css";

const stateLabel = {
  saved: "结构已回读",
  verified: "深度校验通过",
  error: "校验未通过",
};
const time = new Intl.DateTimeFormat("zh-CN", {
  hour12: false,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
});

function CopyField({ name, value }: { name: string; value: string }) {
  const ref = useRef<HTMLInputElement>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      toast.success("已复制" + name);
    } catch {
      ref.current?.focus();
      ref.current?.select();
      toast.info("已选中" + name + "，可按 Ctrl+C 复制");
    }
  }
  return (
    <div className="report-copy">
      <span>{name}</span>
      <input
        ref={ref}
        aria-label={name}
        title={value}
        value={value}
        readOnly
        onFocus={(e) => e.currentTarget.select()}
      />
      <button
        type="button"
        className="icon"
        aria-label={"复制" + name}
        title={"复制" + name}
        onClick={copy}
      >
        <Copy />
      </button>
    </div>
  );
}

function HashCheck({ digest }: { digest: string }) {
  const [value, set] = useState("");
  const status = compareChecksum(digest, value);
  const description = {
    empty: "粘贴要比对的 64 位 SHA-256",
    invalid: "需填写 64 个十六进制字符",
    match: "与当前校验值一致",
    different: "校验值不同，请核对文件",
  }[status];
  return (
    <details className="hash-check">
      <summary>比对另一份校验值</summary>
      <input
        autoComplete="off"
        spellCheck={false}
        aria-label="待比对的 SHA-256"
        placeholder="粘贴 SHA-256"
        value={value}
        maxLength={256}
        onChange={(e) => set(e.currentTarget.value)}
      />
      <p role="status" data-match={status}>
        {description}
      </p>
    </details>
  );
}

function ChartTable({ track }: { track: SongResult }) {
  const full = track.levels[0]?.peak !== undefined;
  return (
    <table className="archive-totals">
      <caption>谱面统计</caption>
      <thead>
        <tr>
          <th scope="col">难度</th>
          <th scope="col">总组数</th>
          {full && (
            <>
              <th scope="col">长按</th>
              <th scope="col">双押</th>
              <th scope="col">连打</th>
              <th scope="col">峰值 / 2 秒</th>
            </>
          )}
        </tr>
      </thead>
      <tbody>
        {track.levels.map((row) => (
          <tr key={row.level} data-level={row.level}>
            <th scope="row">{levels[row.level - 1]}</th>
            <td>{row.groups}</td>
            {full && (
              <>
                <td>{row.holds}</td>
                <td>{row.doubles}</td>
                <td>{row.mash}</td>
                <td>{row.peak}</td>
              </>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Details({
  entry,
  actions,
  volume,
  open,
}: {
  entry: Receipt;
  actions: ArchiveActions;
  volume: number;
  open: (path: string, member?: string) => void;
}) {
  const [index, select] = useState(0);
  const [generation, reset] = useState(0);
  const track = entry.tracks[index];
  const verified = entry.state === "verified";
  const Status =
    entry.state === "error"
      ? AlertCircle
      : verified
        ? CheckCircle2
        : FileCheck2;
  const check = (path?: string) => {
    reset((n) => n + 1);
    void actions.verify(path);
  };
  return (
    <div className="archive-detail">
      <section className="archive-scroll">
        <div className="archive-lead" data-state={entry.state} role="status">
          <Status aria-hidden />
          <strong>{stateLabel[entry.state]}</strong>
          <time>{time.format(entry.at)}</time>
        </div>
        <div className="archive-title">
          <strong title={entry.title}>{entry.title}</strong>
          {entry.size != null && (
            <span>
              {entry.size < 1048576
                ? Math.ceil(entry.size / 1024) + " KiB"
                : (entry.size / 1048576).toFixed(2) + " MiB"}
            </span>
          )}
        </div>
        <div className="archive-copy">
          <CopyField name="文件路径" value={entry.path} />
          {entry.checksum && (
            <CopyField name="SHA-256" value={entry.checksum} />
          )}
        </div>
        {entry.checksum && <HashCheck digest={entry.checksum} />}
        {entry.error && (
          <div role="alert" className="archive-issue">
            {entry.error}
          </div>
        )}
        {entry.changed && (
          <div role="status" className="archive-issue">
            这个位置的文件内容与上次校验时不同。以下为本次读取结果。
          </div>
        )}
        {track?.member && (
          <label>
            曲包内曲目 · {entry.tracks.length} 首
            <select
              aria-label="曲包内曲目"
              value={index}
              onChange={(e) => select(+e.currentTarget.value)}
            >
              {entry.tracks.map((item, i) => (
                <option key={item.member} value={i}>
                  {i + 1}. {item.title} · {item.member}
                </option>
              ))}
            </select>
          </label>
        )}
        {track && (
          <>
            <div className="archive-meta">
              <span>{track.bpm} BPM</span>
              {track.duration != null && (
                <span>时长 {clock(track.duration)}</span>
              )}
              {track.preview != null && (
                <span>选曲 {track.preview.toFixed(1)} 秒</span>
              )}
              {track.scene && <span>{track.scene}</span>}
            </div>
            <ChartTable track={track} />
            {track.demo && track.preview && (
              <TrialAudio
                key={index + "-" + generation}
                first={null}
                name="选曲片段"
                volume={volume}
                length={track.preview}
                load={() => actions.play(entry.path, track)}
              />
            )}
          </>
        )}
        <p className="archive-note">
          {verified
            ? (volume === 0 ? "主音量已静音。" : "") +
              "已解码主音轨和选曲片段。结果对应校验时的文件，实机判定仍需游戏内测试。"
            : entry.error
              ? "请确认文件仍在原位置，或重新选择有效的 MDM、MDP 文件。"
              : "已检查文件结构。深度校验会完整解码音频，提供 SHA-256 和游戏选曲片段试听。"}
        </p>
      </section>
      <footer>
        <button
          type="button"
          data-action="verify-another"
          onClick={() => check()}
        >
          <Files />
          另选谱包
        </button>
        {track && (
          <button
            type="button"
            data-action="open-archive"
            onClick={() => open(entry.path, track.member)}
          >
            <FolderOpen />
            打开曲目
          </button>
        )}
        <button
          type="button"
          className="primary"
          data-action="recheck"
          onClick={() => check(entry.path)}
        >
          {entry.state === "saved" ? <FileCheck2 /> : <RefreshCw />}
          {entry.state === "saved" ? "深度校验" : "重新校验"}
        </button>
      </footer>
    </div>
  );
}

export function ArchivePanel({
  actions,
  volume,
  open,
}: {
  actions: ArchiveActions;
  volume: number;
  open: (path: string, member?: string) => void;
}) {
  const [path, setPath] = useState(actions.entries[0]?.path);
  const selected =
    actions.entries.find((row) => row.path === path) ?? actions.entries[0];
  if (!selected) return null;
  return (
    <div className="archive-layout">
      <aside>
        <nav aria-label="最近谱包">
          {actions.entries.map((entry) => {
            const Pack = entry.path.toLowerCase().endsWith(".mdp")
              ? LibraryBig
              : Disc3;
            return (
              <button
                type="button"
                key={entry.path}
                data-state={entry.state}
                aria-pressed={entry === selected}
                onClick={() => setPath(entry.path)}
              >
                <Pack aria-hidden />
                <span>
                  <strong title={entry.path}>{basename(entry.path)}</strong>
                  <small>{stateLabel[entry.state]}</small>
                </span>
              </button>
            );
          })}
        </nav>
        <p>最近 8 份 · 退出后清空</p>
        <button
          type="button"
          className="text"
          data-action="forget-receipts"
          title="仅清除记录，保留磁盘文件"
          onClick={actions.clear}
        >
          <Trash2 />
          清空记录
        </button>
      </aside>
      <Details
        key={selected.path + selected.at}
        entry={selected}
        actions={actions}
        volume={volume}
        open={open}
      />
    </div>
  );
}
