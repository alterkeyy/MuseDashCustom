import type { ArchiveResult } from "./archiveReport";
import { useArchiveReports } from "./useArchiveReports";
import type { PracticeReport } from "./practice";
import type { AlignedTrial } from "./AlignPanel";
import { Appearance, useAppearance } from "./Appearance";
import type { MixReport } from "./loudness";
import { useRecovery } from "./useRecovery";
import type { Take, RecordedTrial } from "./take";
import { useEffect, useRef, useState } from "react";
import { Provider as TooltipProvider } from "@radix-ui/react-tooltip";
import { HintButton } from "./HintButton";
import { createRoot } from "react-dom/client";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { getCurrentWebview } from "@tauri-apps/api/webview";
import {
  AudioLines,
  ChevronDown,
  Download,
  FolderOpen,
  HardDrive,
  FileCheck2,
  Settings2,
  Save,
  Wrench,
} from "lucide-react";
import { toast, Toaster } from "sonner";
import {
  chooseMany,
  audition as trialSound,
  practiceSound,
  inputSound,
  basename,
  bound,
  choose,
  destination,
  launchFiles,
  rpc,
  sound,
  type Grid,
  type Options,
  probeForImport,
  type Report,
  type Settings,
  type Song,
} from "./model";
import { mergeEdit, type EditResult } from "./edits";
import type { Popup } from "./Dialogs";
import { type Capacity, useTiming, overflowed } from "./useTiming";
import { DropOverlay, routeDrop, type DropAction } from "./DropOverlay";
import { Busy } from "./Busy";
import { useBatch } from "./useBatch";
import { Workspace } from "./Workspace";
import { Inspector } from "./Inspector";
import type { Choice, Trial, Target } from "./Variation";
import type { Diagnostics } from "./Diagnostics";
import "./studio.css";

import { generation, initialRecipe, pendingRecipe } from "./recipe";

import { DialogHost } from "./DialogHost";

