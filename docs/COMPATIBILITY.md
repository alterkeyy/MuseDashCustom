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

导出时保留一个小节的入场时间。第 001 小节开头写入音乐事件 #00115:10。理想网格中相对音乐起点的时间 t 对应 round(t × BPM × 192 / 240)，写盘还需按播放时钟校正，再按每小节 192 格拆分。120 BPM 下的理论舍入误差不超过 5.21 毫秒，另有音频分析和播放设备延迟。使用固定 BPM，以检测到的绝对时间放置事件。可选分段变速会在每四小节的边界评估局部强度自相关。通过阈值后写入 03 通道的十六进制整数 BPM。所有变速指令先于音符行写入，以配合上游按行计算时间。每段按对应速度重新计算网格，从上一段终点累计真实秒数。

默认星级 3、6、9 是建议值。桌面新媒体默认开启组合玩法。长按在相同轨道上成对出现。特殊音符与五种场景的组合仍需实机验证。困难及以上可启用长按，大师可启用地面齿轮。手动画笔允许在三档中插入特殊事件。暂未生成 Boss 或场景切换。

## 组合事件规则

依据同一上游提交的 Data/Bms.cs 中 BmsIds、GetNoteData 和 BmsLoader.cs 中 ProcessGeminis，添加以下子集。实际可用组合仍取决于游戏运行时的场景和音符数据。

| 事件 | 编码 | 本工具约束 |
| --- | --- | --- |
| 双押 | 0E | 同一时刻两轨各一个，禁止孤立端点 |
| 长按 | 0F | 同轨成对，允许另一轨出现单点，不能重叠第二段长按 |
| 连打 | 0G | 同轨成对，内部不加入其他事件 |
| 大型、上飘、下落 | 0A、02、03 | 单点 |
| 幽灵、爱心、音符 | 21、22、23 | 单点 |

内部按时间分组。只有双押允许两个同时间事件。裁剪跨界持续段时删除整对端点，保留区间内独立击打。导出后会在 BMS 网格上再次检查对象配对。

## 游戏验收

