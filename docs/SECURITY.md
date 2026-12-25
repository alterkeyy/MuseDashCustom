# 依赖与本地文件安全

## 0.5 本地处理边界

- 正式版只加载本地静态页面，CSP 允许本地 IPC、图片和 Blob 音频。权限配置见 `src-tauri/capabilities/main.json`。前端不提供通用 Shell 或文件系统接口。Rust 仍需对每个请求和归档内容独立验证。
- 媒体命令不用 Shell。FFmpeg 输入协议限制为 file、pipe，导入路径必须指向普通文件。命令带超时和取消处理。文件对话框与拖放都允许本机路径，请只打开可信媒体和工程。FFmpeg、ffprobe 及可选 Demucs 优先从程序同目录查找，发布目录应可信。
- 导入按固定文件名写入私有临时目录，不以 ZIP 成员名拼接提取路径。禁止加密归档、符号链接条目、嵌套路径和不支持的压缩方式。单曲、曲包、封面、音轨、谱面、工程 JSON 分别限制大小。手动覆盖需明确同意，恢复副本校验大小与修改时间。
- 对分轨素材只在用户明确选择时启动 Demucs。模型下载由该工具管理。工程和恢复副本含整首音频，建议放在私有目录。日志和报错可能包含本机路径，分享前请检查。
- 本轮执行了 `npm audit --omit=dev`。未运行 RustSec 完整扫描。依赖审计不会替代对系统 WebView、音视频解码器和第三方程序的更新。

## 0.4.1 依赖

## 运行环境

- 封面和归档会解析 PNG。最低 Pillow 版本调整为 13.0.0，依据上游的 [APNG 尺寸检查公告](https://github.com/python-pillow/Pillow/security/advisories/GHSA-5xm2-6676-qcp9) 和 [PNG EXIF 处理公告](https://github.com/advisories/GHSA-g4qv-2jxx-769h)。运行 python launch.py doctor --gui 可检查运行版本。直接从源码或 pyz 启动也需要匹配的环境。
- 构建后端最低 setuptools 版本为 84.1.0，依据 [Windows 旧版安装路径公告](https://github.com/pypa/setuptools/security/advisories/GHSA-xmj3-9gf7-h52w)。构建依赖使用虚拟环境。使用 --no-isolation 时先确认已装版本。
- 版本下限针对以上已知问题。未运行本机联网公告审计，不能据此推断不存在其他漏洞。托管工作流对解析出的依赖清单运行 pip-audit。操作系统提供的 FFmpeg 和 Qt 后端请通过可信软件源更新。

## 数据边界

本工具默认在本机处理音频，外部媒体命令使用参数数组。请选择可信媒体、模型和谱包。应用不需要管理员权限。FFmpeg 与 ffprobe 会优先使用解释器或打包程序同目录的可执行文件，再从 PATH 搜索。不要将程序与未知来源的可执行文件混放。主动选择 Demucs 时可能下载模型。

工程、恢复副本、试听与谱包都可能包含完整音乐，恢复文件由用户自行决定保存位置。默认不上传文件或发送错误报告。CLI 的批处理 JSON 会列出本地文件路径，报错可能包含第三方程序提供的文本。分享前检查路径和歌曲信息。提交问题时优先使用 scripts/build_portable.py 生成的示例复现。
