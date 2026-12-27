# 开发指南

## 原生工作室开发入口

依赖、命令和交付步骤见 [Tauri 工作室](NATIVE.md#源码构建)，模块边界见 [架构](ARCHITECTURE.md)。先构建 `web/dist` 再做桌面目标检查，独立命令行不需要前端资源。提交 `Cargo.lock` 和 `package-lock.json`，不提交构建产物。默认检查 Ubuntu，手动运行时可选 Windows。原生工作流为 `.github/workflows/native.yml`，本地运行不代表托管 CI 已通过。

## 校验版本与本地交付

同步修改 `package.json`、`package-lock.json`、`src-tauri/Cargo.toml` 和 `src-tauri/Cargo.lock` 中工作室自己的版本号。Tauri 配置没有单列版本时采用 [Cargo 版本](https://v2.tauri.app/reference/config/#version)，不要额外维护一份易漂移的数字。运行 `npm run check:version` 和 `npm run test:release`。旧版 Python 保留独立版本线。

从干净提交打包。示例命令在仓库根目录执行，目标目录必须尚不存在。用 Python 3.11 以上的标准库校验完整目录，无需运行其中的程序。

```sh
npm run release:native -- dist/checkpoint
python3 scripts/verify_native.py dist/checkpoint --commit "$(git rev-parse HEAD)"
```

交付脚本先核对版本，构建完成后复查工作区和提交号。再检查本地 CLI 完整版本与编解码环境，创建示例工程、三档单曲、大师档练习谱和校对音频。两份 MDM 的深检报告随 BUILD.json 保存，附带的图片仅来自手册明确引用的相对路径。打包后检查压缩包目录，使用 `--history` 时额外运行 `git bundle verify`。默认不附历史。产物中的 `build_environment` 指构建机环境，交叉编译不等于目标平台已通过试听。

独立校验器对照内外两层 SHA-256 清单、源码版本及提交号、各平台示例、文件类型、压缩包成员和解压目录。它不解压用户文件，也不验证发布方身份。对外传递时仍需经可信渠道核对来源。原生打包脚本不会推送仓库、创建标签或发布 Release。

## Arch Linux 交付

Linux x64 发布脚本使用 GNU tar，映射 Rust 编译路径并从本地锁定依赖生成第三方许可清单。首次打包前先用 npm ci 和原生构建准备依赖。公开包不附 Git 历史。保持发布目录只含校验器认可的文件，Arch 包单独存放。以下命令用普通用户执行，示例中的交付目录已通过上一节的校验。

```sh
archive="$PWD/dist/checkpoint/MuseDashCustom-1.0.0-linux-x64.tar.gz"
recipe="$PWD/dist/arch-1.0.0"
bash packaging/arch/build.sh "$archive" "$recipe"
bash packaging/arch/verify.sh --smoke "$recipe"/*.pkg.tar.zst
```

build.sh 通过 prepare.sh 生成配方，并离线调用 makepkg。公开二进制包的 .BUILDINFO 只保留打包工具与直接依赖的实际版本，不含整机软件列表。这是本机打包，未经过洁净 chroot。AUR 用户构建时使用各自的 makepkg 设置。

verify.sh 可追加旧包绝对路径检查升级和回退。省略旧包时使用合成历史夹具。脚本使用隔离的 pacman 根目录，不执行系统钩子。只对可信的新包使用 --smoke。公开分发前检查归档属主、.BUILDINFO、.PKGINFO 和二进制中的本地路径。发布后从公开 URL 下载并复核 SHA-256。AUR 仓库仅提交 PKGBUILD、.SRCINFO 和配方 LICENSE。

## 实机验收套件

先校验便携目录。用本次构建的可信 CLI 和工作区的 Python 3.11 以上环境运行下例。NumPy 只用于仓库自带的合成曲 Aurora。实际制谱、变速、打包与深检均由 Rust CLI 执行。不要把来历不明的可执行文件交给脚本。

```sh
python3 scripts/playtest_kit.py --binary src-tauri/target/release/mdc --product dist/checkpoint/MuseDashCustom-1.0.0-linux-x64 --output dist/Playtest.zip
```

脚本从已校验的构建中复制 Orbit，生成 Aurora 的三档谱面并核对两处变速，再打包为原样嵌入两首单曲的 Studio-Sessions.mdp。按两平台生成 18 行待验收记录。脚本不读取 Steam 路径，不覆盖已有 ZIP。实际使用同一次构建的文件，独立重生成的 Vorbis 容器可能有不同摘要。

## 实窗和回归测试

交付复测分两层。用第一条命令核对原有 8 种格式及 6 种信号处理组合。第二条只用 Python 标准库、可信的本地 mdc、ffprobe、FFmpeg 和内置 Orbit，复核真实视频流、音轨编号、截取、内嵌封面与文件摘要。

```sh
python3 scripts/media_matrix.py --full --native src-tauri/target/release/mdc
python3 -S scripts/media_extra.py --binary src-tauri/target/release/mdc
```

补充检查覆盖 MP4、WebM、MKV、MOV、TS、FLV 视频，以及 ALAC、AC3 六声道、WMA、AAC、8 kHz ADPCM、192 kHz PCM 和带 PNG 封面的 MP3 与 M4A。使用 `--formats mp4 webm` 可选择子集。生成测试文件需要本机 FFmpeg 对应编码器（例如 libx264 和 libvpx）。没有相应编码器会得到失败记录，需区分测试素材生成失败与应用导入失败。两个脚本都不扫描个人曲库。

Rust 单元测试使用合成样本，`src-tauri/tests/workflow.rs` 实际调用 FFmpeg 并校验 ZIP、OGG、MDC、MDM 和 MDP。更改事件编码还需执行 [固定源码解析回归](COMPATIBILITY.md)。Linux 桌面测试需要 Xvfb 与 WebKitWebDriver，运行 `npm run test:desktop`，切勿把自动输入脚本指向个人桌面。

运行 `npm run test:startup` 会在独立临时目录复制已构建的 Linux 工作室，放入两个不可执行的测试文件，核对环境故障提示、检查结果隐私、移除测试遮挡后的重试以及示例重新打开。不会改动主机的 FFmpeg 安装。

运行 `npm run test:drafts` 会在同样的独立窗口保存待应用的草稿、重新打开并还原。脚本用 Python 标准库在私有临时目录构造一份缺少原参数的旧版文件，验证用户明确选择与撤销。

用 `npm run test:tools` 检查中文搜索、键盘选择、焦点提示和最小窗口。用 `npm run test:files` 验证系统选择器取消、延迟编辑、磁盘标题、另存后文件名、放弃修改提示及导出取消。上述用例依赖桌面和 CLI 两个程序在同一构建目录。

用 `npm run test:layout` 检查 780 × 560 最小窗口、响应式断点前后、默认尺寸及 1920 × 1080 的控件边界和画布像素。Linux 双倍缩放检查使用 `GDK_SCALE=2 xvfb-run -a -s "-screen 0 3000x1920x24 -nolisten tcp" node scripts/test-layout.mjs`。检查日志实际报告的缩放比例。

用 `npm run test:timeline` 验证键盘移焦、波形定位、长按预览、拖动冲突和 Esc 取消，以及反向拖动选择 A/B。时间轴输入处理见 `Timeline.tsx`，画布绘制见 `timelineCanvas.ts`，编辑有效性最终由 Rust 校验。

用 `npm run test:review` 验证导出检查中的密度图、同轨间隔、密集段、可用间歇与裁剪换算。统计统一由 `workload.rs` 从量化事件生成。界面只做显示、缩略和原曲定位。

用 `npm run test:variation` 验证单档和选区试编、无变化提示、取消、过期预览、确认和一次撤销。Rust 的 `variation.rs` 在原曲上计算候选，`protection.rs` 以原组优先处理保护区和选区边界。桌面只传回预览摘要和局部缩略图，完整候选由当前会话持有。应用时按预览序号消费一次，其他前台请求取消旧候选。后台时间网格计算不影响预览。

用 `npm run test:video` 核对无音轨 MP4 和延迟 2.5 秒的 MOV 第二音轨。与 `npm run test:import`、`npm run test:batch-import` 一起验证手动编号、失败调整、截取试听和原工程保留。

用 `npm run test:practice` 验证空选区说明、受保护选区、修改参数后失效、试听、取消选择器、独立单曲回读与撤销。Rust 的 `tests/practice.rs` 对照采样时钟和量化时刻，另测容量和覆盖。

用 `npm run test:recording` 在专用 Xvfb 中验证选区跟拍。WebKitWebDriver 在交叠按键时可能丢失第一键的松开事件，测试通过 xdotool 向隔离窗口发送真实的 F/J 按下与松开。检查失焦、慢放、长按中穿插点按、双押、提前停止、试听及整段撤销。仅使用虚拟输出，不检验实际听觉延迟。

用 `npm run test:preferences` 检查主题预览和取消、重载后保留、局部存储失败、键位交换以及最小窗口。用 `npm run test:tools` 检查首次载入失败后仍可保存。前端测试还会检查主题中常见文字与背景组合的对比度，按照 [WCAG 对比度说明](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)将目标设为至少 4.5。它不能代替屏幕阅读器、显示设备和完整界面的验收。

用 `npm run test:recovery` 检查恢复副本。测试保留真实的 60 秒空闲计时，再验证手动更新、外部覆盖、最小窗口的暂停提示、取消与重新选址。连续 5 分钟上限和不重置编辑时刻的逻辑还会在 `npm run test:web` 中独立测量。

用 `npm run test:import` 验证初次导入错误、截取范围和手动 BPM 校验、选项保留、改选第二音轨及 MDM 深度回读。用例只在私有测试目录模拟 ffprobe 不可用，再手填音轨导入。分轨只检查选项，不调用模型。

用 `npm run test:batch-import` 验证双音轨素材的错误恢复和批量响度调整，检查旧结果文件的内容和修改时间未变。用 `npm run test:batch` 在私有目录测试三项批次、停止、重试、同名保护及打包。GTK 驱动只在 Xvfb 会话中运行，测试窗口的 HOME 和 XDG 各目录指向独立临时目录。Rust `Queue` 持有上次任务及参数，重试必须引用最新批次编号，不能指定已完成的行。

用 `npm run test:drop` 验证 GTK 的真实 URI 拖放事件。该 Linux 测试额外依赖系统 `/usr/bin/python3`、PyGObject 和 GTK 3 类型库。拖放源只提供这次测试新生成的临时文件。单份打开、多份单曲打包、混合媒体入队以及拖入过程中弹出工具菜单分别验收。

额外的 50 项离线矩阵耗时较长，单独执行 `cargo test --manifest-path src-tauri/Cargo.toml --release --locked --no-default-features --test queue -- --ignored --nocapture`。用生成的工程、重复名称、损坏工程和无音轨文件验证暂停与恢复。修复输入后检查所有单曲和组合曲包，逐字节比较先完成的文件及其文件系统版本信息。

对比试听请求只接受当前预览序号与版本选择。Rust 根据本机会话保留的起止时间混合至多八秒的原曲和提示音。测试检查最短 250 毫秒区间、跨界释放、过期请求、取消、混音后解码内容差别、窗口切换与两条临时 URL 的回收。实窗使用虚拟音频输出。

Linux 下可用 `npm run bench:load -- src-tauri/target/release/musedash-studio dist/perf-input/180.mdc 20 60` 记录重新打开与连续播放。最后两个数字指定预热后的打开次数和播放秒数，播放设为 0 时只测打开。输入来自 `scripts/native_fixtures.py`。测试使用专用 Xvfb、WebKitWebDriver 与 xdotool。仅在测试窗口里观察页面解锁、音频可播放事件和动画回调，使用 /proc 读取这个窗口所属进程树的 RSS 和描述符数量。口径与限制见[性能说明](PERFORMANCE.md)。

## 0.4.1 回归环境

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
- chart.py 接收按秒排序的事件元组（时间、强度、轨道）。低高频能量比例决定分轨，按分位数及最短间隔过滤。默认密度下三档最短生成间隔分别为 390、235、135 毫秒。最终事件元组为（时间、轨道、双字符编码）。格式依据参见 COMPATIBILITY.md。
- album.py 管理元数据、封面和打包。生成到同目录临时文件并回读验证。允许覆盖时使用 os.replace。默认以硬链接排他创建，文件系统不支持时使用独占复制。校验器不解压到磁盘。
- workers.py 的 Loader 线程负责转码和分析，界面线程管理临时目录、编辑历史和播放器。切换歌曲前先释放旧音频源。播放时才创建音频后端。测试时不得依赖真实声卡。
- steam.py 读取常见 Steam、Flatpak、Windows 注册表及 libraryfolders.vdf，解析应用 774171 的安装目录，仅列出已经存在的 Custom_Albums。自定义路径可用另存为。

## 回归与发布

修改算法时使用 examples/demo.py 的原始合成音频，覆盖稳定低频、交替高频、密集段落。测试检查主速度与绝对时间、间隔、静音、损坏输入、容器视频、同名文件、标签、特殊事件、Steam 目录、离屏编辑、导出及损坏保护。补充真实音乐测试时请使用自行授权的样本，避免提交音频。

```bash
python -m build --wheel
python -m PyInstaller --clean --noconfirm --onedir --name MuseDashCustom launch.py
```

在目标操作系统分别执行打包。Windows 运行 dist/MuseDashCustom/MuseDashCustom.exe，Linux 运行 dist/MuseDashCustom/MuseDashCustom。分发整个目录，FFmpeg 和 ffprobe 需在 PATH 或可执行文件旁。Linux CI 另调用 scripts/appimage.sh。手动运行前需要 appimagetool 和已有的 PyInstaller 目录产物。GitHub Actions 配置位于 .github/workflows/verify.yml，默认运行 Linux 测试及打包后 CLI 冒烟检查。没有自动发布步骤。

## 本地 Git

如果项目根目录的 .git 不可写，本次交付的根工作树使用 .localgit 存储历史。运行 git --git-dir=.localgit --work-tree=. status 查看状态。也可从交付的 bundle 创建标准仓库，之后从该副本进行开发。

```bash
git clone dist/MuseDashCustom.bundle ../MuseDashCustom-dev
cd ../MuseDashCustom-dev
git log --oneline
```

## 0.2 模块与发布

- session.py 定义 Settings 和工程序列化。改动工程结构须提升版本号并提供兼容策略。studio.py 负责布局与表单双向映射。workers.py 的 Loader 和 Exporter 分别处理导入和导出，batch.py 按顺序处理队列，在歌曲间检查停止请求。
- analysis.py 负责按 8 秒窗口划分强弱段落、变速候选与可选 Demucs 子进程。单曲分轨在临时目录中完成，默认不启动外部模型。
- python scripts/build_portable.py 重新生成 dist 中的 pyz、Orbit.wav、Orbit.mdc、Orbit.mdm、Orbit-guide-3.ogg 和 Studio-Sessions.mdp，默认拒绝覆盖，使用 --output 指向空目录，确认已有产物可替换时才使用 --force。python scripts/screenshots.py 更新 docs/images 下的离屏截图。
- 变更后执行双平台游戏内验收，特别关注齿轮、长按、分段变速及不同场景。实验功能通过结构测试后还需单独验证手感。

## 0.3 玩法模型

gameplay.py 统一处理对象分组、双押、持续段、冲突检查、整组删除与裁剪。新增类型应同步更新 BRUSHES、持续事件映射、绘制方式、导出与回读测试。Settings.features 是可选字段，旧工程可继续读取。

持续音检测在 11025 Hz 单声道上以 1024 点窗、约 40 毫秒步长追踪局部频谱峰值，允许少量频率漂移和一个弱帧。连续至少 14 个步长才成为候选。该方法不能区分人声与乐器。自动谱面优先延音，在远离延音的密集区域尝试连打，强拍附近留出双押间隔。不同曲风仍需人工校正。验证时对照 tests/test_gameplay.py 的纯音、静音、随机节奏以及 tests/test_gui.py 的鼠标事件。

桌面新媒体选择组合模式，命令行需显式选择 --features all --style phrases。新增玩法必须保留普通模式和旧工程回读能力。


## 独立交付

在 Git 工作树中执行 python scripts/release.py -o dist/release-04。输出目录必须不存在。工具取当前 HEAD 已跟踪内容，在临时目录构建源码、wheel、pyz、示例工程和谱包，完成回读后移交整套目录。未提交修改不进入交付。不要在含用户数据的分支上添加 --include-history。该参数用于获准的本地历史交接，默认不包含 Git 历史。

进入输出目录运行 sha256sum -c SHA256SUMS，核对 BUILD.json 的 commit 和版本。Windows 可用 Get-FileHash -Algorithm SHA256 分别检查。源码包只含跟踪文件，完整包另含 dist 子目录和构建信息。pyz 与 wheel 都需要外部依赖。命令不会联网发布。CI 原生二进制和本地源码交付分别验证。

### CI 检查范围

verify.yml 在 Linux 的 Python 3.11、3.12、3.14 上执行校验，手动运行时可选 Windows 3.12，原生构建目标使用 3.12。保留已解析包名版本清单。Linux 3.12 任务向 pip-audit 提交第三方包名与版本检查公告，排除本地项目名。若网络或服务异常请单独检查任务日志，禁止把未完成的审计记为通过。

Actions 固定到提交。CI 从 GitHub 获取连续构建发布中的 AppImage 工具和运行时，逐个核对 GitHub 提供的 SHA-256 后再调用。缺少摘要、下载不一致均会失败。该校验不提供跨时间版本锁定或独立签名保证。仅测试过资源校验器的本地模拟分支。

### 长曲定位设计

对照 [osu! 编辑器的对象时间轴和书签](https://osu.ppy.sh/wiki/lv/Client/Beatmap_editor/Compose) 与 [Audacity 的播放导航](https://manual.audacityteam.org/man/navigation_tips.html)，现有流程在校准长段落时反复拖动成本较高。采用工程内命名书签和非破坏性区间试听。标记按原始转码音频的毫秒存储，不能改变剪辑起点或实际谱面。QMediaPlayer 的位置通知存在设备相关误差，不能据此承诺采样级循环精度。

Linux PyInstaller 产物调用系统 FFmpeg、ffprobe 和 Demucs 时，按 [PyInstaller 外部程序说明](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html#launching-external-programs-from-the-frozen-application) 仅在子进程中恢复原 LD_LIBRARY_PATH，避免把 Qt 自带库传给系统编解码器。内部 Qt 探测子进程保留打包环境。单元测试模拟此环境，不能替代真实打包运行。

自动文件名参照 [Microsoft 文件与目录命名规则](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file)。只处理自动派生的名称，保留歌曲元数据和输入文件。替换保留字符，避免设备名称，按 Unicode NFC 归一化，长名称留出扩展名与冲突后缀空间。目标目录深度仍受系统路径限制。


## 曲包开发

packs.py 负责根层索引、限制、顺序、嵌套读写和独立验证。collection.py 管理生成清单。GUI 单曲打开只把所选成员写到临时文件，新编辑不回写源曲包。检查实物时执行 python scripts/check_upstream.py /path/to/CustomAlbums dist/Studio-Sessions.mdp。更新曲包截图使用 python scripts/screenshots.py --collection dist/Studio-Sessions.mdp。