function App() {
  const { scheme, preferences } = useAppearance();
  const [song, setSong] = useState<Song | null>(null),
    [level, setLevel] = useState(3);
  const [picking, setPicking] = useState(false);
  const [dirty, setDirty] = useState(false),
    [busy, label] = useState("");
  const [popup, show] = useState<Popup | null>(null),
    [dragging, drag] = useState<DropAction | null>(null);
  const [player] = useState(() => new Audio());
  const [tab, onTab] = useState("歌曲");
  const [revision, setRevision] = useState(0);
  const [looping, setLooping] = useState(true);
  const toggleLoop = () => setLooping((prev) => !prev);
  const [clipboard, setClipboard] = useState(false);
  const [failure, setFailure] = useState("");
  const active = useRef(false),
    baseline = useRef<Settings | null>(null),
    url = useRef("");
  const activeSong = useRef(song);
  activeSong.current = song;
  const locked = !!busy || !!popup || picking;
  // The native chooser can stay open while IPC or a delayed form update is
  // delivered. Reserve the session without showing a cancellable encoder job.
  async function pick<T>(work: () => Promise<T | null>): Promise<T | null> {
    if (active.current) return null;
    active.current = true;
    setPicking(true);
    try {
      return await work();
    } catch (e) {
      toast.error("无法打开文件对话框 · " + String(e));
      return null;
    } finally {
      active.current = false;
      setPicking(false);
    }
  }
  function stillCurrent() {
    if (activeSong.current === song) return true;
    toast.warning("选择文件时工程已变化，请检查当前内容后重试");
    return false;
  }
  const close = () => {
    if (popup?.kind === "preview") URL.revokeObjectURL(popup.url);
    show(null);
  };
  async function run(
    name: string,
    work: () => Promise<void>,
    delayMs = 0,
    onFailure?: (message: string) => void,
  ) {
    if (active.current) return false;
    active.current = true;
    // The lock starts immediately. A quick gesture does not need to blur
    // the focused control or composite an invisible full-window overlay.
    let indicatorShown = false;
    const indicate = () => {
      indicatorShown = true;
      label(name);
    };
    const timer = delayMs ? window.setTimeout(indicate, delayMs) : null;
    if (timer === null) indicate();
    try {
      await work();
      return true;
    } catch (e) {
      const message = String(e);
      if (message.endsWith("任务已取消")) toast.info("任务已取消");
      else if (onFailure) onFailure(message);
      else if (!song) setFailure(message);
      else toast.error(message, { duration: 6500 });
      return false;
    } finally {
      if (timer !== null) window.clearTimeout(timer);
      active.current = false;
      if (indicatorShown) label("");
    }
  }
  const { queue, progress } = useBatch(run, pick, show);
  const { reports, saved: rememberArchive } = useArchiveReports(
    run,
    pick,
    player,
    show,
  );
  const { view, capacity } = useTiming(song, level, !!busy);
  function limits() {
    if (capacity && overflowed(capacity)) show({ kind: "limits", capacity });
  }
  function trim(end: number, resetPreview: boolean) {
    if (!song) return;
    player.pause();
    patch(resetPreview ? { end, preview: -1 } : { end });
    close();
    toast.success("已更新导出终点，原曲和谱面保留", {
      description: "在音频页将结束秒数设为 0 可恢复至曲末。",
    });
  }
  const backup = useRecovery(song, locked, active, run);
  const recovery = backup.path;
  async function enableRecovery() {
    if (!song || active.current) return;
    const path = await pick(() =>
      destination(song.settings.title + "-recovery", "mdc"),
    );
    if (path && stillCurrent()) await backup.enable(path);
  }
  function update(fields: Partial<Song>) {
    setSong((prev) => (prev ? { ...prev, ...fields } : prev));
    setDirty(true);
  }
  function patch(fields: Partial<Settings>, pending = false) {
    const applied = baseline.current;
    setSong((prev) => {
      if (!prev) return prev;
      const next = { ...prev.settings, ...fields };
      return {
        ...prev,
        settings: pending ? pendingRecipe(next, applied) : next,
      };
    });
    setDirty(true);
  }
  function seek(time: number) {
    player.currentTime = time;
  }
  function protect(next: () => void) {
    if (active.current) return;
    if (dirty) show({ kind: "discard", next });
    else next();
  }
  async function load(path: string | null, member?: string, options?: Options) {
    if (active.current) return;
    const wasPlaying = !player.paused;
    const media = path && !/\.md[cmp]$/i.test(path);
    let issue = "";
    player.pause();
    const success = await run(
      path ? "读取音频与谱面" : "准备 Orbit 示例",
      async () => {
        const { applied, ...next } = await rpc<Song & { applied?: Settings }>({
          type: "open",
          path,
          member,
          options,
        });
        backup.clear();
        setClipboard(false);
        setLooping(true);
        onTab(next.settings.unapplied ? "制谱" : "歌曲");
        setRevision((r) => r + 1);
        baseline.current = initialRecipe(next.settings, applied);
        setSong(next);
        setDirty(false);
        setFailure("");
        setLevel(next.settings.levels.at(-1) ?? 3);
        show(null);
        player.removeAttribute("src");
        player.load();
        if (url.current) URL.revokeObjectURL(url.current);
        try {
          const bytes = await sound();
          url.current = URL.createObjectURL(
            new Blob([bytes], { type: "audio/ogg" }),
          );
          player.src = url.current;
          player.load();
        } catch (e) {
          toast.error("无法装载试听音频 · " + e);
        }
      },
      0,
      media
        ? (message) => {
            issue = message;
          }
        : undefined,
    );
    if (!success && wasPlaying) player.play().catch(() => {});
    if (!issue || !path) return;
    if (popup?.kind === "import" && popup.path === path) {
      show({ ...popup, issue });
    } else {
      await showImport(path, issue);
    }
  }
  async function showImport(path: string, issue?: string) {
    await run("读取文件信息", async () => {
      const info = await probeForImport(path);
      show({ kind: "import", path, info, issue });
    });
  }
  function openFile(path: string, advanced = false) {
    protect(() => {
      if (/\.mdp$/i.test(path) || (advanced && !/\.md[cm]$/i.test(path))) {
        void showImport(path);
      } else void load(path);
    });
  }
  async function open(advanced = false) {
    const path = await pick(() => choose("media"));
    if (path) current.current.openFile(path, advanced);
  }
  function edit(edit: object) {
    return commit({ type: "edit", edit, guard: preferences.protectEdits });
  }
  function tryChart(target: Target) {
    if (!song || active.current) return;
    if (song.settings.unapplied) {
      onTab("制谱");
      toast.warning("请先处理待应用的制谱参数，再进行试编");
      return;
    }
    player.pause();
    show({ kind: "trial", target });
  }
  function openPractice(level: number, a: number, b: number, report?: Report) {
    if (!song || active.current) return;
    player.pause();
    const settings = song.settings;
    show({
      kind: "practice",
      back: report ? () => show({ kind: "check", report }) : undefined,
      initial: { a, b, level, speed: 100, repeats: 3, gapMs: 1000 },
      supplemented: song.album_levels && !song.album_levels.includes(level),
      async inspect(spec) {
        let report: PracticeReport | string | undefined;
        await run(
          "检查练习谱",
          async () => {
            report = await rpc<PracticeReport>({
              type: "practice",
              settings,
              spec,
            });
          },
          100,
          (message) => {
            report = message;
          },
        );
        return report;
      },
      async listen(spec) {
        let clip: ArrayBuffer | undefined;
        await run("渲染带击打提示的练习片段", async () => {
          clip = await practiceSound(settings, spec);
        });
        return clip;
      },
      write(spec, title) {
        if (stillCurrent())
          void output("mdm", title, { type: "practice", settings, spec });
      },
    });
  }
  function openRegion(kind: "record" | "align" | "practice") {
    if (!song || active.current) return;
    const { a, b } = song.markers;
    if (a === null || b === null) {
      onTab("定位");
      toast.info("在时间尺上按住 Shift 拖选区间，或设置 A/B 点");
      return;
    }
    if (song.settings.unapplied) {
      onTab("制谱");
      toast.warning("请先应用或还原制谱参数，再编辑选区");
      return;
    }
    if (kind === "practice") return openPractice(level, a, b);
    if (
      song.protected_ranges?.[level]?.some(([from, to]) => from <= a && to >= b)
    ) {
      toast.warning("该区间已受保护，请选择其他片段");
      return;
    }
    if (kind === "align") {
      player.pause();
      show({
        kind,
        a,
        b,
        async preview(params) {
          let report: AlignedTrial | undefined;
          await run(
            "检查校准后的间距",
            async () => {
              report = await rpc<AlignedTrial>({
                type: "previewAlignment",
                edit: { level, a, b, ...params },
                settings: song.settings,
              });
            },
            100,
          );
          return report;
        },
      });
      return;
    }
    if (!url.current || !player.hasAttribute("src")) {
      toast.error("本曲试听音频尚未就绪");
      return;
    }
    player.pause();
    show({ kind: "record", a, b, src: url.current });
  }
  async function previewRecording(take: Take) {
    if (!song) return;
    let report: RecordedTrial | undefined;
    await run("校验录入片段", async () => {
      report = await rpc<RecordedTrial>({
        type: "previewRecording",
        settings: song.settings,
        take,
      });
    });
    return report;
  }
  async function previewChart(choice: Choice) {
    if (!song) return;
    let report: Trial | undefined;
    await run("计算试编变化", async () => {
      report = await rpc<Trial>({
        type: "previewChart",
        settings: song.settings,
        choice,
      });
    });
    return report;
  }
  async function playInput(path: string, options: Options) {
    player.pause();
    let clip: ArrayBuffer | undefined;
    await run(
      "截取所选音轨",
      async () => {
        clip = await inputSound(path, options);
      },
      120,
    );
    return clip;
  }
  async function playTrial(ticket: number, alternate: boolean) {
    let audio: ArrayBuffer | undefined;
    await run(
      "混合短片段与击打提示",
      async () => {
        audio = await trialSound(ticket, alternate);
      },
      120,
    );
    return audio;
  }
  async function acceptChart(ticket: number, at: number) {
    if (await commit({ type: "acceptChart", ticket })) {
      close();
      seek(bound(at, 0, song!.duration));
      toast.success("已应用到当前难度，可撤销");
    }
  }
  function commit(request: object) {
    return run(
      "更新谱面",
      async () => {
        const reply = await rpc<EditResult>(request);
        if (reply.settings) baseline.current = initialRecipe(reply.settings);
        else if (baseline.current && baseline.current.offset !== reply.offset) {
          baseline.current = { ...baseline.current, offset: reply.offset };
        }
        setSong((prev) => {
          if (!prev) return prev;
          const data = mergeEdit(prev, reply);
          const settings = data.settings
            ? { ...prev.settings, ...generation(data.settings) }
            : data.offset !== prev.settings.offset
              ? { ...prev.settings, offset: data.offset }
              : prev.settings;
          return { ...prev, ...data, settings };
        });
        setDirty(true);
      },
      120,
    );
  }
  function selectRegion(a: number, b: number) {
    if (!song || active.current) return;
    player.pause();
    seek(a / 1000);
    setLooping(true);
    update({ markers: { ...song.markers, a, b } });
    onTab("定位");
  }
  function section(op: string) {
    if (!song) return;
    const { a, b } = song.markers;
    player.pause();
    if (op === "protect") {
      void edit({ op, level, a, b }).then((ok) => {
        if (ok) toast.success("已保护当前难度的所选区间");
      });
    } else if (op === "copy") {
      run("复制区间", async () => {
        await rpc({ type: "copy", level, a, b });
        setClipboard(true);
        toast.success("已复制，可切换难度后粘贴");
      });
    } else if (op === "paste") edit({ op, level, at: player.currentTime });
    else edit({ op: "region", level, a, b, mirror: op === "mirror" });
  }
  async function cover(mode: string) {
    const path = mode === "file" ? await pick(() => choose("cover")) : null;
    if ((mode === "file" && !path) || !stillCurrent()) return;
    run("处理封面", async () => {
      update({
        cover: await rpc<string>({
          type: "cover",
          path,
          embedded: mode === "tag",
        }),
      });
    });
  }
  async function measureLoudness() {
    if (!song || active.current) return;
    player.pause();
    const settings = song.settings;
    await run("测量所选片段的响度与真峰值", async () => {
      const report = await rpc<MixReport>({ type: "loudness", settings });
      if (!stillCurrent()) return;
      show({
        kind: "levels",
        report,
        current: settings.gain,
        async preview(gain, offset, length) {
          let data: ArrayBuffer | undefined;
          await run(
            "准备峰值附近的试听",
            async () => {
              data = await sound({
                ...settings,
                gain,
                preview: offset,
                length,
              });
            },
            120,
          );
          return data;
        },
        apply(gain) {
          close();
          if (!stillCurrent()) return;
          patch({ gain });
          onTab("音频");
          toast.success("已设置导出增益 " + gain.toFixed(1) + " dB");
        },
      });
    });
  }
  async function audition() {
    player.pause();
    await run("渲染试听片段", async () => {
      const bytes = await sound(song!.settings);

      show({
        kind: "preview",
        url: URL.createObjectURL(new Blob([bytes], { type: "audio/ogg" })),
      });
    });
  }
  function inspect() {
    if (!song) return;
    if (song.settings.unapplied) {
      onTab("制谱");
      toast.warning("制谱设置尚未应用，请在「制谱」页选择处理方式");
      return;
    }
    if (overflowed(capacity)) {
      limits();
      return;
    }
    run("检查谱面", async () => {
      const report = await rpc<Report | { overflow: Capacity }>({
        type: "inspect",
        settings: song.settings,
      });
      if ("overflow" in report)
        show({ kind: "limits", capacity: report.overflow });
      else show({ kind: "check", report });
    });
  }
  async function output(
    extension: string,
    title: string,
    request: object,
    after?: () => void,
  ) {
    const path = await pick(() => destination(title, extension));
    if (!path) return;
    if (path === recovery) {
      toast.warning("请另选文件，避免覆盖当前恢复副本");
      return;
    }
    const save = async (overwrite: boolean) => {
      if (extension !== "mdp" && !stillCurrent()) return;
      let saved = false;
      await run("写入并回读 " + extension.toUpperCase(), async () => {
        const result = await rpc<
          ArchiveResult | { confirm_overwrite?: boolean }
        >({
          ...request,
          path,
          overwrite,
        });
        if ("confirm_overwrite" in result && result.confirm_overwrite) {
          show({ kind: "overwrite", path, next: () => save(true) });
          return;
        }
        show(null);
        if (extension === "mdc") {
          if (activeSong.current !== song) {
            toast.warning("已保存较早的内容，新的修改仍待保存");
            return;
          }
          setSong((prev) =>
            prev ? { ...prev, source: basename(path) } : prev,
          );
          setDirty(false);
        }
        if ((extension === "mdm" || extension === "mdp") && "title" in result) {
          rememberArchive(path, result);
        }
        saved = true;
        toast.success(
          (extension === "mdc" ? "工程已保存" : "已导出") +
            " · " +
            basename(path),
        );
      });
      if (saved) after?.();
    };
    await save(false);
  }
  function write(ext: string, after?: () => void) {
    if (song)
      output(
        ext,
        song.settings.title,
        { type: "write", settings: song.settings, markers: song.markers },
        after,
      );
  }
  async function tool(id: string) {
    close();
    if (id === "keys") return show({ kind: "keys" });
    if (id === "preferences") return show({ kind: "preferences" });
    if (id === "open") return open();
    if (song) {
      if (id === "record" || id === "align" || id === "practice")
        return openRegion(id);
      if (id === "loudness") return measureLoudness();
      if (id === "trial") return tryChart({ kind: "level" });
      if (
        id === "trial-region" &&
        song.markers.a !== null &&
        song.markers.b !== null
      )
        return tryChart({
          kind: "region",
          a: song.markers.a,
          b: song.markers.b,
        });
      if (id === "save") return write("mdc");
      if (id === "export") return inspect();
      const tabs: Record<string, string> = {
        song: "歌曲",
        audio: "音频",
        arrange: "制谱",
        position: "定位",
      };
      if (tabs[id]) return onTab(tabs[id]);
    }
    if (id === "doctor") {
      await run("检查本地转码环境", async () => {
        const report = await rpc<Diagnostics>({ type: "doctor" });
        show({ kind: "doctor", report });
      });
      return;
    }
    if (id === "import") open(true);
    if (id === "recover" && song) {
      if (backup.copy) await backup.stop();
      else await enableRecovery();
      return;
    }
    if (id === "demo") protect(() => load(null));
    if (id === "guide" && song?.settings.unapplied) {
      onTab("制谱");
      toast.warning("请先处理待应用的制谱参数，再导出校对音频");
      return;
    }
    if (id === "guide" && song)
      output("ogg", song.settings.title + "-guide-" + level, {
        type: "guide",
        settings: song.settings,
        level,
      });
    if (id === "batch") show({ kind: "batchSetup", files: [] });
    if (id === "previous" && queue.last)
      show({ kind: "batch", result: queue.last });
    if (id === "pack") show({ kind: "pack", files: [] });
    if (id === "verify") return reports.verify();
    if (id === "recent" && reports.entries.length) show({ kind: "receipts" });
  }
  async function grid(value: Grid | null) {
    if (await edit({ op: "grid", level, grid: value })) close();
  }
  const current = useRef({ openFile, protect, locked });
  current.current = { openFile, protect, locked };
  useEffect(() => {
    const win = getCurrentWindow();
    player.onerror = () =>
      toast.error("系统无法解码试听，请检查 Vorbis 支持。仍可编辑或导出谱面。");
    const closeEvent = win.onCloseRequested((e) => {
      e.preventDefault();
      if (active.current) {
        toast.info("请先取消任务或等待任务完成");
        return;
      }
      current.current.protect(() => {
        void win.destroy();
      });
    });
    const receive = (action: DropAction | null) => {
      if (action?.kind === "open") current.current.openFile(action.path);
      else if (action) show(action);
    };
    const drop = getCurrentWebview().onDragDropEvent(({ payload }) => {
      // Always retire the overlay, including when a modal or autosave
      // opened between drag-enter and drop.
      if (payload.type === "leave" || payload.type === "drop") drag(null);
      if (active.current || current.current.locked) return;
      if (payload.type === "enter") drag(routeDrop(payload.paths));
      if (payload.type === "drop") receive(routeDrop(payload.paths));
    });
    // Use the same routing and unsaved-document guard as file drops. Only
    // the first page load consumes an explicit application launch request.
    async function start() {
      let initial: Awaited<ReturnType<typeof launchFiles>> | undefined;
      await run("准备工作室", async () => {
        initial = await launchFiles();
      });
      if (!initial || initial.blank) return;
      if (initial.files.length) receive(routeDrop(initial.files));
      else await load(null);
    }
    void start();
    return () => {
      closeEvent.then((fn) => fn());
      drop.then((fn) => fn());
      if (url.current) URL.revokeObjectURL(url.current);
    };
  }, []);
  useEffect(() => {
    const shortcut = (e: KeyboardEvent) => {
      if (e.isComposing || e.altKey || !(e.ctrlKey || e.metaKey)) return;
      if (!["KeyO", "KeyS", "KeyE", "KeyK", "Slash", "Comma"].includes(e.code))
        return;
      e.preventDefault();
      if (active.current || locked || e.repeat) return;
      if (e.code === "Comma") show({ kind: "preferences" });
      else if (e.code === "KeyK") show({ kind: "tools" });
      else if (e.code === "Slash") show({ kind: "keys" });
      else if (e.code === "KeyO") open();
      else if (e.code === "KeyS") write("mdc");
      else if (e.code === "KeyE") inspect();
    };
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [locked, song, dirty, capacity]);
  return (
    <>
      <div className="shell" inert={!!busy || picking}>
        <header className="appbar">
          <div className="brand">
            <span className="logo">
              <AudioLines />
            </span>
            MuseDashCustom<span className="studio">Studio</span>
          </div>
          <div className="commandbar">
            <HintButton
              className="icon preferences-button"
              aria-label="偏好设置"
              aria-keyshortcuts="Control+,"
              hint="外观与操作偏好"
              shortcut="Ctrl ,"
              onClick={() => show({ kind: "preferences" })}
            >
              <Settings2 />
            </HintButton>
            <button
              className="text"
              aria-keyshortcuts="Control+k"
              aria-label="工作室工具"
              onClick={() => show({ kind: "tools" })}
            >
              <Wrench />
              工具 <kbd>Ctrl K</kbd>
              <ChevronDown />
            </button>
            <HintButton
              aria-label="打开"
              aria-keyshortcuts="Control+o"
              hint="打开音视频、工程或谱包"
              shortcut="Ctrl O"
              className="open"
              onClick={() => open()}
            >
              <FolderOpen />
              打开
            </HintButton>
            <HintButton
              aria-label="保存工程"
              aria-keyshortcuts="Control+s"
              hint="保存歌曲、书签与三档谱面"
              shortcut="Ctrl S"
              disabled={!song}
              onClick={() => write("mdc")}
            >
              <Save />
              保存工程{dirty && <i className="dot" />}
            </HintButton>
            <HintButton
              aria-label="导出 MDM"
              aria-keyshortcuts="Control+e"
              hint="先检查各难度，再导出谱包"
              shortcut="Ctrl E"
              className="primary"
              disabled={!song}
              onClick={inspect}
            >
              <Download />
              导出 MDM
            </HintButton>
          </div>
        </header>
        {song && view ? (
          <div className="workbench">
            <Workspace
              {...{
                song: view,
                player,
                level,
                setLevel,
                edit,
                locked,
                capacity,
                limits,
              }}
              selectRegion={selectRegion}
              openMedia={() => open()}
              looping={looping}
              toggleLoop={toggleLoop}
              cover={() => cover("file")}
            />
            <Inspector
              openRegion={openRegion}
              tryChart={tryChart}
              level={level}
              selectRegion={selectRegion}
              unprotect={(index) => {
                void edit({ op: "unprotect", level, index });
              }}
              tab={tab}
              onTab={onTab}
              key={revision}
              shift={(offset) => {
                player.pause();
                edit({ op: "shift", offset });
              }}
              {...{ song: view, patch, cover, seek, section, clipboard }}
              time={() => player.currentTime}
              loudness={measureLoudness}
              preview={audition}
              looping={looping}
              toggleLoop={toggleLoop}
              markers={(markers) => {
                if (markers.a === null || markers.b === null) setLooping(true);
                update({ markers });
              }}
              regen={() => {
                player.pause();
                edit({ op: "regenerate", settings: song.settings });
              }}
              canRestore={baseline.current !== null}
              reset={() => {
                if (baseline.current) patch(generation(baseline.current));
                else {
                  player.pause();
                  void edit({ op: "keepChart" });
                }
              }}
              grid={() => show({ kind: "grid" })}
            />
          </div>
        ) : (
          <div className="empty">
            <AudioLines />
            <h1>{failure ? "暂时无法打开歌曲" : "从本地歌曲开始"}</h1>
            <p role={failure ? "alert" : undefined}>
              {failure || "拖入音视频、MDC 工程或 CustomAlbums 谱包"}
            </p>
            <div className="actions">
              <button data-tool="doctor" onClick={() => tool("doctor")}>
                检查运行环境
              </button>
              <button onClick={() => load(null)}>
                {failure ? "重试示例" : "打开示例"}
              </button>
              <button onClick={() => open()} className="primary">
                打开文件
              </button>
            </div>
          </div>
        )}
        <footer className="status">
          <span>
            <HardDrive />
            本地工作室
          </span>
          <span className="filename">
            {song ? (song.source ?? "Orbit · 示例工程") : "未打开曲目"}
          </span>
          {backup.copy && (
            <button
              className="text recover"
              disabled={locked || (!backup.copy.paused && !backup.pending)}
              data-state={
                backup.copy.paused
                  ? "paused"
                  : backup.pending
                    ? "pending"
                    : "current"
              }
              title={
                basename(recovery) +
                " · 上次更新 " +
                new Date(backup.copy.time).toLocaleTimeString("zh-CN", {
                  hour12: false,
                })
              }
              aria-label={
                backup.copy.paused
                  ? "恢复已暂停，选择新副本"
                  : backup.pending
                    ? "立即更新恢复副本"
                    : "恢复副本已更新"
              }
              onClick={() =>
                backup.copy?.paused ? enableRecovery() : backup.update()
              }
            >
              {backup.copy.paused
                ? "恢复已暂停 · 另存"
                : backup.pending
                  ? "副本待更新 · 立即保存"
                  : "副本已更新"}
              {!backup.copy.paused && !backup.pending && (
                <time>
                  {new Date(backup.copy.time).toLocaleTimeString("zh-CN", {
                    hour: "2-digit",
                    minute: "2-digit",
                    hour12: false,
                  })}
                </time>
              )}
            </button>
          )}
          <span
            className="state"
            data-dirty={dirty || !!song?.settings.unapplied}
            role="status"
          >
            {song?.settings.unapplied
              ? (dirty ? "未保存" : "草稿已保存") + " · 制谱参数待应用"
              : dirty
                ? "工程有未保存的修改"
                : song?.source?.toLowerCase().endsWith(".mdc")
                  ? "工程已保存"
                  : ""}
          </span>
          {reports.entries.length > 0 && (
            <button
              className="text recent"
              type="button"
              aria-label="最近谱包"
              title="查看最近导出和深度校验记录"
              onClick={() => show({ kind: "receipts" })}
            >
              <FileCheck2 />
              <span>最近谱包</span>
            </button>
          )}
          <button
            className="text"
            aria-label="查看快捷键"
            aria-keyshortcuts="Control+/"
            onClick={() => show({ kind: "keys" })}
          >
            <kbd>空格</kbd>播放　<kbd>← →</kbd>定位
          </button>
        </footer>
      </div>
      {popup && (
        <DialogHost
          queue={queue}
          reports={reports}
          openPractice={openPractice}
          openArchive={(path, member) => {
            close();
            protect(() => load(path, member));
          }}
          playTrial={playTrial}
          inputAudio={{ volume: player.volume, listen: playInput }}
          previewChart={previewChart}
          previewRecording={previewRecording}
          acceptChart={acceptChart}
          pickAlbums={() => pick(() => chooseMany("albums"))}
          blocked={picking || !!busy}
          {...{
            popup,
            close,
            song: view,
            level,
            load,
            write,
            grid,
            tool,
            trim,
          }}
          collect={(files) => show({ kind: "pack", files })}
          key={popup.kind}
          pack={(files, title, color) =>
            output("mdp", title, { type: "pack", files, title, color })
          }
          recovery={recovery}
          volume={player.volume}
          go={(time, level) => {
            player.pause();
            close();
            setLevel(level);
            seek(time);
          }}
        />
      )}
      {busy && <Busy name={busy} progress={progress} />}
      {dragging && !locked && <DropOverlay action={dragging} dirty={dirty} />}
      <Toaster
        theme={scheme}
        position="bottom-center"
        offset={36}
        closeButton
        richColors
      />
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <TooltipProvider delayDuration={460} skipDelayDuration={250}>
    <Appearance>
      <App />
    </Appearance>
  </TooltipProvider>,
);
