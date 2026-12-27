import { useLayoutEffect, useState } from "react";
import { Check, Monitor, Moon, RotateCcw, Sun } from "lucide-react";
import { toast } from "sonner";
import { useAppearance } from "./Appearance";
import {
  defaults,
  bindings,
  keyPair,
  snapLabel,
  spans,
  subdivisions,
  themes,
  type Preferences,
} from "./preferences";
import "./PreferencesPanel.css";

const choices = {
  dark: { name: "深色", icon: Moon },
  light: { name: "浅色", icon: Sun },
  system: { name: "跟随系统", icon: Monitor },
};
export function PreferencesPanel({ close }: { close: () => void }) {
  const { preferences, show, save } = useAppearance();
  const [draft, set] = useState(preferences);
  const keys = keyPair(draft);
  function patch(fields: Partial<Preferences>) {
    const next = { ...draft, ...fields };
    set(next);
    show(next);
  }
  useLayoutEffect(() => () => show(null), [show]);
  return (
    <>
      <div className="preferences-body">
        <section>
          <h3>界面主题</h3>
          <div className="theme-choices" role="group" aria-label="界面主题">
            {themes.map((t) => {
              const { name, icon: Icon } = choices[t];
              return (
                <button
                  key={t}
                  className="theme-option"
                  data-choice={t}
                  aria-pressed={draft.theme === t}
                  onClick={() => patch({ theme: t })}
                >
                  <span className="theme-sample" aria-hidden>
                    <i />
                    <i />
                    <i />
                  </span>
                  <span>
                    <Icon />
                    {name}
                    {draft.theme === t && <Check aria-hidden />}
                  </span>
                </button>
              );
            })}
          </div>
          <label className="tick">
            <input
              type="checkbox"
              checked={draft.reduceMotion}
              onChange={(e) => patch({ reduceMotion: e.target.checked })}
            />
            减少界面动效
          </label>
          <label
            className="tick"
            title="绘制、移动、删除、镜像和粘贴时保护改动区域。已有保护可在定位页解除。"
          >
            <input
              type="checkbox"
              aria-label="自动保护手改"
              checked={draft.protectEdits}
              onChange={(e) => patch({ protectEdits: e.target.checked })}
            />
            自动保护手改音符与留白
          </label>
        </section>
        <section>
          <h3>时间轴与录入</h3>
          <div className="pair">
            <label>
              默认网格吸附
              <select
                aria-label="默认网格吸附"
                value={draft.snap}
                onChange={(e) =>
                  patch({ snap: Number(e.target.value) as Preferences["snap"] })
                }
              >
                {subdivisions.map((n) => (
                  <option key={n} value={n}>
                    {snapLabel(n)}
                  </option>
                ))}
              </select>
            </label>
            <label>
              初始视野
              <select
                aria-label="初始视野"
                value={draft.span}
                onChange={(e) =>
                  patch({ span: Number(e.target.value) as Preferences["span"] })
                }
              >
                {spans.map((n) => (
                  <option key={n} value={n}>
                    {n} 秒
                  </option>
                ))}
              </select>
            </label>
          </div>
          <div className="pair pick-keys">
            <label>
              跟拍按键
              <select
                aria-label="跟拍按键"
                value={draft.keys}
                onChange={(e) =>
                  patch({ keys: e.target.value as Preferences["keys"] })
                }
              >
                {bindings.map((pair) => (
                  <option key={pair} value={pair}>
                    {pair[0]} / {pair[1]}
                  </option>
                ))}
              </select>
            </label>
            <label className="tick">
              <input
                type="checkbox"
                aria-label="对调上下轨按键"
                checked={draft.reverse}
                onChange={(e) => patch({ reverse: e.target.checked })}
              />
              对调上下轨按键
            </label>
          </div>
          <div className="binding-result" aria-live="polite">
            <span>
              <kbd>{keys[0]}</kbd> 空中
            </span>
            <span>
              <kbd>{keys[1]}</kbd> 地面
            </span>
          </div>
        </section>
        <p>
          偏好只在本机保存，适用于当前及之后打开的工程。不会写入歌曲或谱包。
        </p>
      </div>
      <footer>
        <button
          className="text"
          data-action="reset-settings"
          onClick={() => patch(defaults)}
        >
          <RotateCcw />
          恢复默认
        </button>
        <button onClick={close}>取消</button>
        <button
          className="primary"
          data-action="save-settings"
          onClick={() => {
            const stored = save(draft);
            close();
            if (!stored) toast.info("本机偏好存储不可用，设置仅对本次会话生效");
          }}
        >
          <Check />
          保存偏好
        </button>
      </footer>
    </>
  );
}
