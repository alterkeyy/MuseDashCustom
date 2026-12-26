# MuseDashCustom Studio 0.6.0-alpha.1

本页对应开发分支。GitHub 的 v0.5.0 试用包不含下文标为开发版的功能。

## 运行

Linux x86-64 试用包解压后在目录中执行 `./start.sh`。Windows 版使用 `start.cmd`。请先完整解压，保留随附的 `WebView2Loader.dll` 与程序在同一目录。桌面程序和命令行分别为 `musedash-studio` 和 `mdc`，Windows 加 `.exe`。应用会优先使用可执行文件旁边的媒体工具，然后查询 PATH。请只在可信目录下运行。

- 准备带 libvorbis 编码器的 ffmpeg 和 ffprobe。命令行执行 `ffmpeg -version` 和 `ffprobe -version` 检查安装。桌面和 CLI 使用同一套本地工具。
- Linux 桌面需要 GTK 3、WebKitGTK 4.1、GStreamer 以及 Ogg、Vorbis 插件。Arch 可安装 `webkit2gtk-4.1 gtk3 gst-plugins-base gst-plugins-good ffmpeg`。不同发行版的 glibc 版本可能不兼容，必要时从源码构建。
- Windows 桌面使用 WebView2 Runtime，加载器 DLL 不含运行时。Windows x64 交叉编译版只在隔离的 Wine 环境验证过命令行读取示例单曲与曲包。若视频或音频有多条音轨，从工具菜单进行高级导入。测试素材不需要联网。
- 每次启动在临时目录生成 Orbit 示例。可直接编辑、保存、导出。程序不会修改游戏或 Steam 安装目录。CustomAlbums 的安装和游戏配置由用户管理。

### 开发版环境检查

在「工具 → 运行环境检查」里检查临时目录、FFmpeg 和 ffprobe。工作室会在临时目录编码并重新解码 250 毫秒的双声道静音，单独显示 WebView 声明的 Vorbis 支持。它不播放声音，也不会扫描个人曲库、启动 Demucs 或判断游戏是否已安装。复制结果只包含平台、版本和检查状态，不带本地路径或外部工具日志。

缺少 FFmpeg 时可直接从启动失败页面检查。修复或替换程序旁的媒体工具后点「重新检查」，再点「重试示例」。若修改了系统 PATH，请先重启应用。缺少 ffprobe 会影响标签、内嵌封面和多音轨列表，仍可尝试按序号导入。

无界面环境运行 `mdc doctor --json`。核心检查失败时返回非零退出码，缺少可选的 ffprobe 单独报告。结果不包含扬声器和窗口检测。

## 制作一首歌

打开或拖入有权处理的本地音频、视频、MDC、MDM 或 MDP。FFmpeg 支持的常规媒体可用，默认取第一条音轨。片段长度为 3 秒到 20 分钟。高级导入可指定音轨、截取起点与长度。节拍不足时可指定 40–300 BPM 人工铺拍，静音文件会被拒绝。

默认从原曲提取起音。可选 Demucs 必须另装并提供 `demucs` 命令与 htdemucs 模型。首次分轨可能由 Demucs 下载权重。模型只参与候选起音分析，导出使用导入的完整混音。无模型时可直接选原曲。

| 工作区 | 用法 |
| --- | --- |
| 歌曲 | 配置标题、作曲者、谱师、场景、标签、罗马音、三档星级及导出难度。点击封面可换图，支持 PNG、JPEG、WebP、BMP，按中心裁成 512 × 512 |
| 音频 | 设置裁剪、增益、淡入淡出和选曲试听。结束填 0 到曲末。试听起点相对裁剪后的音频，-1 自动选段，时长 1–60 秒。上方播放条始终播完整原曲 |
| 制谱 | 调节风格、密度和七种玩法。跟拍敲击至少四次估算 BPM。重新生成会替换三档谱面，可撤销。只需校准时用「平移三档」，正数延后，负数提前。越界对象不导出 |
| 定位 | 设置间隔至少 250 毫秒的 A/B 点，循环、复制、粘贴、镜像或删除区间。允许跨难度粘贴。编辑区间不允许切断长按或连打。书签、循环点只写入 MDC |
| 工具 | 高级导入、恢复副本、导出校对音频、批量制谱、多曲包和深度校验 |

