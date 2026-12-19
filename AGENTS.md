# MuseDashCustom 协作约定

## 范围与边界

- 中文维护用户说明与开发文档。面向 Windows、Linux 的本地离线工具。导出目标为 MDMods/CustomAlbums，格式证据见 docs/COMPATIBILITY.md。
- 保留跨平台 CLI。核心模块不得导入 Qt。FFmpeg 通过参数数组调用，禁止 shell 拼接。文件路径使用 pathlib，覆盖已有作品需要用户显式选择。
- 未经授权不改游戏、Steam、Proton 配置，不上传用户歌曲，不提交第三方曲目、游戏资源、个人路径、密钥或产物。
- 用户输入 /graphify 时先使用已安装的 graphify 技能。若存在 RTK.md，遵循其中适用的命令约定。

## 修改流程

1. 开工先检查 Git 状态。标准克隆直接使用 git。本地交付根若 .git 只读且存在 .localgit/HEAD，改用 git --git-dir=.localgit --work-tree=.，避免初始化第二份历史。
2. 先读相关模块和已有测试，保留无关文件。每个行为变更补回归测试。改上游字段或事件编码时记录依据、上游提交和验收状态。
3. 运行 python -m pytest -q、ruff check .、ruff format --check . 和 git diff --check。改界面要验证选曲、异步失败恢复、编辑、撤销与导出。变更算法时对照合成节拍检查时间误差与密度。
4. 提交前核对暂存文件。采用 feat、fix、test、docs、build 等前缀的小型本地提交。未获请求不推送、不发布。
5. 区分结构校验、音频解码、界面交互、实机游玩。只记录实际执行的验证，明示缺失的平台与依赖。

## Studio 约定

- 修改歌曲字段时同步检查 session.Settings、studio.current/restore、CLI、导出器和工程往返测试。不要将个人绝对路径、模型文件或 Steam 目录写进工程。
- 原曲分析保持默认离线。只有用户主动选择分轨时才能启动 Demucs。缺少依赖要明确提示，禁止将模拟分轨测试描述为真实模型推理。
- 改动时间轴时验证裁剪、长按跨边界、变速前后时间换算和旧谱回读。改动布局后使用 scripts/screenshots.py 检查实际渲染。

## 长期维护

启动时先看 TODO.md、PROGRESS.md、ROADMAP.md 与 Git 状态和历史。先验证基线，按风险在独立开发分支提交。主分支仅作对照。修改完成后记录证据、剩余风险和下一项验收条件。未授权发布或推送。打包时请在独立目录运行，避免替换用户的同名示例。

## 回归入口

- 改 BMS 编码或播放时钟时，用 scripts/check_upstream.py 和 docs/COMPATIBILITY.md 指定的已核对源码复测。上游源码仅存在临时目录中。
- 大改音频分析时比较 scripts/measure_onsets.py。涉及容器、回读和裁剪时按需跑 scripts/media_matrix.py --full。长曲与 UI 基准见 docs/PERFORMANCE.md。
- 发布使用 scripts/release.py 指向新目录，默认不附历史。确认 BUILD.json 指向预期提交并校验 SHA256SUMS。不要直接覆盖旧交付目录。
