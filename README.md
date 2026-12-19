# MuseDashCustom

离线将本地音乐或视频转换为 [MDMods/CustomAlbums](https://github.com/MDMods/CustomAlbums) 自制谱包。图形界面和命令行共享制谱逻辑。生成谱面无需安装游戏或 Proton。本项目与游戏及模组作者无隶属关系。

**0.1.0 试用版** · Linux 已完成合成音频、视频、离屏编辑和包结构测试。Windows 构建、实际扬声器播放和游戏内加载待验收。目前使用信号处理规则，复杂变速、弱节拍和自由节奏歌曲请人工复核。

## 快速开始

需要 Python 3.11+，建议 3.12。安装带 libvorbis 编码器的 FFmpeg，将 ffmpeg 和 ffprobe 加入 PATH。ffprobe 用于读取曲名和作者，可选。支持本地 FFmpeg 可解码的常规媒体文件，取第一条音轨。仅处理有使用权的音频和图片。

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

只需命令行时可将安装目标改为 `.`。本地交付的 wheel 也可以用 `python -m pip install "dist/musedashcustom-0.1.0-py3-none-any.whl[gui]"` 安装。wheel 不包含 Python、FFmpeg 和第三方依赖。

## 制作第一首歌

1. 选择音频或视频，也可拖入文件。分析完成后检查曲名、作者、场景和自动生成的波形封面。
2. 切换简单、困难、大师查看三份谱面。点击播放或按空格试听，拖动进度条定位。白线是当前时间。圆点是普通音符，线段是长按，黄色方块是齿轮。
3. 在对应轨道左键添加、右键删除。删除长按任一端点会一并删除另一端。可撤销最近 64 次音符编辑。正偏移使音符变晚，若越过歌曲边界，请调回或重新生成。重新生成会清除手动编辑。修改 BPM 调整谱面时间网格，音频播放速度保持不变。
4. 选择另存为或自动发现的 Custom_Albums 目录，导出三档。编辑状态仅保留在内存中，本版不能重新打开已导出的谱包编辑。
5. 按[游戏验收步骤](docs/COMPATIBILITY.md)检查。首次建议用随附的 32 秒合成示例，避免用未知歌曲排查加载问题。

## 命令行

以下示例在项目根目录运行。可将 python launch.py 换成安装后的 musedashcustom。

```bash
python examples/demo.py
python launch.py generate Orbit.wav -o output --author MuseDashCustom
python launch.py check output/Orbit.mdm
python launch.py generate "song.mp4" --cover art.png --difficulty 2 --offset 35 --scene scene_02
python launch.py batch ./Music -o ./Charts
python launch.py generate --help
```

- 单曲默认在源文件旁生成同名 .mdm，-o 指定目录。默认拒绝覆盖，--force 明确允许替换目标。批量扫描一层目录，常见扩展名见 CLI 源码。同名不同扩展名保留原扩展名。单项失败会继续处理，最终返回非零状态。
- --difficulty 可选 all、1、2、3。--special 启用实验性长按与大师档齿轮。--bpm 可指定 40 至 300。--offset 单位为毫秒。场景开放 scene_01 至 scene_05。
- 仅支持 3 秒至 20 分钟，且不能超过 999 个可用小节。静音或瞬态不足会报告错误。视频画面不会打包。没有联网下载、AI 分轨或原作素材。
- check 只检查本工具生成的格式子集。其他工具生成的有效包也可能不符合这些规则。

## 项目资料

- [开发、测试与打包](docs/DEVELOPMENT.md)
- [格式依据和游戏验收](docs/COMPATIBILITY.md)
- [本地验证记录](docs/VERIFICATION.md)
- [协作规则](AGENTS.md)
