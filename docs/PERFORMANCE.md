# 性能基线与复测

以下数据来自 Linux x86-64 上不同阶段的优化构建，只用于同组对照。复测请固定输入、FFmpeg 版本和编译选项，记录提交号、输入摘要和负载。测量时暂停其他构建和批量任务。

## 命令行

准备 Rust release 程序、FFmpeg、Python、NumPy 和 psutil。从项目根目录生成一份固定样本给所有版本共用，输出目录必须尚不存在。

```sh
bin=src-tauri/target/release/mdc
python3 scripts/native_fixtures.py --binary "$bin" --output dist/perf-input
python3 scripts/bench_native.py --binary "$bin" --fixtures dist/perf-input --cases open-180 open-1020 preflight rebuild full import-180 practice-1020
```

每项预热一次，默认再取五轮中位数。每轮启动独立进程，计时包含启动及采样等待。每隔约 10 毫秒采样主进程与子进程。进程树 RSS 相加可能重复计入共享页，也可能漏掉短峰值。`pcm_files_mib` 只统计临时目录顶层具名 PCM 文件。

### 分块读取

用 FFmpeg n9.1 对照 v0.5.0 与分块读取版本。后者对每个采样做完整解码校验，按 1,800 个分区保留波峰，已有曲绘直接复用。

| 场景 | v0.5.0 秒 | 分块读取秒 | Rust 峰值 MiB | 进程树峰值 MiB |
| --- | ---: | ---: | --- | --- |
| 打开 180 秒 MDC | 0.690 | 0.523 | 14.84 → 6.29 | 72.66 → 72.69 |
| 打开 1,020 秒 MDC | 2.948 | 2.051 | 50.97 → 6.97 | 74.70 → 74.68 |
| 180 秒 MDC 变速预检 | 0.694 | 0.501 | 14.86 → 6.51 | 72.65 → 72.64 |
| 180 秒 MDC 改密度重制 | 0.713 | 0.584 | 14.86 → 14.22 | 72.61 → 72.61 |
| 180 秒 WAV 至 MDM | 7.089 | 6.283 | 14.63 → 14.20 | 76.80 → 76.88 |
| 180 秒 WAV 分析和预检 | 6.345 | 5.661 | 14.66 → 14.21 | 74.84 → 75.01 |

### 流式波形与练习谱

下表为两组独立实验。打开工程对照 `cbbac5c` 与 `303e313`，练习预检对照 `65590ba` 与 `21e5fde`。用相同的 1,020 秒输入，单档 MDM 含一万组音符，截取 223.05 至 231.05 秒，三轮共 240 组。

| 场景 | 耗时（秒） | 主进程 MiB | 进程树 MiB | 具名 PCM 峰值 MiB |
| --- | --- | --- | --- | --- |
| 直接读取 MDC 波形 | 2.069 → 2.083 | 7.39 → 7.61 | 75.27 → 74.55 | 42.90 → 0 |
| 单档 MDM 练习预检 | 3.4116 → 2.0111 | 54.45 → 8.23 | 62.56 → 62.29 | 42.90 → 0 |

流式波形主要节省临时空间，采样计数不可靠时回退到临时文件。已有单档谱的练习预检跳过整曲节拍分析和其他档位补编。两组实验的进程树峰值变化都很小。

### 响度测量

`732edf6` 对 180 秒 MDC 运行 `mdc generate input.mdc --dry-run --json`。预热一次、取三次中位数，耗时 0.479 秒，主进程峰值 7.05 MiB。加入 `--target-lufs -16` 后合计 1.633 秒、9.43 MiB。对 Orbit 第 1 至 9 秒，受峰值限制，预计增益 +2.1 dB 后为 −16.97 LUFS，导出后用 FFmpeg `ebur128` 独立测得 −16.9 LUFS。

## 起音与速度

```sh
cargo test --manifest-path src-tauri/Cargo.toml --release --locked --no-default-features --lib compare_tempo_cost -- --ignored --nocapture
cargo build --manifest-path src-tauri/Cargo.toml --release --locked --no-default-features --example measure_onsets
python3 scripts/measure_onsets.py --native src-tauri/target/release/examples/measure_onsets
```

`measure_onsets` 是 Rust 测量程序，输入为合成 PCM。跨版本比较时分别构建，以下 `./old` 和 `./new` 指两份程序的副本。

```sh
python3 scripts/measure_onsets.py --native ./new --compare ./old
python3 scripts/compare_tempo.py ./old ./new --seeds 42 111 307 1691 30281 583040 3 2077 91823 471 876054 317827
```

