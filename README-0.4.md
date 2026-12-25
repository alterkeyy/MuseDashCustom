# MuseDashCustom 0.4.1 历史版本

离线将本地音乐或视频转换为 [MDMods/CustomAlbums](https://github.com/MDMods/CustomAlbums) 自制谱包。图形界面和命令行共享制谱逻辑。生成谱面无需安装游戏或 Proton。本项目与游戏及模组作者无隶属关系。

**0.4.1 本地试用版** · Linux 已完成合成音频、视频、离屏编辑和包结构测试。Windows 构建、实际扬声器播放和游戏内加载待验收。目前使用信号处理规则，复杂变速、弱节拍和自由节奏歌曲请人工复核。

![双轨编辑器](docs/images/editor.png)

[首页](docs/images/home.png) · [歌曲音频设置](docs/images/audio.png) · [制谱设置](docs/images/chart.png)

## 快速开始

需要 Python 3.11+、NumPy 1.26+ 和 Pillow 13.0.0+。桌面版另需 PySide6 6.7+，建议使用 Python 3.12。安装带 libvorbis 编码器的 FFmpeg，将 ffmpeg 和 ffprobe 加入 PATH。ffprobe 用于读取曲名和作者，可选。支持本地 FFmpeg 可解码的常规媒体文件，默认取第一条音轨。仅处理有使用权的音频和图片。

### Linux

Arch 可使用系统软件包。已有依赖时直接运行第二行。

```bash
sudo pacman -S --needed python python-numpy python-pillow pyside6 qt6-multimedia-ffmpeg ffmpeg
python3 launch.py
```

其他发行版安装 FFmpeg 和 Qt 所需系统库后，在项目根目录执行以下命令。

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install ".[gui]"
musedashcustom gui
```

### Windows PowerShell

安装 Python 和 FFmpeg，重新打开终端，进入源码目录。无需修改 PowerShell 执行策略。

```powershell
ffmpeg -version
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[gui]"
.\.venv\Scripts\python.exe launch.py
```

本分支的 start.cmd 和 start.sh 已改为启动 Tauri。需要旧版时请显式执行 python launch.py。也可以直接运行 python dist/MuseDashCustom.pyz，仍需要本地 Python 依赖和 FFmpeg。

只需命令行时可将安装目标改为 `.`。本地交付的 wheel 也可以用 `python -m pip install "dist/musedashcustom-0.4.1-py3-none-any.whl[gui]"` 安装。wheel 不包含 Python、FFmpeg 和第三方依赖。

## 环境检查

在项目根目录执行 python launch.py doctor。即使缺失 NumPy 或 Pillow，也可查看核心依赖和 FFmpeg 的 Vorbis 编解码结果。--gui 检查 PySide6 依赖，--display 额外检查是否可连接实际桌面，--audio 在独立进程检查默认音频设备，不播放声音。--json 输出不含用户名、路径和设备名称的结构化结果。退出码 1 表示至少一项必要条件未满足，可选工具缺失不影响基础转换。

首次播放会在后台探测音频设备。若超时，请检查系统默认输出、Qt Multimedia 和音频服务，修复后再点播放。编辑和导出不会等待音频服务。处理过程中可按 Esc 请求取消。长消息旁出现「详情」按钮时，按 Ctrl+I 打开可复制的完整文本。侧栏滚动时，数值或选择框需先点击聚焦才响应滚轮。

## 制作第一首歌

1. 点击「体验示例曲」，或选择并拖入音频、视频、.mdc 工程或本工具生成的 .mdm。分析完成后检查曲名、作者、场景和自动生成的波形封面。
2. 切换简单、困难、大师查看三份谱面。点击播放或按空格试听，拖动进度条定位。白线是当前时间。圆点是普通音符，线段是长按，黄色方块是齿轮。
3. 在对应轨道左键添加、右键删除。删除长按任一端点会一并删除另一端。可撤销最近 64 次音符编辑。正偏移使音符变晚，若越过歌曲边界，请调回或重新生成。重新生成会清除手动编辑。修改 BPM 调整谱面时间网格，音频播放速度保持不变。
4. 选择另存为或自动发现的 Custom_Albums 目录，导出三档。导出谱包不会清除未保存标记，退出或切歌时可以保存、放弃或取消。按 Ctrl+S 保存便携工程，保留原始转码音轨、封面、分析结果、设置与三档手动编辑。重新打开 .mdm 时读取的是最终裁剪后的内容，缺失的难度会补生成并默认取消勾选。
5. 按[游戏验收步骤](docs/COMPATIBILITY.md)检查。首次建议用随附的 32 秒合成示例，避免用未知歌曲排查加载问题。

## 组合玩法

点击「体验示例曲」，切换大师难度，将播放位置移至 10 秒附近。上轨出现长按时，下轨仍有节拍可打。紫色竖线连接双押，橙色横条代表连打。新媒体在桌面编辑器默认使用乐句轮换，CLI 默认保留基础模式。

- 「制谱」页可以单独启用延音长按、长按跨轨、双押、密集连打、齿轮、爱心与音符、幽灵与变体。调整后点击「应用风格并重新生成」，这会替换三档手动编辑。长按跨轨需要同时启用延音长按。
- 简单档以单击和收集为主，困难档增加延音、双押和外形变化，大师档可在长按间插入另一轨的击打，并将密集段落合并为连打。是否生成取决于音乐内容。
- 长按与连打可点击放置，数值框设定 0.15–12 秒。也可按住左键左右拖动绘制，松开确认。拖动已有端点可以缩短或延长。右键删除整段，另一轨单击保留。双押在任一轨添加或删除都会同时处理两轨。
- 支持自由、四分之一拍、半拍、整拍吸附。网格参考裁剪起点、全局偏移和当前难度的变速表。关闭分段变速可改用固定 BPM。上方数值按操作组统计，命令行校验按独立事件统计。

## 工作室操作

| 区域 | 操作 |
| --- | --- |
| 歌曲 | 曲名、作者、谱师、罗马音、搜索标签、场景、BPM 和偏移。标签使用中英文逗号分隔 |
| 音频 | 以秒为单位裁剪，终点 0 表示歌曲结尾。设置增益、淡入淡出和选曲试听片段。试听起点相对于裁剪后的音频，-1 自动选择 |
| 制谱 | 选择分轨风格、40%–180% 密度，点击应用重新生成。自定义导出难度与各档星级。长按、齿轮、分段变速可选 |
| 波形与双轨 | 点击或拖动波形跳转，切换 3、6、12 秒视窗。支持 12 种笔刷，按需开启节拍吸附。越界、间隔过短和长按冲突的插入会提示冲突 |
| 播放 | 主时间轴播放未裁剪的音轨，支持变速、音量、打击音、循环。音频页可试听导出处理后的选曲片段。高增益可能产生削波 |
| 批量制谱 | 选择多个媒体文件和输出目录，或向窗口拖入多个文件和目录。目录只扫描第一层，自动去重。保留每首歌的元数据与原始时长，套用风格、密度、谱师、场景和难度。跳过已有文件，可立即取消或完成当前歌曲后停止。重试只处理失败、取消及未处理项目，沿用原文件名 |
| 快捷键 | Ctrl+O 打开、Ctrl+S 保存工程、Ctrl+Shift+S 另存为、Ctrl+E 导出、Ctrl+Z 撤销、Ctrl+Shift+Z 重做、空格播放或暂停 |

裁剪和偏移仅影响导出时间范围，跨越边界的长按整组移除。建议先保存工程再导出，尤其在仅导出部分难度时。若裁剪后某档为空，调整起止时间或取消该档。工程含可播放音频，请留意分享范围。

### 从长录音中截取一首歌

在分析选项中开启「仅导入指定片段」，输入起点和时长。支持秒数、分:秒、时:分:秒和小数。例如从 1 小时 2 分 30 秒起选 3 分 10 秒，命令为 python launch.py generate concert.mkv --extract 01:02:30 03:10。片段最多 20 分钟，到源文件末尾会提前结束。实际选段至少 3 秒。

该设置只作用于随后打开的原始媒体和批量任务。导入后时间轴从 0 开始，音频页的裁剪和 --start、--end 相对于这个片段。便携工程不含片段外音频，之后想换选段需重新导入原文件。内置示例和工程回读不套用选段。

### 多音轨视频

默认读取第一条音轨。若第一条是静音或解说，在「分析选项 → 输入音轨序号」预先指定，编号从 1 开始，同样适用于批量转换。安装 ffprobe 后，多音轨文件的音频页会列出语言、标题和编码，切换时重新分析原文件。失败后保留当前谱面与选中的音轨。工程和谱包只保存最终使用的混音，无法从中恢复其他音轨。

### 不启动游戏也能核对落点

在「音频」页使用「导出当前难度的打击音试听」。它把当前难度先编译为 BMS，再用读回的事件时间合成独立的立体声 OGG。高低两种提示区分空中与地面，双押同时发声，长按有起止提示，连打用连续短音，齿轮用下滑音。所有提示由程序生成。此文件用于听节奏，未模拟游戏内判定。主音轨、工程和 MDM 均不修改，也无需可用的 Qt 播放设备。

命令行使用 python launch.py guide dist/Orbit.mdm --difficulty 3 -o listen.ogg。可用 .mdc 作为输入，默认选择大师档。输出默认为输入文件旁的「文件名-guide-难度.ogg」，存在时拒绝覆盖，可显式指定 --force。完整交付包包含 dist/Orbit-guide-3.ogg。

### 封面来源

默认使用波形封面。点击「更换封面」可选择本地 PNG、JPEG、WebP 或 BMP 静态图，还能随时恢复波形。图片限制为 32 MiB、2500 万像素，居中裁剪为 512×512 并去掉原始图片附带的元数据。更换失败时保留现有封面。

当 ffprobe 识别到音频的内嵌静态图时，可以选择「使用音频内嵌封面」。命令行用 --embedded-cover 开启，缺少内嵌封面时使用波形。它与 --cover 互斥。不会自动截取普通视频帧。

### 分析选项

默认按频谱检测。可在打开歌曲前选择 Demucs 的鼓组、人声、贝斯或其他声部，设备可选自动、CPU 或 CUDA。需要在 PATH 中安装独立的 [Demucs](https://github.com/facebookresearch/demucs) 命令，并备好 htdemucs 模型。模型首次使用可能联网下载。只有分析输入发生变化，导出的歌曲仍为完整混音。没有模型时请选择原曲。工程保存分析结果，重新打开无需模型。

分析选项还显示当前原曲的分段强度与候选 BPM 变化。它们是基于瞬态的估计，密度高不一定代表副歌。建议对照试听再决定是否启用分段变速。

### 逐小节校正变速

勾选「制谱 → 分段变速」，打开「按小节编辑变速」。第 1 小节使用歌曲页的 BPM。输入第 2–999 小节和 40–255 的整数速度，点「添加或修改」。列表显示每个变化对应的原曲位置。试听白线附近的小节会作为录入起点。可重载自动估计、清空或还原本次打开时的表格。

默认只修改预览中的难度，「应用到三档」会替换三个难度的表格。点「应用变速」后按 Ctrl+S 保存工程。主 BPM 或裁剪起点改变时会暂用自动估计，恢复原值可继续使用之前的变速表。裁剪终点之后的事件不导出。手动铺拍模式使用固定速度。

![变速小节编辑器](docs/images/tempo.png)

### 手动铺拍

弱节拍或持续单音可在导入前选择「分析选项 → 手动 BPM」，指定 BPM 后导入。此模式用等间距候选替代起音分析，仍拒绝静音。已打开歌曲也能在「制谱 → 铺拍」选择每拍 1、2、4 个候选，定位首拍后点击「取当前」。到「歌曲」页用 ÷2、×2 校正半速或倍速，点「还原」恢复本次载入值。也可跟着音乐按 Ctrl+T，至少四次后显示估值。最后回到制谱页应用。难度、密度和最小操作间隔仍会筛掉部分候选。

人工铺拍以首拍为吸附起点，禁用自动变速与自动延音推断，保留手动笔刷。选择「原始候选」恢复导入时的候选；若导入时就使用手动速度，原始候选也是等间距的。要重做音频分析需切换选项并重新导入。批处理使用「分析选项」的速度，不沿用当前编辑器的首拍位置。

## 多首歌曲组成 MDP 曲包

![曲包编辑器](docs/images/collection.png)

完整交付中的 dist/Studio-Sessions.mdp 收录两个程序合成示例。Orbit 为 120 BPM。Aurora 在第 9 小节从 128 切到 152，第 17 小节回到 128。分别提供三档，可直接打开曲包选曲检查。

点击「组曲包」或按 Ctrl+M 添加已导出的 .mdm 文件。也可以拖入多个 .mdm，或在批量任务结束后选择「收录成功项」。填写曲包标题、选择标题色、拖动调整顺序，再选择新的输出路径。文件名重复时请先改成不同的名称。移出列表不会删除源文件。

重新打开本工具的 .mdp 可选择其中一首继续编辑。导出时默认生成带 -edit 后缀的独立谱包。若需要修改合集，请在新目录还原所有歌曲，再按需重组。unpack 只接受尚不存在的目标目录。

输出 .mdp 可放到游戏的 Custom_Albums 目录。建议只安装一种副本，避免重复展示。标题和内部谱包文件名参与模组的登记标识，改名可能影响成绩关联。曲包保留完整音乐和图片，请确认使用权限。

```bash
python launch.py pack first.mdm second.mdm --title "我的歌单" --color "#b9a7ff" -o list.mdp
python launch.py check list.mdp --deep --json
python launch.py unpack list.mdp -o extracted-songs
```

## 命令行

以下示例在项目根目录运行。可将 python launch.py 换成安装后的 musedashcustom。

```bash
python examples/demo.py
python launch.py gui Orbit.wav
python launch.py gui ./Music
python launch.py generate Orbit.wav -o output --author MuseDashCustom
python launch.py check output/Orbit.mdm --deep --json
python launch.py tracks concert.mkv --json
python launch.py generate concert.mkv --track 2
python launch.py generate "song.mp4" --cover art.png --difficulty 2 --offset 35 --scene scene_02
python launch.py batch ./Music -o ./Charts
python launch.py generate song.flac --designer Alice --keywords "pop,live" --stars 2 5 8 --style alternate --density 110 --variable
python launch.py generate song.wav --start 4 --end 65 --gain -2 --fade 1 --preview 12 --length 15
python launch.py generate song.mp3 --stem drums --device cpu
python launch.py generate dist/Orbit.mdc -o output
python launch.py generate song.wav --features all --style phrases
python launch.py generate song.wav --features holds cross doubles mash
python launch.py generate ambient.wav --pulse 2 --bpm 96 --first 0.375
python launch.py batch ./Music --dry-run --json -o ./Charts
python launch.py --version
python launch.py generate --help
```

- generate 和 batch 可加 --dry-run，只在临时目录转码、分析并编译候选谱面，不创建输出目录或修改已有文件。加 --json 后每个输入输出一行 UTF-8 JSON。报告包含本地路径，分享前请删去私人信息。命令参数错误仍以帮助文字写入 stderr。
- 导入 .mdc 或本工具的 .mdm 时，使用保存的设置与谱面，制谱参数仅用于新媒体。回读 .mdm 默认使用 -edit 后缀。单曲默认在源文件旁生成同名 .mdm，-o 指定目录。默认拒绝覆盖，--force 明确允许替换目标。批量扫描一层目录，常见扩展名见 CLI 源码。自动文件名处理 Windows 保留字、特殊字符及过长名称，曲名元数据不受影响。同名不同扩展名保留原扩展名。若仍有目标重名，会按顺序追加数字后缀，避免同队列覆盖。单项失败会继续处理，最终返回非零状态。
- --difficulty 可选 all、1、2、3。--special 选择延音长按与大师档齿轮。--features 可指定 holds、cross、doubles、mash、gears、items、variants 或 all。--bpm 可指定 40 至 300。--offset 单位为毫秒。场景开放 scene_01 至 scene_05。
- 每个导入片段支持 3 秒至 20 分钟，且不能超过 999 个可用小节。静音或瞬态不足会报告错误。视频画面不会打包。默认分析完全离线。可选 Demucs 首次运行可能下载模型。
- check 只检查本工具生成的格式子集。--deep 实际解码主音轨与试听，检查时长和末尾音符。--json 输出每档操作组、事件、星级、时间与变速统计。其他工具生成的有效包也可能不符合这些规则。

## 编辑与恢复

### 保存和另存为

每次打开歌曲或工程后，首次保存会让你确认工程路径。之后 Ctrl+S 直接更新本次确认的工程。若文件在其他程序中被改动或删除，本次保存会停止。用 Ctrl+Shift+S 选择新路径。标题栏显示当前工程名，未保存状态用圆点提示。

### 恢复副本

在歌曲页勾选「保存恢复副本到指定目录」。选取私人目录后立即写入一份带随机后缀的 .mdc，之后每轮修改约一分钟后更新。后台写入不会清除手动保存标记。若文件被其他程序改动，自动更新会暂停。需要恢复时像打开普通工程一样打开这份 .mdc，再另存到正式位置。

该选项默认关闭，仅作用于当前歌曲。副本包含完整音乐与封面，切换歌曲、关闭选项或退出时保留。上次备份之后的编辑可能未写入，请用 Ctrl+S 主动保存重要进度。

### 反复试听一段音乐

![定位和区间循环](docs/images/navigation.png)

在「定位」页点击波形，再按 Ctrl+[ 和 Ctrl+] 设定 A、B 两点，间隔至少 250 毫秒。两点齐全后自动勾选区间循环，按空格播放。取消勾选可临时关闭，清除两点后可恢复整曲循环。

输入名称并按 Ctrl+B 添加书签。同一位置再次添加会更新名称。点击列表或使用 Ctrl+PgUp、Ctrl+PgDown 切换段落。最多保存 256 个书签。A/B 点与书签保存在 .mdc 中，不改变 .mdm 的音频或事件。重开后循环默认关闭。

### 仅用键盘制谱

按 Alt+E 将焦点移至时间轴。上下键切换空中和地面，左右键在自由模式下移动 10 毫秒，吸附模式下移动一格。Shift+左右跳至上一个或下一个音符。Home 和 End 跳到两端。用回车插入当前笔刷，Delete 或退格删除，Esc 取消正在拖动的操作。状态栏显示当前轨道、位置和附近音符。Ctrl+Shift+E 可在导出前查看各难度的有效内容。

### 重复段落和跨难度编辑

定位页的 A/B 范围也用于复制、上下镜像和删除。Ctrl+Shift+C 复制当前难度的区间，切换难度或移动白线后按 Ctrl+Shift+V 粘贴。复制内容只存在当前编辑器内，换歌时清空。粘贴以白线为新起点，启用吸附时对齐最近格点，保留相对秒数。发生冲突或越过曲尾时整次拒绝，避免局部写入。

选择包含 A 点、排除 B 点，允许持续段恰好在 B 点结束。切过长按或连打时需先移动边界。镜像保留地面齿轮，并互换上飘、下落与上下轨。区间编辑作为一次撤销记录。

## 项目资料

- [变更记录](CHANGELOG.md)
- [时间轴与文件边界](docs/ARCHITECTURE.md)
- [性能与音频基准](docs/PERFORMANCE.md)
- [依赖与本地文件安全](docs/SECURITY.md)

- [开发、测试与打包](docs/DEVELOPMENT.md)
- [格式依据和游戏验收](docs/COMPATIBILITY.md)
- [本地验证记录](docs/VERIFICATION.md)
- [协作规则](AGENTS.md)

### 定位需要复听的位置

![导出预检](docs/images/review.png)

预检从裁剪后保留的谱面计算连续两秒内最密集的操作组和最长内部空档。双押计一组，长按与连打的持续时间不算空档。点击对应按钮会暂停主播放、定位到该难度在原曲中的位置，方便复核。此统计用于定位，不直接给出难度评分。CLI 的 --dry-run --json 和 check --json 也返回 peak_groups、peak_at、gap_seconds 和 gap_at，时间以裁剪后的音乐起点为零。
