# 依赖与本地文件安全

## 0.5 本地处理边界

- 正式版只加载本地静态页面，CSP 允许本地 IPC、图片和 Blob 音频。权限配置见 `src-tauri/capabilities/main.json`。前端不提供通用 Shell 或文件系统接口。Rust 仍需对每个请求和归档内容独立验证。
- 媒体命令不用 Shell。FFmpeg 输入协议限制为 file、pipe，导入路径必须指向普通文件。命令带超时和取消处理。文件对话框与拖放都允许本机路径，请只打开可信媒体和工程。FFmpeg、ffprobe 及可选 Demucs 优先从程序同目录查找，发布目录应可信。
- 导入按固定文件名写入私有临时目录，不以 ZIP 成员名拼接提取路径。禁止加密归档、符号链接条目、嵌套路径和不支持的压缩方式。单曲、曲包、封面、音轨、谱面、工程 JSON 分别限制大小。手动覆盖需明确同意，恢复副本校验大小与修改时间。
- 对分轨素材只在用户明确选择时启动 Demucs。模型下载由该工具管理。工程和恢复副本含整首音频，建议放在私有目录。日志和报错可能包含本机路径，分享前请检查。
- 开发分支已执行包含开发依赖的 `npm audit`，此次结果未报告漏洞。依赖审计不能替代对系统 WebView、音视频解码器和第三方程序的更新。

### 原生持续审计

