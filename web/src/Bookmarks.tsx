import { useLayoutEffect, useRef, useState } from "react";
import {
  Bookmark,
  Check,
  Pencil,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { HintButton } from "./HintButton";
import { clock, type Markers } from "./model";

type Entry = Markers["bookmarks"][number];

export function Bookmarks({
  entries,
  currentMs,
  seek,
  save,
}: {
  entries: Entry[];
  currentMs: () => number;
  seek: (seconds: number) => void;
  save: (entries: Entry[]) => void;
}) {
  const [name, setName] = useState("");
  const [rename, edit] = useState<Entry | null>(null);
  const [deleted, remember] = useState<Entry | null>(null);
  const panel = useRef<HTMLElement>(null);
  const reveal = useRef<number | null>(null);

  function scroll(ms: number) {
    panel.current
      ?.querySelector('[data-bookmark="' + ms + '"]')
      ?.scrollIntoView({ block: "nearest" });
  }
  useLayoutEffect(() => {
    if (reveal.current !== null) {
      scroll(reveal.current);
      reveal.current = null;
    }
  }, [entries]);

  function insert([ms, label]: Entry) {
    if (entries.some(([at]) => at === ms)) {
      scroll(ms);
      toast.info("此处已有书签，可点击铅笔改名");
      return false;
    }
    if (entries.length >= 256) {
      toast.error("最多添加 256 个书签");
      return false;
    }
    reveal.current = ms;
    save([...entries, [ms, label] as Entry].sort(([a], [b]) => a - b));
    return true;
  }
  function add() {
    if (insert([currentMs(), name.trim() || "标记 " + (entries.length + 1)]))
      setName("");
  }
  function commit() {
    if (!rename || !rename[1].trim()) return;
    const [ms, value] = rename;
    save(entries.map(([at, n]) => [at, at === ms ? value.trim() : n]));
    edit(null);
  }
  return (
    <section ref={panel}>
      <h2>
        <Bookmark />
        时间书签<span className="muted">{entries.length} / 256</span>
      </h2>
      <div className="actions">
        <input
          aria-label="书签名"
          placeholder="如副歌、间奏"
          value={name}
          maxLength={48}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.nativeEvent.isComposing) add();
          }}
        />
        <button onClick={add}>
          <Plus />
          添加
        </button>
      </div>
      {deleted && (
        <div className="restore-bookmark">
          <span>已删除 {clock(deleted[0] / 1000)}</span>
          <button
            type="button"
            className="text"
            aria-label="撤销删除书签"
            onClick={() => {
              if (insert(deleted)) remember(null);
            }}
          >
            <RotateCcw />
            撤销
          </button>
        </div>
      )}
      {entries.map(([ms, label]) => (
        <div
          className="mark"
          key={ms}
          data-bookmark={ms}
          role="group"
          aria-label={clock(ms / 1000) + " " + label}
        >
          {rename?.[0] === ms ? (
            <>
              <input
                aria-label="书签新名称"
                value={rename[1]}
                maxLength={48}
                autoFocus
                onChange={(e) => edit([ms, e.target.value])}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return;
                  if (e.key === "Enter") commit();
                  if (e.key === "Escape") edit(null);
                }}
              />
              <HintButton
                aria-label="确认改名"
                shortcut="Enter"
                className="icon"
                disabled={!rename[1].trim()}
                onClick={commit}
              >
                <Check />
              </HintButton>
              <HintButton
                aria-label="取消改名"
                shortcut="Esc"
                className="icon"
                onClick={() => edit(null)}
              >
                <X />
              </HintButton>
            </>
          ) : (
            <>
              <button
                className="text bookmark-jump"
                onClick={() => seek(ms / 1000)}
              >
                <time>{clock(ms / 1000)}</time>
                <span>{label}</span>
              </button>
              <HintButton
                className="icon"
                aria-label="重命名书签"
                onClick={() => edit([ms, label])}
              >
                <Pencil />
              </HintButton>
              <HintButton
                className="icon"
                aria-label="删除书签"
                onClick={() => {
                  remember([ms, label]);
                  save(entries.filter(([at]) => at !== ms));
                }}
              >
                <Trash2 />
              </HintButton>
            </>
          )}
        </div>
      ))}
    </section>
  );
}
