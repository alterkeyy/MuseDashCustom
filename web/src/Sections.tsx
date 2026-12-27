import { useState } from "react";
import { AudioLines, TriangleAlert, MapPin } from "lucide-react";
import { clock, type SongSection } from "./model";
import "./Sections.css";

const roles: Record<string, string> = {
  intro: "前奏",
  verse: "主段",
  chorus: "反复段",
  peak: "高能段",
  break: "间奏",
  outro: "尾奏",
  rest: "留白",
};
const uncertain = (s: SongSection) => s.confidence < 55 && s.anchor !== null;

export function Sections({
  rows,
  select,
  marker,
}: {
  rows: SongSection[];
  select: (a: number, b: number) => void;
  marker: number | null;
}) {
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(0);
  const visible = rows.filter(
    (s) =>
      filter === "all" || (filter === "weak" ? uncertain(s) : s.occurrence > 0),
  );
  const pages = Math.max(1, Math.ceil(visible.length / 5)),
    index = Math.min(page, pages - 1);
  if (!rows.length) return null;
  return (
    <section className="song-sections">
      <h2>
        <AudioLines />
        段落建议<span className="muted">{rows.length} 段</span>
      </h2>
      <div className="section-wave" aria-hidden>
        {rows.map((s) => (
          <i
            key={s.a}
            data-weak={uncertain(s)}
            data-active={marker === s.a}
            style={{ height: Math.max(5, s.energy) + "%" }}
          />
        ))}
      </div>
      <select
        aria-label="筛选段落"
        value={filter}
        onChange={(e) => {
          setFilter(e.target.value);
          setPage(0);
        }}
      >
        <option value="all">全部段落</option>
        <option value="weak">
          节拍待校对 · {rows.filter(uncertain).length}
        </option>
        <option value="repeat">
          重复乐句 · {rows.filter((s) => s.occurrence > 0).length}
        </option>
      </select>
      <div className="sections-list">
        {visible.slice(index * 5, index * 5 + 5).map((s) => (
          <button
            key={s.a}
            type="button"
            aria-pressed={marker === s.a}
            data-section={s.a}
            title={
              clock(s.a / 1000) + " – " + clock(s.b / 1000) + " · 选为 A/B"
            }
            onClick={() => select(s.a, s.b)}
          >
            <time>{clock(s.a / 1000, false)}</time>
            <span>
              {roles[s.role]}
              {s.occurrence > 0 ? " · 同 " + s.motif : ""}
            </span>
            <small data-weak={uncertain(s)}>
              {uncertain(s) ? (
                <TriangleAlert aria-label="节拍待校对" />
              ) : (
                <MapPin />
              )}
              {s.anchor == null ? "—" : s.confidence + "%"}
            </small>
          </button>
        ))}
      </div>
      {pages > 1 && (
        <div className="actions">
          <button disabled={index === 0} onClick={() => setPage(index - 1)}>
            上一页
          </button>
          <span>
            {index + 1} / {pages}
          </span>
          <button
            disabled={index + 1 === pages}
            onClick={() => setPage(index + 1)}
          >
            下一页
          </button>
        </div>
      )}
      <p>
        {visible.length
          ? "点击选为 A/B。每八拍按起音估计段落，百分比表示半拍网格的一致程度。橙色片段建议试听校准。"
          : "当前没有符合条件的片段。"}
      </p>
    </section>
  );
}
