# MuseDashCustom Studio

将本地音乐或视频制成 [MDMods/CustomAlbums](https://github.com/MDMods/CustomAlbums) 自制谱包，面向 Windows 和 Linux。桌面工作室采用 Tauri 2、React 与 TypeScript，制谱、编辑、校验和导出由桌面与命令行共享同一套 Rust 代码。默认在本地离线处理，制作谱面无需安装游戏或 Proton。

[下载 0.5.0 试用版](https://github.com/alterkeyy/MuseDashCustom/releases/tag/v0.5.0) · [使用与构建](docs/NATIVE.md) · [软件截图](#软件截图) · [格式与游戏验收](docs/COMPATIBILITY.md)

![Orbit 大师谱的双轨时间轴、波形和歌曲设置](docs/images/native.png)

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

## 软件截图

以下截图来自 Linux 桌面版，使用内置的 Orbit 示例。点击任意截图可查看原图。

| 制谱与玩法 | 音频裁剪与试听 |
| :---: | :---: |
| [![制谱页显示空中长按、地面连打、密度和七项玩法](docs/images/native-arrange.png)](docs/images/native-arrange.png) | [![音频页设置导出区间、增益、淡入淡出和选曲试听](docs/images/native-audio.png)](docs/images/native-audio.png) |
| **导出前检查** | **紧凑窗口** |
| [![导出 MDM 前检查三档音符与最密区间](docs/images/native-inspect.png)](docs/images/native-inspect.png) | [![800 × 580 窗口中的播放条、双轨时间轴和设置](docs/images/native-compact.png)](docs/images/native-compact.png) |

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

[项目现状报告](docs/STATUS-0.5.0.md) · [发展路线图](ROADMAP.md) · [性能记录](docs/PERFORMANCE.md) · [开发记录](PROGRESS.md) · [更新日志](CHANGELOG.md)