2026-12-26 通过独立缓存执行 [cargo-audit 0.23.0](https://docs.rs/crate/cargo-audit/0.23.0) 联网审计。数据库为 [bc59f0e](https://github.com/RustSec/advisory-db/tree/bc59f0e1a3b483937cc168f612e1fee83e0216ec)，共 1,691 份公告。Cargo.lock 中 428 条依赖未命中公告或警告，未传忽略参数，也未关闭撤回检查。包含开发依赖的 npm audit 同次复测报告 0 项。以上仅代表该次扫描。

Native Studio 独立运行 RustSec 作业，两个平台的前端检查均包含开发依赖。可在本机执行 `cargo audit --file src-tauri/Cargo.lock` 和 `npm audit --audit-level=high` 复核。联网仅用于开发依赖检查，离线应用不会运行这些命令。旧版 Python 工作流仍独立运行完整审计。

### 中断与依赖复核

在 Linux CLI 进程上使用 SIGINT 和 SIGTERM 中断真实转码，验证退出码为 130，已有同名文件保持原文且私有临时目录为空。处理程序只设置取消标志，媒体任务回收和提交检查由原有路径处理。Windows 控制台中断仍待实体终端验证。加入 [ctrlc](https://docs.rs/ctrlc/3.5.4/ctrlc/) 后，同一 RustSec 快照的 428 条依赖未命中漏洞或警告。

### 原生选择器

移除了 WebView 的通用对话框插件和相应权限。仅主窗口可发出文件选择请求。Rust 限定选择用途和保存格式，不接收自定义默认目录。建议文件名去掉路径分隔符、控制符、Windows 保留设备名和过长部分。选定后仍需经过原来的输入检查与覆盖确认。

Linux 的 [GTK 原生选择器](https://docs.gtk.org/gtk3/ctor.FileChooserNative.new.html)由创建方持有。窗口结束后先关闭，再释放最后的 Rust 引用。Windows 继续调用 [rfd 原生文件选择器](https://docs.rs/rfd/0.18.0/rfd/struct.FileDialog.html)。切换存储位置和保存期间的防覆盖逻辑相同。

### 媒体工具的生命周期

开发分支使用 [process-wrap 11.0](https://docs.rs/process-wrap/11.0.0/process_wrap/) 隔离每次调用。Unix 使用独立进程组，Windows 使用 [Job Object](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)。取消、超时和异常返回都要先停止任务里的媒体进程，再等管道读取器退出。不会按进程名搜索或结束用户启动的同名程序。回归包含真实 FFmpeg 和多一层启动器的 FFmpeg，须同时通过，不可通过扩大取消时限跳过问题。

Windows 对同步运行的 ffmpeg 和 ffprobe 额外核对启动进程自身的退出状态。若它退出后整个作业仍未结束，给辅助进程留 300 毫秒收尾，再用启动进程的状态返回。进程句柄一直归原作业所有，返回和取消时都由同一清理逻辑收回作业。Demucs 和其他启动器仍等待完整进程组。升级 process-wrap 时需检查 `JobObject::try_wait` 与 `ChildWrapper::try_inner_child_mut` 的约定，以及 Windows 专项回归。

加入此依赖后使用下文同一数据库重新扫描 480 个锁文件条目，匹配结果仍为零，保留原三项警告。

### 开发版覆盖保护

桌面首次提出覆盖时，Rust 保留此时的目标路径和版本信息。用户确认只对该目标有效并在一次尝试后失效。CLI 即使指定 `--overwrite`，也会在读取和转换这一首歌前记录目标是否存在。新出现的同名文件不会被替换。临时文件在目标目录中完成写入、同步和回读，再次核对后才发布。

版本信息包括大小、修改时间和文件系统能提供的创建时间。Unix 上还会比较设备号、文件编号和状态变动时间。保护范围是常见的外部编辑和替换场景。它不能保证跨进程互斥，最后一次检查和系统替换调用之间仍有时间窗口。请保留重要作品的独立备份。

### 桌面依赖更新

工作室现使用 Tauri 2.13.1、前端 API 2.13.0、gtk 0.19.0 和 glib 0.22.11。Tauri 与 GTK 依赖一并升级，未强行替换旧依赖树中的单个版本。保留 Rust 1.92，锁定兼容的 cargo-platform 0.3.3。

以同一份 [RustSec 数据库](https://github.com/RustSec/advisory-db/tree/bc59f0e1a3b483937cc168f612e1fee83e0216ec)运行本地公告对照，升级时锁文件的 423 项未匹配到漏洞或警告。原有 glib 警告不再出现，chrono 和 proc-macro-error 已从锁文件移除。此次没有联网复查被撤回的 crate。包含开发依赖的 npm 审计未报告漏洞。以下记录保留升级前的对照，旧版 Python 的独立问题见文末。

### 2026 年 12 月 26 日开发版归档审计

使用 cargo-audit 0.23.0 和同一份 [RustSec 数据库 bc59f0e](https://github.com/RustSec/advisory-db/tree/bc59f0e1a3b483937cc168f612e1fee83e0216ec)。v0.5.0 锁定的 zip 6.0.0 命中 7 条公告。程序没有调用直接解包至用户目录的 extract 接口，锁文件匹配数量不能作为应用可被利用的证明。开发分支升级到 zip 9.10.1，只启用本项目所需的 Deflate 后端，同时接受未压缩条目。详情见 [RustSec 公告](https://rustsec.org/advisories/RUSTSEC-2026-0548.html)。

升级后扫描 479 个锁文件条目，漏洞匹配为 0，另有三条警告。Linux 桌面传递依赖 glib 0.18.5 命中 [RUSTSEC-2024-0429](https://rustsec.org/advisories/RUSTSEC-2024-0429.html) 的健全性警告，由 GTK 和 WebKitGTK 依赖链引入。另有 proc-macro-error 和 chrono 两条停止维护警告。后者在当前 Linux 与 Windows 构建的活动依赖树中均未查到。后续跟进兼容的上游版本，不通过忽略公告或强行拼接不匹配的 GTK 版本消除警告。

```sh
cargo audit --file src-tauri/Cargo.lock
cargo tree --manifest-path src-tauri/Cargo.toml --locked -i glib
npm audit
```

读取时先拒绝归档中的原名重复，再验证本地文件头与中央目录一致性，随后检查大小写冲突、路径和各条目上限。损坏包应在替换当前工程前报错。0.4.0 与 0.4.1 的工程和单曲、0.4.1 双曲包、0.5.0 工程和单曲均完成回读。用旧工程重打包的双曲包经固定 C# 方法验证，六档最大解析差 0.0040 毫秒。已发布的 v0.5.0 二进制不包含本次更新。

## 0.4.1 依赖

2026 年 12 月 26 日复查。旧版工作流的 Ubuntu Python 3.12 作业在依赖审计阶段报告 Pillow 13.0.0 命中 [GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)。公告当时没有列出修复版本。在项目 Python 代码中未找到直接使用 ImageMath 的调用。保留审计失败提示，等待修复版本后重新验证。原生工作室与 Rust CLI 不加载 Pillow。

## 运行环境

- 封面和归档会解析 PNG。最低 Pillow 版本调整为 13.0.0，依据上游的 [APNG 尺寸检查公告](https://github.com/python-pillow/Pillow/security/advisories/GHSA-5xm2-6676-qcp9) 和 [PNG EXIF 处理公告](https://github.com/advisories/GHSA-g4qv-2jxx-769h)。运行 python launch.py doctor --gui 可检查运行版本。直接从源码或 pyz 启动也需要匹配的环境。
- 构建后端最低 setuptools 版本为 84.1.0，依据 [Windows 旧版安装路径公告](https://github.com/pypa/setuptools/security/advisories/GHSA-xmj3-9gf7-h52w)。构建依赖使用虚拟环境。使用 --no-isolation 时先确认已装版本。
- 版本下限针对以上已知问题。未运行本机联网公告审计，不能据此推断不存在其他漏洞。托管工作流对解析出的依赖清单运行 pip-audit。操作系统提供的 FFmpeg 和 Qt 后端请通过可信软件源更新。

## 数据边界

本工具默认在本机处理音频，外部媒体命令使用参数数组。请选择可信媒体、模型和谱包。应用不需要管理员权限。FFmpeg 与 ffprobe 会优先使用解释器或打包程序同目录的可执行文件，再从 PATH 搜索。不要将程序与未知来源的可执行文件混放。主动选择 Demucs 时可能下载模型。

工程、恢复副本、试听与谱包都可能包含完整音乐，恢复文件由用户自行决定保存位置。默认不上传文件或发送错误报告。CLI 的批处理 JSON 会列出本地文件路径，报错可能包含第三方程序提供的文本。分享前检查路径和歌曲信息。提交问题时优先使用 scripts/build_portable.py 生成的示例复现。
