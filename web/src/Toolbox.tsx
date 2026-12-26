import { useAppearance } from "./Appearance";
import type { BatchResult } from "./useBatch";
import "./Toolbox.css";
import { Command } from "cmdk";
import { useState } from "react";
import {
  AudioLines,
  ChartNoAxesColumn,
  Disc3,
  FileAudio,
  FileCheck2,
  FolderOpen,
  GitCompareArrows,
  Keyboard,
  LibraryBig,
  ListMusic,
  Magnet,
  Save,
  Search,
  Settings2,
  ShieldCheck,
  SlidersHorizontal,
  Stethoscope,
  Timer,
  Repeat2,
  Upload,
  Volume2,
  type LucideIcon,
} from "lucide-react";
import { basename, levels } from "./model";

type Entry = {
  id: string;
  name: string;
  detail: string;
  icon: LucideIcon;
  aliases?: string;
  shortcut?: string;
};

export function Toolbox({
  level,
  hasSong,
  previous,
  recent,
  hasRegion,
  recovery,
  run,
}: {
  level: number;
  hasSong: boolean;
  previous: BatchResult | null;
  recent: number;
  hasRegion: boolean;
  recovery: string;
  run: (id: string) => void;
}) {
  const [search, setSearch] = useState("");
  const { keys } = useAppearance();
  const actions: Entry[] = [
    {
      id: "import",
      name: "高级导入",
      detail: "选择音轨、截取片段、手动 BPM 或分轨",
      icon: AudioLines,
      aliases: "daoru 导入歌曲 demucs stems track",
    },
    {
      id: "batch",
      name: "批量制谱",
      detail: "逐首分析多个文件，保留同名作品",
      icon: ListMusic,
      aliases: "piliang batch convert",
    },
    {
      id: "pack",
      name: "创建多曲包",
      detail: "将多首 MDM 合成一个 MDP",
      icon: LibraryBig,
      aliases: "打包 曲包 dabao",
    },
    {
      id: "verify",
      name: "深度校验",
      detail: "检查 MDM 或 MDP 中的音频和谱面",
      icon: FileCheck2,
      aliases: "检查 验证 校验 jiaoyan check",
    },
  ];
  if (recent)
    actions.push({
      id: "recent",
      name: "最近谱包",
      detail: "本次运行的 " + recent + " 条导出与校验记录",
      icon: FileCheck2,
      aliases: "最近导出 谱包记录 打开 校验 文件路径 sha256 history recent",
    });
  if (previous)
    actions.unshift({
      id: "previous",
      name: "上次批量结果",
      detail:
        previous.completed +
        " 首已生成，" +
        (previous.failed + previous.skipped) +
        " 首未完成",
      icon: ListMusic,
      aliases: "继续 重试 上次批次 恢复 batch retry",
    });
  const file: Entry[] = [
    {
      id: "open",
      name: "打开本地文件",
      detail: "音视频、工程或谱包",
      icon: FolderOpen,
      shortcut: "Ctrl O",
      aliases: "dakai 歌曲 媒体",
    },
  ];
  if (hasSong) {
    actions.splice(
      1,
      0,
      {
        id: "recover",
        name: recovery ? "关闭恢复副本" : "启用恢复副本",
        detail: recovery
          ? basename(recovery)
          : "空闲 60 秒或连续编辑 5 分钟后更新",
        icon: ShieldCheck,
        aliases: "备份 自动保存 huifu recovery backup",
      },
      {
        id: "guide",
        name: "导出校对音频",
        detail: levels[level - 1] + " · 双轨击打与长按释放提示",
        icon: FileAudio,
        aliases: "校准 jiaodui ogg",
      },
    );
    if (hasRegion)
      file.push({
        id: "trial-region",
        name: "试编选区",
        detail: "仅预览当前难度 A/B 区间的变化",
        icon: GitCompareArrows,
        aliases: "局部 重编 试编 variation",
      });
    file.push(
      {
        id: "practice",
        name: "导出练习谱",
        detail: hasRegion
          ? "把选区变速或重复，另存为单独 MDM"
          : "先设置 A/B 点，支持变速和重复练习",
        icon: Repeat2,
        aliases: "lianxi 重复 慢练 变速 练习版 practice loop",
      },
      {
        id: "align",
        name: "选区节拍校准",
        detail: hasRegion
          ? "平移、按力度吸附并预览冲突"
          : "先选择 A/B 区间，保留每个音符",
        icon: Magnet,
        aliases:
          "节奏 量化 jiaozhun lianghua 平移 吸附 对齐 timing snap quantize",
      },
      {
        id: "record",
        name: "选区跟拍",
        detail: hasRegion
          ? "按 " + keys[0] + " / " + keys[1] + " 录入，试听后再应用"
          : "先到定位页设置 A/B 录入区间",
        icon: Keyboard,
        aliases: "键盘 打谱 手动 录入 跟拍 fenqu genpai record live",
      },
      {
        id: "trial",
        name: "试编当前难度",
        detail: levels[level - 1] + " · 先比较，再应用到单档",
        icon: GitCompareArrows,
        aliases: "局部 重制 预览 对比 variation",
      },
      {
        id: "save",
        name: "保存工程",
        detail: "保留音频、谱面与书签的 MDC",
        icon: Save,
        shortcut: "Ctrl S",
        aliases: "baocun",
      },
      {
        id: "export",
        name: "导出 MDM",
        detail: "预检各难度后生成单曲谱包",
        icon: Upload,
        shortcut: "Ctrl E",
        aliases: "daochu export",
      },
      {
        id: "song",
        name: "曲目信息",
        detail: "歌名、艺术家、难度与封面",
        icon: Disc3,
        aliases: "歌曲 fengmian 图片",
      },
      {
        id: "audio",
        name: "音频设置",
        detail: "裁剪、增益与试听片段",
        icon: Volume2,
        aliases: "yinpin 预览",
      },
      {
        id: "arrange",
        name: "制谱参数",
        detail: "BPM、偏移、密度与玩法",
        icon: SlidersHorizontal,
        aliases: "zhipu 变速 重新生成 长按 双押",
      },
      {
        id: "loudness",
        name: "响度检查与增益建议",
        detail: "测量当前导出范围，比较峰值附近的音量",
        icon: ChartNoAxesColumn,
        aliases: "xiangdu zengyi lufs true peak dBTP volume gain 音量",
      },
      {
        id: "position",
        name: "定位与循环",
        detail: "书签、A/B 和区间编辑",
        icon: Timer,
        aliases: "dingwei 循环 复制 镜像",
      },
    );
  }
  const more: Entry[] = [
    {
      id: "preferences",
      name: "偏好设置",
      detail: "主题、动效、网格与录入按键",
      icon: Settings2,
      aliases: "外观 浅色 深色 主题 亮度 theme appearance settings pianhao",
      shortcut: "Ctrl ,",
    },
    {
      id: "demo",
      name: "打开内置示例",
      detail: "在 Orbit 中练习编辑与导出",
      icon: Disc3,
      aliases: "shili orbit",
    },
    {
      id: "doctor",
      name: "运行环境检查",
      detail: "检查 FFmpeg、Vorbis 与窗口试听",
      icon: Stethoscope,
      aliases: "诊断 安装修复 ffprobe 环境 zhenduan",
    },
    {
      id: "keys",
      name: "键盘快捷键",
      detail: "查看播放、编辑与文件操作",
      icon: Keyboard,
      shortcut: "Ctrl /",
      aliases: "kuaijiejian 快捷键 shortcut",
    },
  ];
  const group = (heading: string, items: Entry[]) => (
    <Command.Group heading={heading}>
      {items.map(({ id, name, detail, icon: Icon, aliases, shortcut }) => (
        <Command.Item
          key={id}
          value={id}
          keywords={[name, detail, aliases ?? ""]}
          data-tool={id}
          onSelect={() => run(id)}
        >
          <Icon aria-hidden />
          <span>
            <strong>{name}</strong>
            <small>{detail}</small>
          </span>
          {shortcut && <kbd>{shortcut}</kbd>}
        </Command.Item>
      ))}
    </Command.Group>
  );
  return (
    <Command
      label="搜索工作室工具"
      loop
      vimBindings={false}
      className="palette"
    >
      <div className="searchbox">
        <Search aria-hidden />
        <Command.Input
          value={search}
          onValueChange={setSearch}
          autoFocus
          data-focus="true"
          placeholder="搜索操作、设置或快捷键…"
        />
        <kbd>Esc</kbd>
      </div>
      <Command.List label="可用操作">
        <Command.Empty>
          <Search aria-hidden />
          <strong>没有匹配的操作</strong>
          <span>试试“长按”“校对”或“FFmpeg”</span>
        </Command.Empty>
        {group("常用工具", actions)}
        {group("工作室", more)}
        {group("文件与设置", file)}
      </Command.List>
      <div className="palette-foot">
        <span>
          <kbd>↑ ↓</kbd>选择
        </span>
        <span>
          <kbd>Enter</kbd>执行
        </span>
        <button type="button" className="text" onClick={() => run("keys")}>
          <Keyboard />
          快捷键
        </button>
      </div>
    </Command>
  );
}