- 七种音色、六种速度共 42 组起音对照，各音色绝对误差 P95 为 0.04–1.85 毫秒。混合底噪样本有 1–5 个额外候选。
- `78f62b0` 缩小了自相关搜索范围。约 17 分钟的合成强度序列预热一次、测七次，单步中位数从 181.779 降至 42.764 毫秒。稳定节拍可能跳过这一步。
- `de81916` 排除拟合节奏线以外的回声后，在相同 PCM 上与 `78f62b0` 比较。200 组固定与留出速度加 12 个种子各 256 组，BPM 在目标 ±2% 内的样本从 3,253 增至 3,272，候选起音、强度和轨道一致。仍需核对真实混音。

## 会话与大谱面编辑

```sh
cargo build --manifest-path src-tauri/Cargo.toml --locked --release --no-default-features --example measure_session
./src-tauri/target/release/examples/measure_session dist/perf-input/180.mdc inspect --rounds 100
./src-tauri/target/release/examples/measure_session dist/perf-input/large.mdc edit --rounds 100
```

以下两组测量均在 i5-10300H 上用 Rust 1.92 的优化构建完成。预热后连续 100 轮，计入 Rust 处理和 JSON 编码，不含首次打开、音频解码、IPC 或渲染。

- **变速预检** 用 180 秒 MDC 连续预检三档。相比 `24c396f`，复用上次估计后，三次测量的 P95 从 52.53–54.62 毫秒降至 2.21–2.36 毫秒。改动 BPM、裁剪区间或候选信号后需要重算。
- **删除与撤销** 每档一万组，每轮删除末组再撤销。按对象返回差异后，两次响应合计从 1,306,928 字节降至 204 字节，三次测量的 P95 从 56.72–64.29 毫秒降至 3.13–3.78 毫秒。区间操作仍返回一整档。

## 桌面交互与播放

在 Linux 上使用专用 Xvfb 和 WebKitGTK，工作室窗口 1280 × 820。先按[开发指南](DEVELOPMENT.md)构建桌面程序。复用上面的工程。

```sh
app=src-tauri/target/release/musedash-studio
npm run bench:desktop -- "$app" dist/perf-input/large.mdc
npm run bench:load -- "$app" dist/perf-input/180.mdc 60 60
npm run bench:load -- "$app" dist/perf-input/180.mdc 20 0 picker
npm run test:desktop -- "$app" dist/perf-input/oversize.mdc
```

`bench:desktop` 先预热 10 对操作，再各测 50 次删除和撤销，从点击到显示新组数且没有忙碌遮罩的首帧。v0.5.0 的 P95 为 149 毫秒。`35b1c63` 交付包的中位数为 23 毫秒、P95 为 34 毫秒、最大为 41 毫秒。

`bench:load` 的两个数字分别为重开次数和播放秒数，打开计时排除人工选择路径的时间。只测某一步时把播放秒数设为 0，最后追加 `picker`（打开后取消选择器）、`project`（只读工程）、`audio`（只传音频）、`reload`（重载播放器）或 `probe`（只读工程信息）。

- GTK 选择器的释放修复前后（`d33ba26` → `9121f92`），取消 20 次的主进程 RSS 净增长从 23 MiB 降至 0，连续重开 60 次从 86 MiB 降至 3 MiB。期间也有子进程管理变化。
- `57d4e97` 连续重开 60 次，主进程 RSS 从 202 增至 209 MiB，文件描述符保持在 51–54。可编辑与可播放中位数为 598.5 和 717 毫秒，P95 分别为 712 和 836 毫秒。
- 同次播放 60 秒共 2,434 个绘制间隔，中位数 24 毫秒，P95 为 30 毫秒，暂停稳定后一秒内重绘 0 次。单独的动画回调可能不绘制画布，需分别记录。绘制 P95 尚未达到 25 毫秒目标，物理屏幕刷新和扬声器延迟还需实测。

## 媒体回归

```sh
python3 scripts/media_matrix.py --full --native src-tauri/target/release/mdc
python3 -S scripts/media_extra.py --binary src-tauri/target/release/mdc
```

1.0.0 发布前，WAV、FLAC、MP3、M4A、OGG、Opus、AIFF、WebM 各自经过原始、低音量、前置静音、反转、反相和加速处理，48 组往返通过。另有 14 组截取、封面和视频等扩展回归通过。输出中的 `fds` 是 Python 驱动进程的文件描述符计数，桌面长期资源占用应使用 `bench:load`。
