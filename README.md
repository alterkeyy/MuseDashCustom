# MuseDashCustom Studio

将本地音乐或视频制成 [MDMods/CustomAlbums](https://github.com/MDMods/CustomAlbums) 自制谱包，面向 Windows 和 Linux。桌面工作室采用 Tauri 2、React 与 TypeScript，制谱、编辑、校验和导出由桌面与命令行共享同一套 Rust 代码。默认在本地离线处理，制作谱面无需安装游戏或 Proton。

[下载 0.5.0 试用版](https://github.com/alterkeyy/MuseDashCustom/releases/tag/v0.5.0) · [使用与构建](docs/NATIVE.md) · [软件截图](#软件截图) · [格式与游戏验收](docs/COMPATIBILITY.md)

**当前开发分支为 0.6.0-alpha.2。** 下方下载仍对应 0.5.0。分档密度、局部试编、对照试听、选区跟拍、变速练习谱、保护区和批量重试可在[源码构建](#从源码构建)中使用。

![Orbit 大师谱的双轨时间轴、波形和歌曲设置](docs/images/studio-06/editor.png)

## 先试一首

下载对应平台的便携包，完整解压后启动。两版都需要安装 FFmpeg 和 ffprobe。

| 平台 | 下载 | 启动方式 | 运行环境 |
| --- | --- | --- | --- |
| Windows x64 | [ZIP](https://github.com/alterkeyy/MuseDashCustom/releases/download/v0.5.0/MuseDashCustom-0.5.0-windows-x64.zip) | 双击 `start.cmd` | WebView2 Runtime |
| Linux x64 | [tar.gz](https://github.com/alterkeyy/MuseDashCustom/releases/download/v0.5.0/MuseDashCustom-0.5.0-linux-x64.tar.gz) | 执行 `./start.sh` | WebKitGTK 4.1、GTK 3、GStreamer |

Linux 桌面已实测。Windows 包来自交叉编译，Windows 桌面实机、音响延迟和游戏内判定仍待验证。

1. 启动会生成 32 秒的 Orbit 示例。按空格播放，切换简单、困难和大师，点击波形跳转。
2. 拖入本地歌曲或点「打开」。多音轨视频、长文件截取和手动 BPM 在「工具 → 高级导入」。
3. 「歌曲」中调整曲名、作者、谱师、封面、场景和难度。「制谱」中设置密度、玩法和速度。用长按画笔在轨道上拖动即可画出持续段。
4. 保存 `.mdc` 便于继续编辑。「导出 MDM」会先检查音符和裁剪。确认后把 `.mdm` 原样放入已装好 CustomAlbums 的游戏目录下的 `Custom_Albums`。多首歌曲可打包为 `.mdp`。

## 开发版可以怎么改谱

- **直接打开文件。** 将本地文件交给 `musedash-studio`，或用 `--blank` 从空白窗口开始。多个文件按类型进入批量制谱或组包清单。
- **只重做副歌。** 选好难度，按住 Shift 在时间尺上拖出 A/B，点击「试编选区」。换个风格或密度，听一遍原谱和试编的击打提示，再决定是否应用。Ctrl+Z 可整次撤销。
- **自己打出一段节奏。** 设置 A/B 后打开「选区跟拍」，用 F 和 J 敲出空中与地面音符。支持慢放、长按、双押和节拍吸附，预览满意再应用。
- **局部校时。** 对一段手录或自动生成的音符做小幅平移和网格吸附。界面会显示移动组数、最大变化和保留原因。
- **反复练一个难点。** 在导出前检查里点击某档的「练习最密段」，也可以手选 A/B 后点击「导出练习谱」。可将当前难度慢放、加速或重复最多 12 轮，每轮留出休息时间。变速会改变音高。[练习谱示例](docs/NATIVE.md#单独练习一段)
- **保留满意的段落。** 在定位页点击「保护选区」。下次自动重制会保留本档区内的手改音符、留白和跨界长按。
- **控制不同难度的手感。** 在制谱页分别设置三档密度。导出前点密度图、最密两秒或同轨最短间隔，可回到对应位置检查。
- **先选对音轨。** 在高级导入或批量重试时试听所选片段，确认没有选到静音轨或旁白。[查看窗口](docs/images/studio-06/input-preview.png)
- **处理多首歌。** 拖入多个音视频或工程建立批次，自动编号可避开同名文件。可暂停、单独重试，或只将成功项打包。
- **核对成品。** 底栏可打开「最近谱包」。完整解码后能试听实际的选曲片段、按难度看统计，并比对两台机器上的文件校验值。
- **调整外观和按键。** 用 Ctrl+, 打开偏好设置。可选浅色、深色或跟随系统，调整初始视野、吸附和双轨键位。
- **检查音量。** 在音频页测量选段，定位峰值并对比建议增益下的试听。只有应用后才改变导出音量。
- **查找功能。** Ctrl+K 可搜索命令。工具里提供离线运行环境检查。命令行可用 `mdc doctor --json`。

## 软件截图

以下为 Linux 开发版的实际窗口，使用内置 Orbit 示例。点击截图查看原图。[旧版工作室界面](docs/images/native.png)保留供对照。

| 时间尺选区 | 局部试编与对比试听 |
| :---: | :---: |
| [![在上下轨时间尺上选择 A/B 片段](docs/images/studio-06/interval.png)](docs/images/studio-06/interval.png) | [![比较原谱和试编的上下轨、数量和击打提示](docs/images/studio-06/variation.png)](docs/images/studio-06/variation.png) |
| **F / J 跟拍录入** | **比较录入结果** |
| [![跟随原曲用 F 和 J 输入双轨按键](docs/images/studio-06/recording.png)](docs/images/studio-06/recording.png) | [![长按中穿插点按和双押的录入结果](docs/images/studio-06/record-review.png)](docs/images/studio-06/record-review.png) |
| **选区校准** | **变速练习谱** |
| [![校准前后时差与保留的音符](docs/images/studio-06/alignment.png)](docs/images/studio-06/alignment.png) | [![三轮练习的间隔、跨界提示和试听](docs/images/studio-06/practice.png)](docs/images/studio-06/practice.png) |
| **浅色时间轴** | **本机偏好** |
| [![浅色主题下的双轨编辑与波形](docs/images/studio-06/editor-day.png)](docs/images/studio-06/editor-day.png) | [![主题、时间轴和键位设置](docs/images/studio-06/preferences.png)](docs/images/studio-06/preferences.png) |
| **导出前检查** | **紧凑窗口** |
| [![三档密度、同轨间隔和曲中休息区间](docs/images/studio-06/review.png)](docs/images/studio-06/review.png) | [![800 × 580 窗口中的播放条和双轨时间轴](docs/images/studio-06/compact.png)](docs/images/studio-06/compact.png) |

## 从源码构建

准备 Node.js、Rust 1.92、FFmpeg 和 [平台依赖](docs/NATIVE.md#源码构建)，在仓库根目录执行以下命令。

```sh
npm ci
npm run native:build
```

产物位于 `src-tauri/target/release/`，包括工作室 `musedash-studio` 和命令行 `mdc`，Windows 文件带 `.exe` 后缀。开发模式执行 `npm run desktop`。只构建无界面版本可直接使用 Cargo。

```sh
cargo build --manifest-path src-tauri/Cargo.toml --locked --release --no-default-features --bin mdc
./src-tauri/target/release/mdc demo -o Orbit.mdm
./src-tauri/target/release/mdc check Orbit.mdm --deep
```

## 版本与边界

正常运行无需 Python、PySide6、Node.js 或本地 HTTP 服务。仅主动选择分轨时才会调用另装的 Demucs。支持工作室生成的 MDC v1 工程和 192 格 BMS 子集。第三方扩展通道、Boss 和隐藏难度可能无法导入。弱节拍、自由速度和高密度谱面建议逐段校对。

保留 [0.4.1 使用说明](README-0.4.md) 和旧实现用于迁移与回归。当前程序的 CLI 选项以 `mdc --help` 为准。使用有权处理的本地素材。本项目与游戏及模组作者无隶属关系。

[开发版报告](docs/STATUS-0.6.0-alpha.2.md) · [0.5.0 基线](docs/STATUS-0.5.0.md) · [发展路线图](ROADMAP.md) · [性能记录](docs/PERFORMANCE.md) · [开发记录](PROGRESS.md) · [更新日志](CHANGELOG.md)