点击波形跳转。滚轮移动视野，Ctrl 加滚轮调整缩放。音符选择后可拖动换轨，拖长按尾部修改终点。长按与连打可以用画笔拖出，单击绘制默认一拍。右键或 Delete 删除整组。切换歌曲、关闭窗口前可保存、放弃或返回。操作历史只保存在内存中，最多 50 步，还受总音符数量限制。

空格播放与暂停，左右键选择相邻音符，Shift 加左右键每次微调 10 毫秒。Ctrl+Z / Ctrl+Y 撤销与重做，Ctrl+O 打开，Ctrl+S 保存工程，Ctrl+E 导出预检。

开发版按 Ctrl+K 打开工具搜索。可输入「长按」「分轨」「书签」「FFmpeg」或常用命令的英文名，用上下键选择，Enter 执行，Esc 关闭。按 Ctrl+/ 查看快捷键。鼠标悬停或键盘聚焦常用按钮时会显示操作说明。工具搜索在本地运行，不会上传输入。

开发版按 M 可静音，再按一次恢复上次音量。定位页设置 A、B 后会自动循环，按 L 可以暂时越过 B 点继续播放，保留两个标记做复制或调整。再按 L 重新启用。音量和循环开关不改变工程，标记会随 MDC 保存。重新打开带完整 A/B 区间的工程后默认恢复循环。键盘焦点在输入框或设置标签时，方向键按该控件的规则工作。

在「定位 → 时间书签」记录当前位置。若同一毫秒已有书签，工作室会定位到对应行并保留原名。用铅笔按钮改名，回车确认，Esc 取消。离开定位页前可撤销最近一次书签删除。书签与音符编辑的撤销历史相互独立。

### 为每档设置密度

在「制谱 → 编排风格」中切换到「分档」，分别调整简单、困难和大师的百分比，范围均为 40% 至 180%。也可选择舒缓（60 / 80 / 100）、循序（80 / 100 / 120）或进阶（120 / 140 / 180）。切换成分档时默认沿用统一值。选预设后仍可微调。点击「重新生成三档」应用，会重新编排三个难度，支持撤销。星级控制游戏中显示的难度标记，密度影响实际候选筛选。

命令行示例为 `mdc generate song.mdc --level-density 80 100 120 -o steps.mdc`。使用 `--density 100` 可清除独立设置，重新按统一值制谱。两种参数互斥。只导出某一档时用 `--difficulty`，不会自动更改编排密度。密度控制可接受的最短间隔和起音筛选门槛。长按、连打与候选数量都会影响最终组数。

### 在时间尺上选择区间

按住 Shift 在双轨上方的时间尺拖动，可从左往右或从右往左选择 A/B 区间。边界按当前网格吸附，选择「不吸附」可自由定位。松开后自动切到定位页，播放头停在 A 点。区间不足 250 毫秒会保留原标记。时间尺上直接点击只跳转。波形获得键盘焦点后，方向键跳转 1 秒，配合 Shift 跳转 5 秒，Home 或 End 到达两端。

拖动长按或连打时，时间尺显示起止时刻和持续时间。越过曲尾、持续时间不足 80 毫秒或端点间隔不足 60 毫秒时显示提醒。部分跨轨冲突仍由 Rust 在松开时判断。拖动中按 Esc 可取消本次操作。

### 保留手工修改

选好难度和 A/B 范围，在定位页点「保护选区」。金色边线表示本档受保护的时间段。自动重制保留区内的音符、空白、跨界的长按与连打，以及保留长按中的跨轨点按。手动画笔、删除、镜像和粘贴仍然有效。保护区会跟随整体校准移动。清除 A/B 点不会删除保护区。

相邻或重叠的保护区自动合并，每档最多 256 段。点击列表中的时间可重新选中，点击开锁图标解除。添加、合并与解除均可撤销。保护信息保存在 MDC，导入导出的 MDM 只能恢复当时的音符。

```sh
./mdc protect song.mdc --level 3 --range 0:45 1:15.5 -o verse.mdc
./mdc check verse.mdc --json
./mdc generate verse.mdc --level-density 80 100 120 -o remake.mdc
./mdc protect remake.mdc --level 3 --remove 1 -o unlocked.mdc
```

