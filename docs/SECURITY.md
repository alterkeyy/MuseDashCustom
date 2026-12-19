# 依赖与本地文件安全

## 运行环境

- 封面和归档会解析 PNG。最低 Pillow 版本调整为 13.0.0，依据上游的 [APNG 尺寸检查公告](https://github.com/python-pillow/Pillow/security/advisories/GHSA-5xm2-6676-qcp9) 和 [PNG EXIF 处理公告](https://github.com/advisories/GHSA-g4qv-2jxx-769h)。运行 python launch.py doctor --gui 可检查运行版本。直接从源码或 pyz 启动也需要匹配的环境。
- 构建后端最低 setuptools 版本为 84.1.0，依据 [Windows 旧版安装路径公告](https://github.com/pypa/setuptools/security/advisories/GHSA-xmj3-9gf7-h52w)。构建依赖使用虚拟环境。使用 --no-isolation 时先确认已装版本。
- 版本下限针对以上已知问题。未运行本机联网公告审计，不能据此推断不存在其他漏洞。托管工作流对解析出的依赖清单运行 pip-audit。操作系统提供的 FFmpeg 和 Qt 后端请通过可信软件源更新。

## 数据边界

本工具默认在本机处理音频，外部媒体命令使用参数数组。请选择可信媒体、模型和谱包。应用不需要管理员权限。FFmpeg 与 ffprobe 会优先使用解释器或打包程序同目录的可执行文件，再从 PATH 搜索。不要将程序与未知来源的可执行文件混放。主动选择 Demucs 时可能下载模型。

工程、恢复副本、试听与谱包都可能包含完整音乐，恢复文件由用户自行决定保存位置。默认不上传文件或发送错误报告。CLI 的批处理 JSON 会列出本地文件路径，报错可能包含第三方程序提供的文本。分享前检查路径和歌曲信息。提交问题时优先使用 scripts/build_portable.py 生成的示例复现。
