# 开发指南

## 本地环境

使用 Python 3.11 以上版本、支持 libvorbis 的 FFmpeg、ffprobe 和 Git。开发推荐 Python 3.12，确保 Qt Multimedia 有匹配的后端。安装见 README。在虚拟环境内执行以下命令。

```bash
python -m pip install -e ".[gui,dev]" build
python -m pytest -q
ruff check .
ruff format --check .
git diff --check
```

tests/test_gui.py 使用 Qt offscreen 平台，缺失 PySide6 时跳过。发布前需确认没有跳过。若系统 pytest 自动加载无关插件，可设置环境变量 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1。Windows 下的 Python 命令可以改用虚拟环境内 python.exe 的完整路径。

## 代码结构

- launch.py 与 musedashcustom/__main__.py 提供统一入口。单曲和批量共用 Project。退出码 0 表示成功，1 表示至少一个转换失败，2 表示参数或校验失败。
- audio.py 调用 FFmpeg，先统一转为双声道 OGG，再从成品提取 11025 Hz 单声道浮点数组。以 512 点窗、110 点步长计算正向频谱变化。分块限制 FFT 内存。局部阈值检测候选瞬态，使用自相关峰和多个周期估计主速度。约 71–188 BPM 范围外可能出现倍速或半速误判。
- chart.py 接收按秒排序的事件元组（时间、强度、轨道）。低高频能量比例决定分轨，按分位数及最短间隔过滤。三档最短生成间隔分别为 390、235、135 毫秒。最终事件元组为（时间、轨道、双字符编码）。格式依据参见 COMPATIBILITY.md。
- album.py 管理元数据、封面和打包。生成到同目录临时文件并回读验证。允许覆盖时使用 os.replace。默认以硬链接排他创建，文件系统不支持时使用独占复制。校验器不解压到磁盘。
- gui.py 的 Loader 线程负责转码和分析，界面线程管理临时目录、编辑历史和播放器。切换歌曲前先释放旧音频源。播放时才创建音频后端。测试时不得依赖真实声卡。
- steam.py 读取常见 Steam、Flatpak、Windows 注册表及 libraryfolders.vdf，解析应用 774171 的安装目录，仅列出已经存在的 Custom_Albums。自定义路径可用另存为。

## 回归与发布

修改算法时使用 examples/demo.py 的原始合成音频，覆盖稳定低频、交替高频、密集段落。测试检查主速度与绝对时间、间隔、静音、损坏输入、容器视频、同名文件、标签、特殊事件、Steam 目录、离屏编辑、导出及损坏保护。补充真实音乐测试时请使用自行授权的样本，避免提交音频。

```bash
python -m build --wheel
python -m PyInstaller --clean --noconfirm --onedir --name MuseDashCustom launch.py
```

在目标操作系统分别执行打包。Windows 运行 dist/MuseDashCustom/MuseDashCustom.exe，Linux 运行 dist/MuseDashCustom/MuseDashCustom。分发整个目录，FFmpeg 和 ffprobe 需在 PATH 或可执行文件旁。当前 CI 目标为目录式构建，尚无 AppImage。GitHub Actions 配置位于 .github/workflows/verify.yml，运行两平台测试及打包后 CLI 冒烟检查。没有自动发布步骤。

## 本地 Git

如果项目根目录的 .git 不可写，本次交付的根工作树使用 .localgit 存储历史。运行 git --git-dir=.localgit --work-tree=. status 查看状态。也可从交付的 bundle 创建标准仓库，之后从该副本进行开发。

```bash
git clone dist/MuseDashCustom.bundle ../MuseDashCustom-dev
cd ../MuseDashCustom-dev
git log --oneline
```

后续开发优先补齐双平台游戏内验证，再考虑变速事件、可保存编辑工程、打击音试听和可选分轨模型。每项需有独立测试与兼容性记录。
