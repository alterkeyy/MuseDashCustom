import { useEffect, useRef, useState } from "react";
import { AlertCircle, ArrowRight, FileMusic, Scissors } from "lucide-react";
import { basename, clock, defaults, type Options, type Probe } from "./model";
import { TrialAudio } from "./TrialAudio";
import { Numeric } from "./Numeric";
import { importPlan } from "./importPlan";
import "./ImportForm.css";

export type InputAudio = {
  volume: number;
  listen: (path: string, options: Options) => Promise<ArrayBuffer | undefined>;
};

export function ImportForm({
  inputAudio,
  path,
  info,
  issue,
  initial = defaults,
  batch = false,
  submit,
  close,
}: {
  inputAudio: InputAudio;
  path: string;
  info: Probe;
  issue?: string;
  initial?: Options;
  batch?: boolean;
  submit: (options: Options) => void;
  close: () => void;
}) {
  const [options, set] = useState(initial);
  const [previewId, resetPreview] = useState(0);
  const stream = info.track_info?.[options.track - 1];
  const {
    begin,
    canListen,
    clip,
    tooShort,
    tooLong,
    error: invalid,
  } = importPlan(options, info.duration, stream);
  const unavailable =
    !!info.tracks?.length && options.track > info.tracks.length;
  const missing = info.tracks?.length === 0;
  const error = missing
    ? "文件中没有音轨，请改选带声音的媒体。"
    : unavailable
      ? "原音轨已不可用，请重新选择。"
      : invalid;
  const warning = useRef<HTMLDivElement>(null);
  const setFields = (patch: Partial<Options>) =>
    set((current) => ({ ...current, ...patch }));
  const title = basename(path);
  const tracks = info.tracks ?? [];
  const meta = [
    tracks.length <= 1 ? info.title : "",
    stream?.artist ?? info.artist,
    stream?.duration
      ? "音轨约 " + clock(stream.duration, false)
      : info.duration
        ? "文件约 " + clock(info.duration, false)
        : "",
    tracks.length ? tracks.length + " 条音轨" : "",
  ].filter(Boolean);
  const stem = options.stem !== "mix";
  useEffect(() => {
    if (issue) warning.current?.scrollIntoView({ block: "nearest" });
  }, [issue]);
  return (
    <>
      <div className="import-fields">
        <div className="file-info">
          <FileMusic aria-hidden />
          <div>
            <strong title={title}>{title}</strong>
            <p>{meta.join(" · ") || "本地媒体文件"}</p>
          </div>
        </div>
        {issue && (
          <div ref={warning} className="import-problem" role="alert">
            <AlertCircle aria-hidden />
            <div>
              <strong>导入未完成，可调整设置后重试</strong>
              <p>{issue}</p>
            </div>
          </div>
        )}
        {tracks.length ? (
          <label>
            音轨
            <select
              data-focus
              aria-label="导入音轨"
              value={options.track}
              onChange={(e) => setFields({ track: +e.target.value })}
            >
              {unavailable && (
                <option value={options.track} disabled>
                  第 {options.track} 轨已不存在
                </option>
              )}
              {tracks.map((name, i) => (
                <option value={i + 1} key={i}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : missing ? null : (
          <>
            <Numeric
              strict
              name="音轨编号"
              value={options.track}
              min={1}
              max={65535}
              onChange={(track) => setFields({ track })}
            />
            <p>无法读取音轨清单，可填写编号或在工具中检查 ffprobe。</p>
          </>
        )}
        <div className="pair">
          <Numeric
            strict
            name="从文件第几秒开始"
            value={options.start}
            min={0}
            max={1e12 - 1}
            step={0.1}
            onChange={(start) => setFields({ start })}
          />
          <Numeric
            strict
            name="长度 · 秒，0 到结尾"
            value={options.length}
            min={0}
            max={1200}
            step={0.1}
            onChange={(length) => setFields({ length })}
          />
        </div>
        <div
          className="clip-hint"
          aria-live="polite"
          data-warn={tooShort || tooLong}
        >
          {error ? null : tooLong ? (
            <>
              <span>所选片段可能超过 20 分钟</span>
              <button
                className="text"
                onClick={() => setFields({ length: 1200 })}
              >
                <Scissors />
                截取 20 分钟
              </button>
            </>
          ) : tooShort ? (
            <span>剩余音频可能不足 3 秒，请核对起点。</span>
          ) : clip !== null ? (
            <span>
              {begin > options.start && "从音轨起点开始 · "}预计导入{" "}
              {clock(begin)} – {clock(begin + clip)}
            </span>
          ) : (
            <span>原曲导入时长为 3 秒至 20 分钟</span>
          )}
        </div>
        {!missing && (
          <div className="input-listen">
            <TrialAudio
              key={[
                previewId,
                path,
                options.track,
                options.start,
                options.length,
              ].join("/")}
              name="所选音轨"
              first={null}
              disabled={unavailable || !canListen}
              length={clip && clip > 0 ? Math.min(clip, 8) : 8}
              volume={inputAudio.volume}
              load={() => inputAudio.listen(path, options)}
            />
            <p>
              {inputAudio.volume === 0 && "主音量已静音。"}
              试听原声最多 8 秒，不启动分轨。
            </p>
          </div>
        )}
        <div className="pair">
          {batch ? (
            <div className="batch-local">
              <strong>原曲 · 本地分析</strong>
              <p>只改当前曲目，不启用分轨。</p>
            </div>
          ) : (
            <label>
              分析音源
              <select
                value={options.stem}
                aria-label="分析音源"
                onChange={(e) =>
                  setFields({
                    stem: e.target.value,
                    manual_bpm: 0,
                    device: e.target.value === "mix" ? "auto" : options.device,
                  })
                }
              >
                <option value="mix">原曲 · 本地分析</option>
                <option value="drums">Demucs · 鼓组</option>
                <option value="bass">Demucs · 贝斯</option>
                <option value="vocals">Demucs · 人声</option>
                <option value="other">Demucs · 其他</option>
              </select>
            </label>
          )}
          {stem ? (
            <label>
              分轨设备
              <select
                aria-label="分轨设备"
                value={options.device}
                onChange={(e) => setFields({ device: e.target.value })}
              >
                <option value="auto">自动选择</option>
                <option value="cpu">CPU</option>
                <option value="cuda">CUDA</option>
              </select>
            </label>
          ) : (
            <Numeric
              strict
              name="手动 BPM · 0 自动"
              value={options.manual_bpm}
              min={0}
              max={300}
              step={0.1}
              onChange={(manual_bpm) => setFields({ manual_bpm })}
            />
          )}
        </div>
        {error && (
          <p className="option-error" role="alert">
            {error}
          </p>
        )}
        {stem ? (
          <p>
            需另装 Demucs 和 htdemucs
            模型。首次分轨可能下载权重，仅用于提取节拍。导出仍使用完整混音。
          </p>
        ) : (
          <p>
            原曲节拍较弱时可指定 40–300
            BPM，按固定节拍铺谱。静音轨道请改选其他音轨。
          </p>
        )}
      </div>
      <footer>
        <button onClick={close}>{batch ? "返回列表" : "取消"}</button>
        <button
          className="primary"
          disabled={!!error}
          data-action="import"
          onClick={() => {
            resetPreview((n) => n + 1);
            submit(options);
          }}
        >
          {batch ? "仅重试本曲" : issue ? "重新导入" : "分析并制谱"}
          <ArrowRight />
        </button>
      </footer>
    </>
  );
}
