import * as Tabs from "@radix-ui/react-tabs";
import {
  Bookmark,
  Check,
  ImagePlus,
  Music2,
  Play,
  RotateCcw,
  Repeat2,
  Sparkles,
  Trash2,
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
  grid: () => void;
  section: (op: string) => void;
  clipboard: boolean;
  shift: (offset: number) => void;
};
export function Numeric({
  name,
  value,
  min,
  max,
  onChange,
  step = 1,
}: {
  name: string;
  value: number;
  min: number;
  max: number;
  onChange: (n: number) => void;
  step?: number;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const normalize = (v: number) =>
    bound(step === 1 ? Math.round(v) : Math.round(v * 1000) / 1000, min, max);
  return (
    <label>
      {name}
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={draft ?? value}
        onChange={(e) => {
          setDraft(e.target.value);
          if (Number.isFinite(e.target.valueAsNumber))
            onChange(normalize(e.target.valueAsNumber));
        }}
        onBlur={(e) => {
          if (Number.isFinite(e.target.valueAsNumber))
            onChange(normalize(e.target.valueAsNumber));
          setDraft(null);
        }}
      />
    </label>
  );
}
const styles: Record<string, string> = {
  phrases: "乐句编排",
  balanced: "均衡",
  mirror: "镜像",
  alternate: "上下交替",
  treble: "高频优先",
  bass: "低频优先",
};
const features: Record<string, string> = {
  holds: "延音长按",
  cross: "跨轨点按",
  doubles: "双押",
  mash: "密集连打",
  gears: "地面齿轮",
  items: "爱心与音符",
  variants: "幽灵与变体",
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
  grid,
  section,
  clipboard,
  shift,
}: Props) {
  const cfg = song.settings,
    m = song.markers;
  const [label, setLabel] = useState("");
  const [target, setTarget] = useState(0);
  const taps = useRef<number[]>([]);
  const [tapped, tapLabel] = useState(0);
  const rangeReady = m.a !== null && m.b !== null;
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
  function mark(which: "a" | "b") {
    const next = { ...m, [which]: Math.floor(time() * 1000) };
    if (next.a !== null && next.b !== null && next.b - next.a < 250) {
      toast.error("B 点需晚于 A 点至少 0.25 秒");
      return;
    }
    markers(next);
  }
  function bookmark() {
    const stamps = new Map(m.bookmarks);
    stamps.set(
      Math.floor(time() * 1000),
      label.trim() || "标记 " + (stamps.size + 1),
    );
    if (stamps.size > 256) {
      toast.error("最多添加 256 个书签");
      return;
    }
    markers({
      ...m,
      bookmarks: [...stamps.entries()].sort(([a], [b]) => a - b),
    });
    setLabel("");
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
            {num("增益 · dB", "gain", -24, 12, 0.5)}
            {num("淡入淡出 · 秒", "fade", 0, 10, 0.1)}
          </div>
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
          <button className="wide" onClick={preview}>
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
              {styles[cfg.style]} · {cfg.density}%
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
          <label>
            密度 · {cfg.density}%
            <input
              type="range"
              min={40}
              max={180}
              value={cfg.density}
              onChange={(e) => patch({ density: +e.target.value }, true)}
            />
          </label>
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
            长按由持续音触发，组合玩法还取决于难度和节奏间距。重新生成会替换三档谱面，可撤销。
          </p>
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
        <section>
          <h2>
            <Bookmark />
            时间书签
          </h2>
          <div className="actions">
            <input
              aria-label="书签名"
              placeholder="如副歌、间奏"
              value={label}
              maxLength={48}
              onChange={(e) => setLabel(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.nativeEvent.isComposing) bookmark();
              }}
            />
            <button onClick={bookmark}>
              <Check />
              添加
            </button>
          </div>
          {m.bookmarks.map(([ms, name]) => (
            <div className="mark" key={ms}>
              <button className="text" onClick={() => seek(ms / 1000)}>
                {clock(ms / 1000)} · {name}
              </button>
              <button
                className="icon"
                aria-label="删除书签"
                onClick={() =>
                  markers({
                    ...m,
                    bookmarks: m.bookmarks.filter(([t]) => t !== ms),
                  })
                }
              >
                <Trash2 />
              </button>
            </div>
          ))}
        </section>
      </Tabs.Content>
    </Tabs.Root>
  );
}