`--range` 接受秒数或分秒时间。`--remove` 使用本难度按时间排序、从 1 开始的编号。检查结果中的 `protected_ranges` 为当前校准下的毫秒范围。

### 试编一个难度或一段副歌

1. 在主时间轴选择难度。只想改一段时，按住 Shift 在时间尺上框选，点击「定位 → 试编选区」。想比较一整档时使用「制谱 → 试编当前档」。若有全局参数待应用，先还原或重新生成。
2. 改变本次的密度、编排风格和玩法，点击「预览变化」。预览比较编辑谱面，显示新增、替换、移除的组数和首次变化附近最多 8 秒。修改预览参数后需要重新计算。
3. 确认后应用到选区或当前档。保护区、跨界持续段、其他难度和全局参数保持不变。按 Ctrl+Z 可一次撤销整次试编。预览、取消或无变化的方案不增加撤销记录。
4. 另存 MDC 保留结果。试编相当于一次手工编辑，后续重制三档前可以保护这段。导出前检查会展示量化到 BMS 后的时间。

有变化时可在缩略图下点击「原谱」或「试编」试听同一段音乐。首次播放每一版才在本机叠加双轨击打、长按收尾和连打提示。切换版本从片段起点播，点击当前版本可暂停或继续，也可拖动进度条。两张图共用播放头。更改方案、取消或应用会停止试听并释放两份缓存。对比使用编辑时刻和原曲音量，最终校对请使用「工具 → 导出校对音频」听取量化后的时间。

```sh
./mdc vary song.mdc --level 3 --range 0:08 0:20 --density 60 --style alternate --features none --dry-run --json
./mdc vary song.mdc --level 3 --range 0:08 0:20 --density 60 --style alternate --features none -o selected.mdc
./mdc generate selected.mdc -o selected.mdm
```

省略 `--range` 时试编整个指定难度。未指定的设置沿用该档原参数。`--features none` 仅保留基础点按和重击，`--features all` 允许全部玩法，仍受当前难度、起音、持续音和间隔限制。没有合适的候选或选区完全受保护时保留原谱。

### 工程与恢复

保存 MDC 会写入工程 JSON、原始转码音轨和封面，不保存本机目录。可在制谱参数尚未应用时存草稿。导出前需要重新生成或还原参数。保存时先在同目录构建临时文件、回读，再发布。默认拒绝覆盖。导入 MDM 后请另存。开发版在确认覆盖后再次检查目标。若文件已变，请先保留外部版本，再把当前编辑另存为新的文件名。

开发版在系统文件选择器打开期间暂停工作室内的编辑。选择位置期间如果有延迟到达的修改，会取消这次保存并保留修改提示。若写入开始后才发生变化，新内容仍显示未保存。成功保存后底栏显示本次写入的 MDC 文件名。导出 MDM、校对音频或写入恢复副本不会清除未保存提示。

「工具 → 启用恢复副本」需要选择一个新 MDC 文件。先写入一次，之后编辑停止约 60 秒且工作室空闲时更新。外部文件大小或修改时间变化会停止自动保存。关闭恢复或成功切歌时保留已写入的副本，重开该文件即可恢复。副本含完整歌曲，请选用私有目录。手动保存、快照和谱包导出分别计状态。

### 重开制谱草稿（开发版）

- 「草稿已保存」表示文件已写入。「制谱参数待应用」表示当前音符尚未按新设置生成。这两种状态可以同时出现。
- 手动保存与恢复副本均可记住上次生效的参数。「制谱 → 还原制谱参数」只还原速度、铺拍、首拍、密度、风格和玩法。校准偏移、手改音符、曲名、裁剪与书签保留。将控件手动改回原值也能解除待应用提示。
- 旧版草稿可能没有记录原参数。可选择「沿用旧谱与已存参数」，保留音符并使用文件中的参数，随后检查拍点。也可选择「重新生成三档」。两种操作都可以撤销。
- 命令行用 `mdc check song.mdc --json` 查看 `unapplied` 与 `can_restore`。`mdc generate song.mdc --draft restore -o restored.mdc` 保留现有谱面并还原原参数，`--draft apply` 按草稿参数重新生成三档，`--draft keep` 只适用于缺少原参数的旧草稿。未明确处理时仍可另存为工程，导出 MDM 前必须解决待应用设置。

