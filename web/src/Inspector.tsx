import { useAppearance } from "./Appearance";
import { Numeric } from "./Numeric";
import type { Target } from "./Variation";
import { styles, features } from "./recipe";
import { DensityControls } from "./DensityControls";
import { Protections } from "./Protections";
import { Sections } from "./Sections";
import { Bookmarks } from "./Bookmarks";
import * as Tabs from "@radix-ui/react-tabs";
import {
  GitCompareArrows,
  Keyboard,
  ImagePlus,
  ChartNoAxesColumn,
  LockKeyhole,
  Magnet,
  Music2,
  Play,
  RotateCcw,
  Repeat2,
  Sparkles,
  Wind,
} from "lucide-react";
import { useState, useRef } from "react";
import { toast } from "sonner";
import {
  bound,
  clock,
  rpc,
  levels,
  type Markers,
  type Settings,
  type Song,
} from "./model";

type Props = {
  openRegion: (kind: "record" | "align" | "practice") => void;
  tryChart: (target: Target) => void;
  level: number;
  selectRegion: (a: number, b: number) => void;
  unprotect: (index: number) => void;
  tab: string;
  onTab: (tab: string) => void;
  song: Song;
  patch: (change: Partial<Settings>, generation?: boolean) => void;
  cover: (mode: string) => void;
  regen: () => void;
  looping: boolean;
  toggleLoop: () => void;
  canRestore: boolean;
  reset: () => void;
  time: () => number;
  seek: (t: number) => void;
  markers: (m: Markers) => void;
  preview: () => void;
  loudness: () => void;
  grid: () => void;
  section: (op: string) => void;
  clipboard: boolean;
  shift: (offset: number) => void;
};
function Offset({
  value,
  apply,
}: {
  value: number;
  apply: (n: number) => void;
}) {
  const [next, setNext] = useState(value);
  return (
    <>
      <Numeric
        name="偏移 · 毫秒"
        min={-5000}
        max={5000}
        value={next}
        onChange={setNext}
      />
      <div className="actions">
        <button
          aria-label="整体提前"
          disabled={value <= -5000}
          onClick={() => apply(Math.max(-5000, value - 10))}
        >
          −10 ms
        </button>
        <button disabled={value === next} onClick={() => apply(next)}>
          平移三档
        </button>
        <button
          aria-label="整体延后"
          disabled={value >= 5000}
          onClick={() => apply(Math.min(5000, value + 10))}
        >
          +10 ms
        </button>
      </div>
    </>
  );
}
const modes = ["歌曲", "音频", "制谱", "定位"];
export function Inspector({
  openRegion,
  tryChart,
  level,
  selectRegion,
  unprotect,
  tab,
  onTab,
  song,
  patch,
  cover,
  regen,
  canRestore,
  looping,
  toggleLoop,
  reset,
  time,
  seek,
  markers,
  preview,
  loudness,
  grid,
  section,
  clipboard,
  shift,
}: Props) {
  const { keys } = useAppearance();
  const cfg = song.settings,
    m = song.markers;
  const [target, setTarget] = useState(0);
  const taps = useRef<number[]>([]);
  const [tapped, tapLabel] = useState(0);
  const rangeReady = m.a !== null && m.b !== null;
  const spans = song.protected_ranges?.[level] ?? [];
  const covered =
    rangeReady && spans.some(([from, to]) => from <= m.a! && to >= m.b!);
  const protections = Object.values(song.protected_ranges ?? {}).reduce(
    (sum, ranges) => sum + ranges.length,
    0,
  );
  async function tap() {
    const now = performance.now() / 1000;
    if (now - (taps.current.at(-1) ?? 0) > 1.55) taps.current = [];
    taps.current = [...taps.current, now].slice(-9);
    tapLabel(taps.current.length);
    try {
      const bpm = await rpc<number | null>({ type: "tap", taps: taps.current });
      if (bpm !== null && bpm !== cfg.bpm) patch({ bpm }, true);
    } catch (error) {
      toast.error(String(error));
    }
  }
  const input = (
    name: string,
    key: "title" | "author" | "designer" | "romanized" | "keywords",
    hint = "",
  ) => (
    <label>
      {name}
      <input
        value={cfg[key]}
        maxLength={150}
        placeholder={hint}
        onChange={(e) => patch({ [key]: e.target.value })}
      />
    </label>
  );
  const num = (
    name: string,
    key: keyof Settings,
    min: number,
    max: number,
    step = 1,
    generate = false,
  ) => (
    <Numeric
      name={name}
      value={Number(cfg[key])}
      min={min}
      max={max}
      step={step}
      onChange={(v) => {
        if (v !== cfg[key]) patch({ [key]: v }, generate);
      }}
    />
  );
  const currentMs = () => Math.floor(bound(time(), 0, song.duration) * 1000);
  function mark(which: "a" | "b") {
    const next = { ...m, [which]: currentMs() };
    if (next.a !== null && next.b !== null && next.b - next.a < 250) {
      toast.error("B 点需晚于 A 点至少 0.25 秒");
      return;
    }
    markers(next);
  }
  return (
    <Tabs.Root value={tab} onValueChange={onTab} className="inspector">
      <Tabs.List className="tabbar" aria-label="设置页">
        {modes.map((mode) => (
          <Tabs.Trigger key={mode} value={mode}>
            {mode}
            {mode === "制谱" && cfg.unapplied && <span className="dot" />}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      <Tabs.Content value="歌曲">
        <section>
          <h2>
            <Music2 /> 曲目信息
          </h2>
          {input("曲名", "title", "输入歌曲名称")}
          <div className="pair">
            {input("艺术家", "author", "Unknown")}
            {input("谱师", "designer")}
          </div>
          <label>
            游戏场景
            <select
              value={cfg.scene}
              onChange={(e) => patch({ scene: e.target.value })}
            >
              {[1, 2, 3, 4, 5].map((i) => (
                <option key={i} value={"scene_0" + i}>
                  场景 0{i}　·　scene_0{i}
                </option>
              ))}
            </select>
          </label>
          <details>
            <summary>搜索与别名</summary>
            {input("罗马音", "romanized")}
            {input("搜索标签", "keywords", "多个标签用逗号分隔")}
          </details>
        </section>
        <section>
          <h2>
            导出难度<span className="muted">星级 1–12</span>
          </h2>
          {song.album_levels && song.album_levels.length < 3 && (
            <p className="album-origin">
              <Sparkles aria-hidden />
              <span>
                原包收录{song.album_levels.map((i) => levels[i - 1]).join("、")}
                档。其余难度在打开时自动补编，勾选后才会导出。
              </span>
            </p>
          )}
          {levels.map((name, i) => (
            <div className="difficulty" key={name}>
              <label className="tick">
                <input
                  type="checkbox"
                  checked={cfg.levels.includes(i + 1)}
                  onChange={(e) =>
                    patch({
                      levels: e.target.checked
                        ? [...cfg.levels, i + 1].sort()
                        : cfg.levels.filter((n) => n !== i + 1),
                    })
                  }
                />
                {name}
              </label>
              <div className="stars" aria-hidden>
                {Array.from({ length: 12 }, (_, k) => (
                  <i key={k} className={k < cfg.stars[i] ? "lit" : ""} />
                ))}
              </div>
              <select
                aria-label={name + "星级"}
                value={cfg.stars[i]}
                onChange={(e) =>
                  patch({
                    stars: cfg.stars.map((s, j) =>
                      j === i ? +e.target.value : s,
                    ),
                  })
                }
              >
                {Array.from({ length: 12 }, (_, j) => (
                  <option key={j}>{j + 1}</option>
                ))}
              </select>
            </div>
          ))}
        </section>
        <section>
          <h2>
            曲绘<span className="muted">512 × 512</span>
          </h2>
          <div className="actions">
            <button onClick={() => cover("file")}>
              <ImagePlus />
              更换图片
            </button>
            <button onClick={() => cover("wave")}>
              <Wind />
              波形封面
            </button>
          </div>
          {song.attached && (
            <button onClick={() => cover("tag")}>读取媒体内嵌封面</button>
          )}
        </section>
      </Tabs.Content>
      <Tabs.Content value="音频">
        <section>
          <h2>导出区间</h2>
          <div className="pair">
            {num("开始秒数", "start", 0, song.duration, 0.01)}
            {num("结束秒数", "end", 0, song.duration, 0.01)}
          </div>
          <div className="actions">
            <button onClick={() => patch({ start: +time().toFixed(3) })}>
              光标设为开始
            </button>
            <button onClick={() => patch({ end: +time().toFixed(3) })}>
              光标设为结束
            </button>
          </div>
          <p>结束填 0 表示曲末。至少保留 3 秒，跨边界的长按会整组移除。</p>
          <div className="pair">
            {num("增益 · dB", "gain", -24, 12, 0.1)}
            {num("淡入淡出 · 秒", "fade", 0, 10, 0.1)}
          </div>
          <button data-action="loudness" className="wide" onClick={loudness}>
            <ChartNoAxesColumn />
            响度检查与增益建议
          </button>
        </section>
        <section>
          <h2>选曲试听</h2>
          <div className="pair">
            {num("起点 · 秒", "preview", -1, 1200, 0.1)}
            {num("时长 · 秒", "length", 1, 60, 0.5)}
          </div>
          <p>
            起点相对裁剪后的开头，填 -1 自动选段。主播放条始终播放完整原曲。
          </p>
          <button className="wide" data-action="preview-mix" onClick={preview}>
            <Play />
            试听导出效果
          </button>
          <button
            className="text"
            onClick={() =>
              patch({
                start: 0,
                end: 0,
                gain: 0,
                fade: 0,
                preview: -1,
                length: 20,
              })
            }
          >
            <RotateCcw />
            还原音频设置
          </button>
        </section>
      </Tabs.Content>
      <Tabs.Content value="制谱">
        <div className="recipe-state" data-pending={cfg.unapplied}>
          <span role="status">
            {cfg.unapplied ? (canRestore ? "待应用" : "旧草稿") : "当前编排"}
          </span>
          {cfg.unapplied ? (
            <button
              className="text"
              data-action="restore"
              onClick={reset}
              title={
                canRestore
                  ? "保留手改音符、校准与曲目信息"
                  : "恢复文件中保存的参数并保留谱面，可撤销"
              }
            >
              <RotateCcw />
              {canRestore ? "还原制谱参数" : "沿用旧谱与已存参数"}
            </button>
          ) : (
            <span>
              {styles[cfg.style]} ·{" "}
              {cfg.level_density?.join("/") ?? cfg.density}%
            </span>
          )}
        </div>
        {cfg.unapplied && !canRestore && (
          <p className="recipe-detail">
            旧草稿没有记录原参数。可重新生成，或保留手改谱面并使用文件里保存的参数。沿用后请校对拍点。
          </p>
        )}
        <section>
          <h2>节拍与落点</h2>
          <button type="button" onClick={tap}>
            跟拍敲击 · {tapped > 0 ? "已记录 " + tapped + " 次" : "至少 4 次"}
          </button>
          <div className="pair">
            {num("速度 · BPM", "bpm", 40, 300, 0.1, true)}
            <Offset key={cfg.offset} value={cfg.offset} apply={shift} />
          </div>
          <label>
            铺拍依据
            <select
              value={cfg.pulse}
              onChange={(e) => patch({ pulse: +e.target.value }, true)}
            >
              <option value="0">自动分析 · {song.events} 个候选</option>
              {[1, 2, 4].map((n) => (
                <option key={n} value={n}>
                  手动 · 每拍 {n} 个候选
                </option>
              ))}
            </select>
          </label>
          {cfg.pulse !== 0 ? (
            <>
              {num("首拍 · 秒", "first", 0, song.duration, 0.01, true)}
              <button
                onClick={() => patch({ first: +time().toFixed(3) }, true)}
              >
                将播放位置设为首拍
              </button>
            </>
          ) : (
            <>
              <label className="tick">
                <input
                  type="checkbox"
                  checked={cfg.variable}
                  onChange={(e) => patch({ variable: e.target.checked })}
                />
                按段变速
              </label>
              {cfg.variable && <button onClick={grid}>编辑本难度变速表</button>}
            </>
          )}
        </section>
        <section>
          <h2>编排风格</h2>
          <select
            aria-label="编排风格"
            value={cfg.style}
            onChange={(e) => patch({ style: e.target.value }, true)}
          >
            {Object.entries(styles).map(([v, l]) => (
              <option key={v} value={v}>
                {l}
              </option>
            ))}
          </select>
          <DensityControls
            settings={cfg}
            change={(fields) => patch(fields, true)}
          />
          <div className="pair checks">
            {Object.entries(features).map(([key, title]) => (
              <label className="tick" key={key}>
                <input
                  type="checkbox"
                  checked={cfg.features.includes(key)}
                  onChange={(e) =>
                    patch(
                      {
                        special: false,
                        features: e.target.checked
                          ? [...cfg.features, key]
                          : cfg.features.filter((f) => f !== key),
                      },
                      true,
                    )
                  }
                />
                {title}
              </label>
            ))}
          </div>
          <p>
            长按由持续音触发，组合玩法取决于难度和间距。重新生成替换三档谱面，可撤销。
            {protections > 0 && (
              <span className="protection-note">
                <LockKeyhole />
                将保留 {protections} 个保护区内的手改内容
              </span>
            )}
          </p>
          <button
            type="button"
            data-action="level-trial"
            className="wide"
            disabled={cfg.unapplied}
            title={
              cfg.unapplied
                ? "请先应用或还原待处理的参数"
                : "只试编当前难度，预览后再决定是否替换"
            }
            onClick={() => tryChart({ kind: "level" })}
          >
            <GitCompareArrows />
            试编{levels[level - 1]}档
          </button>
          <button className="primary wide" onClick={regen}>
            <Sparkles />
            重新生成三档
          </button>
        </section>
      </Tabs.Content>
      <Tabs.Content value="定位">
        <section>
          <h2>跳转</h2>
          <div className="actions">
            <Numeric
              name="秒数"
              min={0}
              max={song.duration}
              step={0.01}
              value={target}
              onChange={setTarget}
            />
            <button onClick={() => seek(target)}>定位</button>
          </div>
        </section>
        <section>
          <h2>区间循环</h2>
          <div className="actions">
            {(["a", "b"] as const).map((k) => (
              <button key={k} onClick={() => mark(k)}>
                {k.toUpperCase()} ·{" "}
                {m[k] === null ? "设为当前" : clock(m[k] / 1000)}
              </button>
            ))}
          </div>
          <div className="range-tools">
            <button
              disabled={!rangeReady}
              aria-pressed={looping && rangeReady}
              className="loop-toggle"
              onClick={toggleLoop}
              aria-keyshortcuts="L"
              aria-label="区间循环"
            >
              <Repeat2 /> {rangeReady && looping ? "循环中" : "循环"}
            </button>
            <button
              className="text"
              disabled={m.a === null && m.b === null}
              onClick={() => markers({ ...m, a: null, b: null })}
            >
              <RotateCcw /> 清除标记
            </button>
          </div>
          <p>
            {rangeReady
              ? "选中 " +
                ((m.b! - m.a!) / 1000).toFixed(3) +
                " 秒。按 L " +
                (looping ? "暂停" : "恢复") +
                "循环，保留区间。"
              : "分别设置 A、B 点，至少间隔 0.25 秒。两点设好后播放会自动循环。"}
          </p>
          <div className="regional-choices">
            <button
              type="button"
              className="record-region"
              data-action="record-region"
              disabled={!rangeReady || covered || cfg.unapplied}
              title={
                !rangeReady
                  ? "按住 Shift 在时间尺上拖选一段"
                  : covered
                    ? "该选区已受保护"
                    : cfg.unapplied
                      ? "请先处理待应用的制谱参数"
                      : "随原曲按 " +
                        keys[0] +
                        " 和 " +
                        keys[1] +
                        "，试听后再应用"
              }
              onClick={() => openRegion("record")}
            >
              <Keyboard />
              选区跟拍 <kbd>{keys[0]}</kbd>
              <kbd>{keys[1]}</kbd>
            </button>
            <button
              type="button"
              data-action="align-region"
              disabled={!rangeReady || covered || cfg.unapplied}
              title={
                !rangeReady
                  ? "请先选择 A/B 区间"
                  : covered
                    ? "该区间已受保护"
                    : cfg.unapplied
                      ? "请先处理待应用的制谱参数"
                      : "平移和吸附当前难度的选区，保留音符数量"
              }
              onClick={() => openRegion("align")}
            >
              <Magnet />
              节拍校准
            </button>
          </div>
          <button
            type="button"
            className="wide"
            data-action="practice-region"
            disabled={!rangeReady || cfg.unapplied}
            onClick={() => openRegion("practice")}
            title="重复当前难度的 A/B 片段，可调整速度和休息时间"
          >
            <Repeat2 />
            导出练习谱
          </button>
          <div className="section-tools">
            <button
              type="button"
              data-action="region-trial"
              disabled={!rangeReady || cfg.unapplied || covered}
              title={
                covered
                  ? "该区间已受保护"
                  : cfg.unapplied
                    ? "请先应用或还原待处理的参数"
                    : "只重做 A/B 之间，保留其余音符"
              }
              onClick={() => {
                if (rangeReady) tryChart({ kind: "region", a: m.a!, b: m.b! });
              }}
            >
              <GitCompareArrows />
              试编选区
            </button>
            <button
              disabled={!rangeReady || covered}
              data-action="protect"
              onClick={() => section("protect")}
            >
              <LockKeyhole />
              {covered ? "已保护" : "保护选区"}
            </button>
          </div>
          <div className="pair">
            <button disabled={!rangeReady} onClick={() => section("copy")}>
              复制区间
            </button>
            <button disabled={!clipboard} onClick={() => section("paste")}>
              粘贴到光标
            </button>
            <button disabled={!rangeReady} onClick={() => section("mirror")}>
              上下镜像
            </button>
            <button disabled={!rangeReady} onClick={() => section("remove")}>
              删除区间
            </button>
          </div>
          <p>可切换难度再粘贴。区间不能截断长按或连打，冲突时保留已有音符。</p>
        </section>
        <Sections rows={song.sections} select={selectRegion} marker={m.a} />
        <Protections
          level={level}
          spans={spans}
          duration={song.duration}
          open={selectRegion}
          remove={unprotect}
        />
        <Bookmarks
          entries={m.bookmarks}
          currentMs={currentMs}
          seek={seek}
          save={(bookmarks) => markers({ ...m, bookmarks })}
        />
      </Tabs.Content>
    </Tabs.Root>
  );
}
