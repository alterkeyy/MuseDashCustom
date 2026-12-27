# 开发指南

## 开发环境

依赖、命令和交付步骤见 [Tauri 工作室](NATIVE.md#源码构建)，模块边界见 [架构](ARCHITECTURE.md)。先构建 `web/dist` 再做桌面目标检查，独立命令行不需要前端资源。提交 `Cargo.lock` 和 `package-lock.json`，不提交构建产物。默认检查 Ubuntu，手动运行时可选 Windows。原生工作流为 `.github/workflows/native.yml`，本地运行不代表托管 CI 已通过。

### 常用命令

```sh
npm ci
npm run build
npm run format:check
npm run test:web
npm run test:release
cd src-tauri
cargo fmt --check
cargo test --locked --no-default-features
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
```

### 分析与打包工具测试

回到仓库根目录。开发工具使用 Python 3.11 以上，安装依赖组需要 pip 25.1 以上。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade 'pip>=25.1'
python -m pip install --group dev
cargo build --locked --manifest-path src-tauri/Cargo.toml --release --no-default-features --example measure_onsets
python -m pytest -q
ruff check .
ruff format --check .
```

起音与节奏测试调用 Rust 例程。使用自定义 Cargo 输出目录时，设置 `MDC_MEASURE_ONSETS` 指向该程序。未构建例程时这部分测试会跳过。

## 校验版本与本地交付

同步修改 `package.json`、`package-lock.json`、`src-tauri/Cargo.toml` 和 `src-tauri/Cargo.lock` 中工作室自己的版本号。Tauri 配置没有单列版本时采用 [Cargo 版本](https://v2.tauri.app/reference/config/#version)，不要额外维护一份易漂移的数字。运行 `npm run check:version` 和 `npm run test:release`。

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

媒体矩阵会对比两次导出的 BMS 数据行、独立统计的轨道事件数和深检结果。若要检查旧版读取器，另从可信的 v1.0.0 源码包解压出包含 `musedashcustom/` 的目录，在单独装有 Pillow 和 NumPy 的测试环境中追加 `--legacy-root /path/to/v1.0.0`。该选项会执行所指定目录的代码。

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

用 `npm run test:practice` 验证空选区说明、受保护选区、修改参数后失效、试听、取消选择器、独立单曲回读与撤销。Rust 的 `src-tauri/tests/practice.rs` 对照采样时钟和量化时刻，另测容量和覆盖。

用 `npm run test:recording` 在专用 Xvfb 中验证选区跟拍。WebKitWebDriver 在交叠按键时可能丢失第一键的松开事件，测试通过 xdotool 向隔离窗口发送真实的 F/J 按下与松开。检查失焦、慢放、长按中穿插点按、双押、提前停止、试听及整段撤销。仅使用虚拟输出，不检验实际听觉延迟。

用 `npm run test:preferences` 检查主题预览和取消、重载后保留、局部存储失败、键位交换以及最小窗口。用 `npm run test:tools` 检查首次载入失败后仍可保存。前端测试还会检查主题中常见文字与背景组合的对比度，按照 [WCAG 对比度说明](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)将目标设为至少 4.5。它不能代替屏幕阅读器、显示设备和完整界面的验收。

用 `npm run test:recovery` 检查恢复副本。测试保留真实的 60 秒空闲计时，再验证手动更新、外部覆盖、最小窗口的暂停提示、取消与重新选址。连续 5 分钟上限和不重置编辑时刻的逻辑还会在 `npm run test:web` 中独立测量。

用 `npm run test:import` 验证初次导入错误、截取范围和手动 BPM 校验、选项保留、改选第二音轨及 MDM 深度回读。用例只在私有测试目录模拟 ffprobe 不可用，再手填音轨导入。分轨只检查选项，不调用模型。

用 `npm run test:batch-import` 验证双音轨素材的错误恢复和批量响度调整，检查旧结果文件的内容和修改时间未变。用 `npm run test:batch` 在私有目录测试三项批次、停止、重试、同名保护及打包。GTK 驱动只在 Xvfb 会话中运行，测试窗口的 HOME 和 XDG 各目录指向独立临时目录。Rust `Queue` 持有上次任务及参数，重试必须引用最新批次编号，不能指定已完成的行。

用 `npm run test:drop` 验证 GTK 的真实 URI 拖放事件。该 Linux 测试额外依赖系统 `/usr/bin/python3`、PyGObject 和 GTK 3 类型库。拖放源只提供这次测试新生成的临时文件。单份打开、多份单曲打包、混合媒体入队以及拖入过程中弹出工具菜单分别验收。

额外的 50 项离线矩阵耗时较长，单独执行 `cargo test --manifest-path src-tauri/Cargo.toml --release --locked --no-default-features --test queue -- --ignored --nocapture`。用生成的工程、重复名称、损坏工程和无音轨文件验证暂停与恢复。修复输入后检查所有单曲和组合曲包，逐字节比较先完成的文件及其文件系统版本信息。

对比试听请求只接受当前预览序号与版本选择。Rust 根据本机会话保留的起止时间混合至多八秒的原曲和提示音。测试检查最短 250 毫秒区间、跨界释放、过期请求、取消、混音后解码内容差别、窗口切换与两条临时 URL 的回收。实窗使用虚拟音频输出。

Linux 下可用 `npm run bench:load -- src-tauri/target/release/musedash-studio dist/perf-input/180.mdc 20 60` 记录重新打开与连续播放。最后两个数字指定预热后的打开次数和播放秒数，播放设为 0 时只测打开。输入来自 `scripts/native_fixtures.py`。测试使用专用 Xvfb、WebKitWebDriver 与 xdotool。仅在测试窗口里观察页面解锁、音频可播放事件和动画回调，使用 /proc 读取这个窗口所属进程树的 RSS 和描述符数量。口径与限制见[性能说明](PERFORMANCE.md)。