1. 在已有 Steam 版 Muse Dash 和符合[上游要求](https://github.com/MDMods/CustomAlbums#dependencies--requirements)的 DLC、MelonLoader、CustomAlbums 环境里，先确认已知可用的第三方谱能加载。Linux 使用现有 Proton 配置，确认模组已实际启动。
2. 先备份同名文件。将 Orbit.mdm 放在游戏安装目录下的 Custom_Albums，保持压缩状态。Linux 目录名和大小写必须一致。无需将包放入 Proton 的模拟 C 盘。
3. 打开 Custom Albums 分类。检查曲名、作者、封面、试听和三档难度。分别开局，确认进入音乐、上下轨可击打、结算正常。比较开头、中段和末尾的击打同步。
4. 若偏差恒定，记录设备并以 10 毫秒步长调整偏移。若逐渐漂移，检查音频采样率和音乐事件时间，保留原文件与转换参数。若条目缺失，优先检查模组日志、目录层次、大小写和难度映射。
5. 两平台用相同 SHA-256 的谱包，记录游戏版本、模组版本、平台、Proton 版本、场景、难度、结果和日志摘要。再单独测试 --special。避免把含私人路径或歌曲的日志直接上传。


## 回读与编辑

.mdm 回读面向本工具写出的 192 格双轨子集。读取后按 03 事件重建时间轴，按音符绝对时间重新量化。主 BPM 与曲首不变且启用分段变速时，沿用各难度原始 03 事件，包括没有变速的难度。只裁掉结尾时舍弃范围外的变速。修改主 BPM 或裁掉开头时使用候选变速重新计算。试听片段与元数据可能变化，不保证逐字节还原。源 .mdm 禁止原地覆盖。第三方的扩展通道、其他格数或不同媒体布局可能被拒绝。优先用 .mdc 继续编辑。

.mdc 版本 1 以 ZIP 保存 music.ogg、cover.png、project.json。JSON 包含 settings、events、charts 和可选 grids。grids 按难度保存导入时的 bpm 与 changes，旧工程缺少时自动分析，事件时间单位为秒。项目只读取固定名称成员，限制成员大小并检查字段类型、时间顺序、轨道和长按配对。

开发版只在 `settings.unapplied` 为真且已知原参数时，写入顶层可选字段 `applied_generation`。字段含 bpm、density、pulse、first、style、features、special 和可选的 level_density。offset 校准直接平移音符，沿用 settings 内的值。旧版 Python 读回器和 v0.5.0 的 `mdc check` 已读入新草稿。旧版再保存时可能丢弃这些可选字段。新版不会把缺少原参数的草稿当成已生成的谱面。这些字段只在 MDC 内使用，MDM 和 MDP 格式不变。

顶层 `level_density` 按简单、困难、大师的顺序记录三个 40 至 180 的整数。没有该字段时统一使用 `settings.density`。Rust 的 Settings 与 IPC 接口将分档参数当作制谱设置处理，在写入 MDC 时才移到顶层，避免旧版 Python 构造设置时拒绝新键。旧版可读写现有音符，重新生成时只认识统一密度。用 120 / 140 / 180 的 Orbit 工程复测，旧版 Python 读取三个难度成功，v0.5.0 与开发版重新导出的三份 BMS 均与各自单密度基准逐字节一致，上游 C# 解析时间最大差 0.0040 毫秒。

顶层 `protected_ranges` 以难度为键，值为按时间排序的毫秒对数组。归档内的坐标已减去 settings.offset，读到界面或 CLI 检查结果时加回当前校准。左闭右开，起点恰好落在右边界的音符不计入，长按可以在右边界结束。保护区至少 250 毫秒，相邻或交叠时合并。手改数据与新编排在边界冲突时优先保留原组。旧版可读取已有音符，不能识别自动重制保护，建议另存。使用三至五点五秒的保护区、整体校准 +50 毫秒、重新生成时关闭新长按进行回归，旧读回器与 v0.5.0 再导出成功，三份 BMS 相同，上游 C# 最大解析差 0.0040 毫秒。

## 与上游 C# 方法交叉验证

Native Studio 的 Linux 任务在相同的 MDM、练习谱和双曲 MDP 上运行下方命令。把 `/path/to/CustomAlbums` 替换为固定提交的只读源码。验证器先让 Rust 深检，逐一转为临时 MDC，再按导出难度核对，排除编辑器自动补编的档位。使用 Python 标准库及仓库内的纯 Python 分组规则，无需安装旧版 GUI、NumPy 和 Pillow。移除 `--native` 和 `-S` 则由安装了旧版依赖的 Python 读取，便于独立复核。

```bash
python3 -S scripts/check_upstream.py --native src-tauri/target/release/mdc /path/to/CustomAlbums Orbit.mdm Practice.mdm Test.mdp
```

需要 Python 项目依赖、.NET 8 SDK 或可构建 net8.0 的 SDK、.NET 8 运行时和上游指定提交的本地源码。使用已信任的源目录。

```bash
python scripts/check_upstream.py /path/to/CustomAlbums dist/Orbit.mdm
```

脚本校验四个源码文件的固定 SHA-256（统一换行、移除 BOM 与文件尾空白），在临时目录编译上游的 Load、ParseHeader、CalculateNoteTime、BmsId 和通道表、GetNoteData、AlbumInfo.Difficulties。构建不使用 NuGet 外部源。上游源码不包含在本项目中。切换上游版本前先审查解析路径并更新摘要，不能跳过校验。

测试使用替身提供 Unity 数学函数、数值读取、原始与处理后的数据结构和音符配置。仅用已声明的上游键构建两轨映射，0F 标为 Press、0G 标为 Mul。校验场景、难度、标题、作者、制谱者、相对音乐事件的时间、轨道编码和配对后的持续时长。raw 计入双端点，processed 已合并持续段端点，仍按两轨分别计双押。默认最大差值 3 ms，--limit-ms 可显式指定其他容差。

不加载游戏、Il2Cpp、Unity 或模组 DLL，不验证场景资源、碰撞、实际双押判定、音频设备同步或得分。此项与 Python 自检及游戏验收分开记录。

初次长曲对照使用 --limit-ms 100 收集完整偏差，未将此诊断容差当作通过标准。1,184 秒的 120、143.7、180（含变速）、191.4 BPM 样本分别最高约 0.67、7.08、6.50、9.07 ms。后三者超过 3 ms 默认门槛，原因定位到上游按 float 小节时间逐次累积。原笔记数与通道一致。

### 0.4 长曲校正

编辑器的 BeatGrid 按数学节拍显示。导出时 PlaybackClock 模拟自第 000 小节起的单精度计算、每段微秒取整及逐小节累加，选择加载器播放时最接近目标时刻的格点。读回使用同一播放时钟。内部测试覆盖 999 × 192 个格点并检查反向映射。

调整后，6 个固定测试包共 18 档，Python 与实际 C# 方法的最大时间差为 0.9072 ms。该值衡量解析器一致性。另用 9,471 个间隔 125 ms 的独立目标时刻，分别写入原格点与校正格点，读取 C# 结果后直接与目标比较。在 191.4 BPM 下平均绝对偏差由 3.7915 降到 1.6316 ms，最大值由 11.9180 降到 3.2820 ms。这里包含 192 格量化，与解析器一致性指标不同。不包含自动起音检测、设备延迟与游戏判定。

复现实验时使用至少 1,184 秒的自有测试音频包。实验只临时借用音频和封面，不改源文件。

```bash
python scripts/clock_experiment.py /path/to/CustomAlbums long.mdm --bpm 191.4
```

Studio 仅编辑自身支持的三档子集。遇到额外难度、重复谱面头、与元数据冲突的字段、排在音符之后的变速事件或不可表示的通道会停止并提示。请保留第三方原始谱包，避免在缺失扩展信息时重导出。支持范围不代表其他制谱工具或 CustomAlbums 的全部语法。

变速编辑器把小节和速度对保存到各档 grids，并记录裁剪起点 origin。旧版缺少该字段时按 0 处理。新表格的 03 通道以十六进制写入速度。用从 1.5 秒开始的测试音轨，在第 4、6 小节分别填入 142 和 91，读回确认 #00403:8E、#00603:5B，三档上游方法的最大差为 0.0066 毫秒。

## 多曲包 MDP

同一上游版本的 [LoadPack](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Managers/AlbumManager.cs) 查找一个 JSON 和以小写 .mdm 结尾的条目。[PackAlbum](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Albums/PackAlbum.cs) 后续以内部文件名读取嵌套 ZIP，所以所有 MDM 都在根目录。Studio 写入 pack.json，按 [Pack](https://github.com/MDMods/CustomAlbums/blob/6db6c3f0c8843cd50b20a686b2bb0a084d2073d5/Data/Pack.cs) 使用 title、titleColorHex 和 longTextScroll。外层 ZIP 不重新压缩曲目内容。

Studio 限制每个曲包 256 首、总输入 4 GiB、单曲 256 MiB。重名会被拒绝。独立 MDM 和曲包中的同一首歌可能由模组登记成不同标识，避免同时安装两份。内部文件名和曲包标题参与标识，改名可能影响历史成绩关联。

scripts/check_upstream.py 也接受 Studio 生成的 MDP。传入 MDP 时另校验同一提交下的 Data/Pack.cs、Managers/PackManager.cs、Managers/AlbumManager.cs、Albums/PackAlbum.cs 和 Utilities/PackExtensions.cs。对照流程使用上游 LoadPack、嵌套 LoadOne、CreatePack、PackAlbum 与 GetNestedZip。测试替身检查重复曲目标识和谱面存在性，不注册到游戏。对一个含两首三档歌曲的中文标题曲包，标题、颜色、曲目顺序、标识与六档事件均一致，解析差异最大 0.0066 毫秒。

## 0.5 Rust 读写回归

Rust 的 read_album 支持本工作室的 UTF-8、每小节 192 格、01–03 三档难度和上述事件子集。遇到有隐藏难度、未知 BMS 通道或其他网格的谱面会停止导入，避免在编辑中丢失内容。导入只含部分难度的 MDM 时，其他档位可在编辑器里预览新编排，导出默认只勾选原包支持的档位。

以 0.4.1 的 Orbit.wav、Orbit.mdc、Orbit.mdm 和 Studio-Sessions.mdp 交叉回读。0.5 生成工程后可由旧版再次导出。旧工程平移 +25 毫秒后逐音符核对三档时刻、轨道和类型。Rust 生成的单曲三档与两曲包六档用同一上游提交的 C# 方法复测，时间最大差分别为 0.0040 和 0.0079 毫秒。这是两种解析实现之间的差异，不包含从真实歌曲估计起音的误差、网格量化误差或游戏设备延迟。

复测时将 `scripts/check_upstream.py` 的第一个参数指向上文固定版本的源码目录，后面依次传入 Rust 生成的 MDM 和 MDP 文件。测试项目使用独立的临时目录与 .NET 8，不会修改游戏安装。

## 开发版预检精度

v0.5.0 对裁剪后的原始时间做统计，BMS 网格舍入可能改变两秒窗口边界。开发版在编码时保留每个落点的实际播放时刻，预检的分组、峰值位置和间隔都使用该时钟。并列峰值取最早一段。时间相对导出音轨开头，编辑器跳转时加回裁剪起点。

Linux 下对同一 Orbit.mdc 的七种密度、每种三档，逐个写出并深度回读。峰值数量不一致从 14/21 降至 0/21，全部统计字段与回读一致。与 v0.5.0 对照，21 份 BMS 数据逐字节一致。固定上游解析方法的最大差值为 0.0040 毫秒。另有裁剪、长按跨界、两秒窗口边界和手工变速测试，见 `src-tauri/tests/timing.rs`。

## 开发版长曲容量

Studio 支持的 BMS 小节编号为 001 到 999，每小节 192 格。首次越界判定取最后合法格和下一格在加载器单精度时钟上的中点，恰好等距时归入较早格。单纯按音频长度判断会误报长尾静音，也可能漏掉四舍五入到下一小节的最后一个音符。开发版逐档使用实际速度表和裁剪后完整保留的操作，按原曲秒数报告首个越界位置。

在 1,020 秒、240 BPM、每拍一个候选的循环 Orbit 样例中，三档均在第 999.000 秒首次越界。建议导出终点为 998.997 秒。手动确认后，成品三档均通过深度解码和上游固定 C# 方法对照。建议终点向下取到整毫秒，并复核所选难度，变速估计因此发生变化时会重新计算。若未找到每档都有音符的安全终点，则不提供自动套用选项。容量检查不能代替导出前的空谱、冲突和音频参数校验。

## 开发版预检数据

`mdc generate ... --dry-run --json` 与 `mdc check ... --deep --json` 对同一份成品使用相同的 `charts` 统计口径。所有时刻以导出音频开始为零点。桌面跳回工程时会加回裁剪起点。字段只进入检查结果，不写入游戏谱包。

| 字段 | 含义 |
| --- | --- |
| practice_range_ms | 开发版预检建议的练习起止点，按原曲毫秒记录，已经包含裁剪起点。普通成品校验不返回此字段 |
| objects、events、types | 操作组总数、BMS 事件总数、按头部编码计数。双押和长按各计一组两个事件 |
| peak_groups、peak_at | 以每个起点开始的半开两秒窗口内最多组数与最早出现位置 |
| buckets、bucket_seconds | 从 0 开始的固定两秒分箱，每箱统计起点，末尾静音由显示端按音频时长补齐。最高固定分箱可以小于滑动峰值 |
| air_groups、ground_groups | 各轨的头部组数。双押在两轨各计一次，长按尾部不另计 |
| hold_seconds、mash_seconds、cross_taps | 各类持续时长总和、长按内部另一轨的点按组数 |
| min_lane_gap | 同一轨道从上组结束到下一组开始的最短间隔。给出 lane、at、next、seconds，样本不足时为 null |
| dense | 至少四组、相邻起点间隔均不超过 250 毫秒的最长快段。给出 at、seconds、groups，没有则为 null |
| gap_seconds、gap_at | 已开始的操作全部结束到下一个起点的最长曲中空档。不计前奏和曲尾的静音 |

这些数字包含齿轮、爱心与音符等特殊事件。它们描述谱面结构，不能推算实际按键次数或游戏判定。连打持续时间不换算成假定的连打次数。固定两秒分箱最多覆盖 999 小节、每小节 6 秒的范围。测量和异常上限见 `src-tauri/tests/workload.rs`。

## 练习谱与上游解析

练习谱仅增加一个独立 MDM，沿用原有单档 BMS 通道。取 Orbit 大师档 3.100 至 9.250 秒，休息 547 毫秒。100% 速度一轮，50%、83%、125% 各四轮。v0.5.0 CLI 深检、旧版 Python 结构校验和上文固定版本的 CustomAlbums 解析均通过。每轮 16 个原始事件。上游解析与文件内量化时刻最大差 0.0069 毫秒。

另用合成脉冲对照四档速度下的 68 个音频起点，解码最大误差 0.049 毫秒。这个数字只度量音频与采样时间表的一致性。BMS 网格舍入、设备延迟和游戏判定要分别测量。
