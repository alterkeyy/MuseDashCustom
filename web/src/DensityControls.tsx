import { levels, type Settings } from "./model";
import { useRef } from "react";

type Densities = NonNullable<Settings["level_density"]>;
const presets: { name: string; values: Densities }[] = [
  { name: "舒缓", values: [60, 80, 100] },
  { name: "循序", values: [80, 100, 120] },
  { name: "进阶", values: [120, 140, 180] },
];

export function DensityControls({
  settings,
  change,
}: {
  settings: Settings;
  change: (fields: Partial<Settings>) => void;
}) {
  const { density, level_density: individual } = settings;
  const recent = useRef<Densities | null>(null);
  function switchMode() {
    if (individual) {
      recent.current = individual;
      change({ level_density: undefined });
    } else {
      change({ level_density: recent.current ?? [density, density, density] });
    }
  }
  return (
    <div className="density-controls" role="group" aria-label="制谱密度">
      <div className="density-mode">
        <strong>密度</strong>
        <div className="seg">
          <button
            aria-pressed={!individual}
            type="button"
            onClick={() => individual && switchMode()}
          >
            统一
          </button>
          <button
            aria-pressed={!!individual}
            type="button"
            onClick={() => !individual && switchMode()}
          >
            分档
          </button>
        </div>
      </div>
      {(individual ?? [density]).map((value, i) => {
        const name = individual ? levels[i] : "全部";
        return (
          <label
            className="density-slider"
            data-level={individual ? i + 1 : 0}
            key={name}
          >
            {name}
            <input
              type="range"
              min={40}
              max={180}
              value={value}
              aria-label={name + "密度"}
              aria-valuetext={value + "%"}
              onChange={(e) => {
                const next = e.target.valueAsNumber;
                if (individual) {
                  const copy: Densities = [...individual];
                  copy[i] = next;
                  change({ level_density: copy });
                } else {
                  recent.current = null;
                  change({ density: next });
                }
              }}
            />
            <output>{value}%</output>
          </label>
        );
      })}
      {individual ? (
        <>
          <div className="density-presets">
            {presets.map(({ name, values }) => (
              <button
                key={name}
                type="button"
                data-preset={name}
                aria-pressed={individual.every((v, i) => v === values[i])}
                onClick={() => change({ level_density: values })}
              >
                {name}
                <small>{values.join("/")}</small>
              </button>
            ))}
          </div>
          <p>
            依次为简单、困难、大师。长按和连打会占用时间，密度百分比不等于音符数量增幅。
          </p>
        </>
      ) : density >= 150 ? (
        <p>简单档也会变密。切到「分档」可单独降低简单档的密度。</p>
      ) : null}
    </div>
  );
}