### 导出与校验

- 预检会报告音符数量、持续段、双押、最密区间和裁掉的事件数。裁剪遇到跨界长按会整组排除，另一轨独立单点仍按时间保留。
- 开发版在同一窗口比较各档的密度。每档使用相同纵轴，按两秒分组，长曲缩略显示时保留每段的最高分箱。白线标出滑动两秒窗口的最密起点。点击图中位置可跳转，也可以聚焦密度图后用左右键移动两秒，回车定位。裁掉前奏时会换算回原曲时间。
- 点击「最密 2 秒」「同轨最短」「最长间歇」或详情中的「最长快段」回到对应难度。详情显示长按与连打总时长、跨轨点按和两轨分布。数值来自量化后的谱面，定义见[预检数据](COMPATIBILITY.md#开发版预检数据)。
- 分段变速支持手工编辑当前难度或自动估计。用十进制填写小节和 BPM，每行一组。手工表绑定当前起始 BPM 和裁剪起点，改变这两项后自动重估。启用固定人工铺拍时使用固定速度。
- 校对音频根据实际编码后回读的 BMS 位置叠加提示音，支持长按释放和密集连打。校对文件独立于游戏用的 MDM。
- 工具中的批量制谱逐个转换，失败不终止整个批次，不覆盖同名文件。可将成功曲目合为一份 MDP。多首现成 MDM 可一并拖入。MDP 最多 256 首，总输入 4 GiB。
- 将生成的 MDM 或 MDP 原样放在游戏安装目录的 `Custom_Albums` 中。Linux 注意大小写。导入支持工作室的 192 格 BMS 子集，暂不支持任意第三方 BMS 扩展、隐藏难度、Boss 和场景切换。
- 检查结构、解码成功和上游解析器验证不能保证游戏能加载所有场景和玩法。当前尚缺 Windows 本机、游戏内判定、真实扬声器输出及 Demucs 真模型验收。

### 批量处理与失败重试（开发版）

1. 打开「工具 → 批量制谱」，或把多份媒体和工程一起拖进工作室。若一次拖入的全是 MDM，会直接进入曲包打包。可在批量页继续添加或移除文件，再选择输出目录。
2. 新音视频默认分析第一条音轨。勾选「新媒体采用当前编排和难度」会复制当前已生效的风格、密度、玩法、变速模式、难度、星级、场景和谱师。每首仍单独分析速度和起音，保留自己的歌名与作者。不会套用当前工程的剪裁、偏移、首拍或分轨。输入 MDC 和 MDM 时保留其原有谱面。
3. 同名文件默认保留，冲突项列入未完成。启用自动编号后，新文件使用 `歌曲 (2).mdm` 等未占用的名称。可选择「完成本首后停止」或「立即停止」。若当前文件已经完成写入，会记为成功。
4. 在结果中单独重试某一首，或点「重试未完成」。可以先修复同一位置的源文件、更换输出目录或启用编号。重试沿用本批次最初的编排选项，成功项保持原顺序与原位置。可以把成功项直接打包。
5. 关闭结果窗口后可从「工具 → 上次批量结果」返回。列表只存在于这次工作室会话中，开始新批次、清除列表或退出程序会忘记列表，已生成的文件保留。发生中断后请重新选择尚未完成的输入。不会自动扫描文件夹。

## 命令行

在二进制所在目录执行。Windows PowerShell 将 `./mdc` 改成 `.\mdc.exe`。输出文件默认禁止覆盖，明确传入 `--overwrite` 或 `--force` 才可替换。生成支持输出目录、MDM 或 MDC 文件。命令行的 `--dry-run` 仍会在私有临时目录中执行解码和编译。

```sh
./mdc demo -o example.mdc
./mdc generate example.mdc -o example.mdm --offset 10
./mdc check example.mdm --deep --json
./mdc guide example.mdc --level 3 -o review.ogg
./mdc probe video.mkv
./mdc generate video.mkv --track 2 --extract 0:30 90 --stars 2 6 9 --features all -o charts
./mdc generate song.flac --bpm 150 --pulse 2 --first 0.4 --dry-run
./mdc batch song.flac video.mkv -o charts
./mdc batch a/song.wav b/song.flac -o charts --numbered --json
./mdc pack example.mdm second.mdm --title "My Set" -o set.mdp
./mdc probe set.mdp
./mdc generate set.mdp --member example.mdm -o restored.mdc
```

对已有工程单独调整偏移会平移三档。指定风格、手动铺拍、首拍、密度或玩法时将重排谱面。批次有失败时命令行返回非零并输出逐项结果。完整参数见 `mdc generate --help`。

## 源码构建

以下步骤在源码仓库根目录执行。使用 Rust 1.92、Node.js 22.12+ 或 24、npm 和上述媒体工具。Windows 需要 MSVC C++ 构建工具与 Windows SDK。Linux 需 C/C++ 编译工具、pkg-config 及 WebKitGTK 4.1、GTK 3、OpenSSL、librsvg、libxdo 和 AppIndicator 的开发包。Ubuntu 24.04 依赖清单见仓库的 `.github/workflows/native.yml`。

```sh
npm ci
npm run desktop
```

开发命令会启动 Vite 和桌面窗口。单独打开 Vite 页面没有 Tauri IPC 和系统对话框。正式构建使用 `npm run native:build`，输出目录为 `src-tauri/target/release`。发布构建将静态资源编进应用。无界面构建无需 Node 和 WebKit。

```sh
cargo build --locked --manifest-path src-tauri/Cargo.toml --release --no-default-features --bin mdc
npm run build
npm run format:check
cargo fmt --manifest-path src-tauri/Cargo.toml --check
cargo test --locked --manifest-path src-tauri/Cargo.toml --no-default-features
cargo test --locked --manifest-path src-tauri/Cargo.toml
cargo clippy --manifest-path src-tauri/Cargo.toml --locked --all-targets -- -D warnings
```

Linux 桌面回归另需 WebKitWebDriver、xvfb-run、xauth、xdotool 和中文字体。先构建发布版，再执行 `npm run test:desktop`。脚本使用私有虚拟显示器，操作系统选择器和独立临时目录，输出截图路径与播放时动画回调间隔。它不测扬声器延迟。

从干净提交执行 `npm run release:native -- dist/新目录`，写入当前平台桌面和 CLI、示例、校验文件、压缩包及源码。需要本地 Git 历史时加 `--history`。旧版 Python 的 `scripts/release.py` 仍单独维护。发布脚本只在本地打包。


### Linux 交叉构建 Windows x64

需要 x86_64-pc-windows-gnu 标准库与 MinGW-w64 GCC、binutils 和头文件，在 PATH 下确认 `x86_64-w64-mingw32-gcc` 和 `x86_64-w64-mingw32-windres` 可用。手工交叉编译前先构建前端，命令如下。

```sh
npm run build
cargo build --locked --manifest-path src-tauri/Cargo.toml --target x86_64-pc-windows-gnu --release --features custom-protocol
```

Linux 上带齐两套工具后，执行 `npm run release:native -- dist/新目录 --windows-gnu`，还需 zip 与 unzip。交付脚本从 Cargo 的本次构建元数据获取匹配的 WebView2Loader.dll，两个包共用本地 Linux 引擎生成并校验的 Orbit。Windows 原生构建与交叉构建仍需在目标机器复核。

## 开发分支新增的容量提示

工作区显示当前所选导出难度的末音小节。出现「超出 999 小节」时，可点击提示定位越界音符，或检查建议的裁剪终点。接受后只会调整导出设置。原曲、工程音符和手工变速表都会保留。若原试听起点已不在新区间，工作室会在确认前提示恢复自动选段。音频页的结束秒数设为 0 可恢复到原曲末尾。

命令行可用 `mdc check song.mdc --json` 查看 `capacity.levels` 下的 `last_bar`、`first_overflow` 和 `limit_end`。位置均以原曲开头为零。若有可用的 `capacity.suggested_end`，可自行将其传给 `mdc generate song.mdc --end 秒数 -o song.mdm`。MDC 可保存待编辑的草稿，结构检查成功不代表全部难度都可导出。