const shortcuts = (keys: string): [string, [string, string][]][] => [
  [
    "播放与定位",
    [
      ["空格", "播放或暂停"],
      ["← →", "前后音符"],
      ["Home", "回到开头"],
      ["M", "静音或恢复音量"],
      ["L", "切换区间循环"],
      ["− / =", "缩放时间轴"],
    ],
  ],
  [
    "音符编辑",
    [
      [keys[0] + " / " + keys[1], "选区跟拍时录入空中 / 地面音符"],
      ["Shift + ← →", "微调 10 毫秒"],
      ["Delete", "删除整组"],
      ["Ctrl + Z / Y", "撤销或重做"],
      ["Esc", "退出绘制并取消选择"],
    ],
  ],
  [
    "工作室",
    [
      ["Ctrl + K", "搜索操作"],
      ["Ctrl + ,", "偏好设置"],
      ["Ctrl + O / S", "打开或保存"],
      ["Ctrl + E", "导出前检查"],
      ["Ctrl + /", "查看快捷键"],
    ],
  ],
];

export function Shortcuts() {
  const { keys } = useAppearance();
  return (
    <div className="key-sections">
      {shortcuts(keys).map(([group, rows]) => (
        <section key={group}>
          <h2>{group}</h2>
          <div className="shortcuts">
            {rows.map(([key, label]) => (
              <span key={key}>
                <kbd>{key}</kbd>
                {label}
              </span>
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}
