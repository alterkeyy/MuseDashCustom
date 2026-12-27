# 本地文件与依赖安全

## 处理范围

Studio 和 `mdc` 在本地处理媒体，不需要管理员权限。工程、恢复副本和谱包可能包含整首歌曲，建议存放在自己的用户目录。分享报错或批处理结果前，检查其中的文件路径、曲名和日志。提交问题可用内置 Orbit 样例复现。

- 桌面只加载随程序分发的静态页面。[窗口权限](../src-tauri/capabilities/main.json)不提供通用 Shell 和文件系统接口。Rust 后端验证每次请求，按用途限制选择器的保存格式。
- 只从可信目录启动程序。FFmpeg、ffprobe 和可选的 Demucs 优先从程序同目录查找，再搜索 PATH。媒体命令使用参数数组，FFmpeg 与 ffprobe 的输入协议限于 `file,pipe`。只有主动选择分轨才会启动 Demucs，该工具可能联网下载模型。
- 导入时按固定名称写入私有临时目录。读取归档前检查重复名称、大小写冲突、本地文件头与中央目录。拒绝加密条目、嵌套路径、符号链接和不支持的压缩方式，分别限制音轨、封面、谱面和 JSON 大小。

## 写入与覆盖

桌面首次提出覆盖时，Rust 保留此时的目标路径和版本信息。用户确认只对该目标有效并在一次尝试后失效。CLI 即使指定 `--overwrite`，也会在读取和转换这一首歌前记录目标是否存在。新出现的同名文件不会被替换。临时文件在目标目录中完成写入、同步和回读，再次核对后才发布。

版本信息包括大小、修改时间和文件系统能提供的创建时间。Unix 上还会比较设备号、文件编号和状态变动时间。保护范围是常见的外部编辑和替换场景。它不能保证跨进程互斥，最后一次检查和系统替换调用之间仍有时间窗口。请保留重要作品的独立备份。

## 中断与子进程

使用 [process-wrap 11.0](https://docs.rs/process-wrap/11.0.0/process_wrap/) 隔离每次调用。Unix 使用独立进程组，Windows 使用 [Job Object](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)。取消、超时和异常返回都要先停止任务里的媒体进程，再等管道读取器退出。不会按进程名搜索或结束用户启动的同名程序。回归包含真实 FFmpeg 和多一层启动器的 FFmpeg，须同时通过，不可通过扩大取消时限跳过问题。

Windows 对同步运行的 ffmpeg 和 ffprobe 额外核对启动进程自身的退出状态。若它退出后整个作业仍未结束，给辅助进程留 300 毫秒收尾，再用启动进程的状态返回。进程句柄一直归原作业所有，返回和取消时都由同一清理逻辑收回作业。Demucs 和其他启动器仍等待完整进程组。升级 process-wrap 时需检查 `JobObject::try_wait` 与 `ChildWrapper::try_inner_child_mut` 的约定，以及 Windows 专项回归。

Linux CLI 回归使用 SIGINT 和 SIGTERM 中断真实转码，检查退出码为 130、同名文件未改动、临时目录已清空。Windows 控制台中断仍需实体终端验证。

## 依赖检查

[原生工作流](../.github/workflows/native.yml)检查 Rust 锁文件与前端依赖。开发机安装 cargo-audit 并完成 `npm ci` 后可运行以下命令。

```sh
cargo audit --file src-tauri/Cargo.lock
npm audit --audit-level=high
```

审计需要联网，应用运行时不会发起这些请求。结果只覆盖检查当时的公告和依赖版本。系统的 WebKitGTK、WebView2、FFmpeg 与音视频插件需通过各自的软件源更新。
