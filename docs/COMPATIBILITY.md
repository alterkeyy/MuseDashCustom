# CustomAlbums 兼容性说明

核对基线为 [MDMods/CustomAlbums 6db6c3f](https://github.com/MDMods/CustomAlbums/tree/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5)。没有复制游戏资源或嵌入模组。该基线的运行时还会按游戏内配置查找音符，文件能被解析只完成了兼容性验证的一部分。

| 上游文件 | 本工具采用的约束 |
| --- | --- |
| Albums/ArchiveAlbum.cs | .mdm 为 ZIP，根目录直接放 info.json、cover.png 和曲谱，名称区分大小写 |
| Data/AlbumInfo.cs、Utilities/Json.cs | name、author、levelDesigner、scene、bpm、difficulty1 至 difficulty3。BPM 与星级保存为字符串 |
| Data/Album.cs | 每个非零难度映射到对应的 map1.bms、map2.bms 或 map3.bms |
| Managers/AudioManager.cs | music.ogg 和 demo.ogg，统一使用 Vorbis。试听默认 20 秒，可配置 1 至 60 秒，受裁剪后剩余时长限制 |
| BmsLoader.cs | 以 GENRE 指定场景，BPM 决定每小节秒数，PLAYER 设置初速 |
| Data/Bms.cs | 11 空中、12 地面、15 事件。01 小型、04 中型、0F 成对长按、0H 齿轮、10 音乐 |

## 时间与难度

单曲使用 UTF-8 和 4/4 拍。第 000 小节留作入场，第 001 小节用 `#00115:10` 启动音乐。默认星级为 3、6、9。导入缺少部分难度的单曲时，工作室可以补编供预览，默认只导出原包已有的难度。

- 每小节 192 格，谱面小节范围 001–999。120 BPM 的理想网格舍入误差至多约 5.21 毫秒。长曲按 Rust 播放时钟（`src-tauri/src/bms.rs`）模拟加载器的单精度小节累加和微秒舍入，再选最接近目标时刻的格点。等距时取较早格。
- 变速写入 03 通道，在所有音符行之前写出十六进制整数 BPM。例如第 4 小节 142 BPM 对应 `#00403:8E`。启用变速后，若主 BPM 和裁剪起点未变，保留每档原有速度表并舍去裁剪终点外的变速。修改主 BPM 或裁剪起点后重新估算。
- 容量检查按各档速度表和裁剪后保留的音符判断。最后一格与下一格的时间中点是上限。静音尾段本身不会越界。1,020 秒、240 BPM 的逐拍样例在 999.000 秒首次越界，建议截到 998.997 秒。只有复核后所选难度都有可用音符，才提供可套用的裁剪终点。

## 组合事件规则

依据同一上游提交的 Data/Bms.cs 中 BmsIds、GetNoteData 和 BmsLoader.cs 中 ProcessGeminis，工作室支持以下子集。实际可用组合仍取决于游戏运行时的场景和音符数据。

| 事件 | 编码 | 本工具约束 |
| --- | --- | --- |
| 双押 | 0E | 同一时刻两轨各一个，禁止孤立端点 |
| 长按 | 0F | 同轨成对，允许另一轨插入非齿轮单点，不能重叠第二段长按 |
| 连打 | 0G | 同轨成对，内部不加入其他事件 |
| 大型、上飘、下落 | 0A、02、03 | 单点 |
| 幽灵、爱心、音符 | 21、22、23 | 单点 |

内部按时间分组。只有双押允许两个同时间事件。裁剪跨界持续段时删除整对端点，保留区间内独立击打。导出后会在 BMS 网格上再次检查对象配对。

导出后再读回时，试听片段与元数据可能变化。对于隐藏难度、其他格数、重复谱面头、未知通道或不同媒体布局，读入时可能拒绝。请保留原包，用 MDC 继续编辑。工作室不生成 Boss 或场景切换。

## 工程 MDC

MDC v1 是 ZIP，包含 `music.ogg`、`cover.png` 和 `project.json`。工程中保存设置 `settings`、候选 `events` 与各档谱面 `charts`，事件时间用原曲秒表示。以下可选字段只写入工程，旧程序另存时可能丢弃。

| 顶层字段 | 读写规则 |
| --- | --- |
| `grids` | 按难度存储主速度、变速表和裁剪起点 `origin`，旧表缺少起点时按 0 处理 |
| `applied_generation` | 设置待应用且原参数已知时记录上次编排参数。偏移校准直接移动音符，不随试编重复应用 |
| `level_density` | 简单、困难、大师三项密度，各 40–180。缺省时共用 `settings.density` |
| `protected_ranges` | 按难度存储校准前的毫秒区间。显示时加回 `settings.offset`，左闭右开，持续段允许在右边界结束。每段至少 250 毫秒，相邻或交叠时合并 |

## 多曲包 MDP

同一上游版本的 [LoadPack](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Managers/AlbumManager.cs) 查找一个 JSON 和以小写 .mdm 结尾的条目。[PackAlbum](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Albums/PackAlbum.cs) 后续以内部文件名读取嵌套 ZIP，所以所有 MDM 都在根目录。Studio 写入 pack.json，按 [Pack](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Data/Pack.cs) 使用 title、titleColorHex 和 longTextScroll。外层 ZIP 不重新压缩曲目内容。

Studio 限制每个曲包 256 首、总输入 4 GiB、单曲 256 MiB。重名会被拒绝。独立 MDM 和曲包中的同一首歌可能由模组登记成不同标识，避免同时安装两份。内部文件名和曲包标题参与标识，改名可能影响历史成绩关联。

## 预检数据

`mdc generate ... --dry-run --json` 与 `mdc check ... --deep --json` 对同一份成品使用相同的 `charts` 统计口径。谱面统计以导出音频开始为零点。桌面跳回工程时会加回裁剪起点。字段只进入检查结果，不写入游戏谱包。

| 字段 | 含义 |
| --- | --- |
| practice_range_ms | 预检建议的练习起止点，按原曲毫秒记录，已经包含裁剪起点。普通成品校验不返回此字段 |
| objects、events、types | 操作组总数、BMS 事件总数、按头部编码计数。双押和长按各计一组两个事件 |
| peak_groups、peak_at | 以每个起点开始的半开两秒窗口内最多组数与最早出现位置 |
| buckets、bucket_seconds | 从 0 开始的固定两秒分箱，每箱统计起点，末尾静音由显示端按音频时长补齐。最高固定分箱可以小于滑动峰值 |
| air_groups、ground_groups | 各轨的头部组数。双押在两轨各计一次，长按尾部不另计 |
| hold_seconds、mash_seconds、cross_taps | 各类持续时长总和、长按内部另一轨的点按组数 |
| min_lane_gap | 同一轨道从上组结束到下一组开始的最短间隔。给出 lane、at、next、seconds，样本不足时为 null |
| dense | 至少四组、相邻起点间隔均不超过 250 毫秒的最长快段。给出 at、seconds、groups，没有则为 null |
| gap_seconds、gap_at | 已开始的操作全部结束到下一个起点的最长曲中空档。不计前奏和曲尾的静音 |

这些数字包含齿轮、爱心与音符等特殊事件。它们描述谱面结构，不能推算实际按键次数或游戏判定。连打持续时间不换算成假定的连打次数。固定两秒分箱最多覆盖 999 小节、每小节 6 秒的范围。测量和异常上限见 `src-tauri/tests/workload.rs`。

同一份 Orbit 工程按七种密度、每种三档分别预检与回读。改用实际 BMS 时刻统计后，两秒峰值计数不一致从 14/21 降至 0/21，21 份 BMS 内容均未变动。裁剪、跨界长按、两秒窗口和手工变速的回归见 `src-tauri/tests/timing.rs`。

## 与上游 C# 方法交叉验证

准备 .NET 8 SDK 和运行时、Python 3.11 以上、Rust CLI 和页首固定提交的只读源码。下例的输入文件与[原生工作流](https://github.com/alterkeyy/MuseDashCustom/blob/main/.github/workflows/native.yml)相同。

```sh
python3 -S scripts/check_upstream.py --native src-tauri/target/release/mdc /path/to/CustomAlbums Orbit.mdm Practice.mdm Test.mdp
```

验证器核对上游四个源码文件的 SHA-256。传入 MDP 时再核对五个曲包相关文件。脚本在临时目录编译解析方法，使用本地替身提供 Unity 数学函数和音符配置，不下载 NuGet 包。切换上游版本前须审查解析路径并更新摘要。

- Rust 深检后逐首转为临时工程，按原包已有的难度与 C# 对照。检查标题、作者、制谱者、场景、难度、相对音乐起点的时间、轨道和持续时长。曲包还检查曲目顺序与标识。
- `raw` 计算全部端点，`processed` 合并长按和连打端点，双押仍按两轨分别计。默认容差为 3 毫秒，可用 `--limit-ms` 调整。
- 1.0.0 的 Orbit、独立练习谱、双曲包和段落呼应单曲共 13 次分档对照，最大解析差 0.0081 毫秒。该值只衡量两种解析结果的一致性。网格量化、自动起音误差、设备延迟和游戏判定需要分别验证。

## 练习谱与上游解析

练习谱沿用单档 MDM。Orbit 大师档 3.100–9.250 秒，轮间休息 547 毫秒。原速一轮，50%、83%、125% 各四轮，每轮 16 个原始事件。固定上游解析与文件量化时刻最大差 0.0069 毫秒。另用合成脉冲对照四档速度的 68 个起音，解码与采样时间表最大差 0.049 毫秒。

## 游戏验收

1. 在已有 Steam 版 Muse Dash 和符合[上游要求](https://github.com/MDMods/CustomAlbums#dependencies--requirements)的 DLC、MelonLoader、CustomAlbums 环境里，先确认已知可用的第三方谱能加载。Linux 使用现有 Proton 配置，确认模组已实际启动。
2. 先备份同名文件。将 Orbit.mdm 放在游戏安装目录下的 Custom_Albums，保持压缩状态。Linux 目录名和大小写必须一致。无需将包放入 Proton 的模拟 C 盘。
3. 打开 Custom Albums 分类。检查曲名、作者、封面、试听和三档难度。分别开局，确认进入音乐、上下轨可击打、结算正常。比较开头、中段和末尾的击打同步。
4. 若偏差恒定，记录设备并以 10 毫秒步长调整偏移。若逐渐漂移，检查音频采样率和音乐事件时间，保留原文件与转换参数。若条目缺失，优先检查模组日志、目录层次、大小写和难度映射。
5. 两平台用相同 SHA-256 的谱包，记录游戏版本、模组版本、平台、Proton 版本、场景、难度、结果和日志摘要。再单独验证启用 `--features all` 的谱面，检查长按释放、双押、连打和齿轮。避免把含私人路径或歌曲的日志直接上传。
