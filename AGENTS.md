# MuseDashCustom 协作约定

## 范围与边界

- 中文维护用户说明与开发文档。面向 Windows、Linux 的本地离线工具。导出目标为 MDMods/CustomAlbums，格式证据见 docs/COMPATIBILITY.md。
- 保留跨平台 CLI。核心模块不得导入 Qt。FFmpeg 通过参数数组调用，禁止 shell 拼接。文件路径在 Rust 使用 Path 和 PathBuf，旧版 Python 使用 pathlib，覆盖已有作品需要用户显式选择。
- 未经授权不改游戏、Steam、Proton 配置，不上传用户歌曲，不提交第三方曲目、游戏资源、个人路径、密钥或产物。
- 用户输入 /graphify 时先使用已安装的 graphify 技能。若存在 RTK.md，遵循其中适用的命令约定。

## 修改流程

1. 开工先检查 Git 状态。标准克隆直接使用 git。本地交付根若 .git 只读且存在 .localgit/HEAD，改用 git --git-dir=.localgit --work-tree=.，避免初始化第二份历史。
2. 先读相关模块和已有测试，保留无关文件。每个行为变更补回归测试。改上游字段或事件编码时记录依据、上游提交和验收状态。
3. 运行 python -m pytest -q、ruff check .、ruff format --check . 和 git diff --check。改界面要验证选曲、异步失败恢复、编辑、撤销与导出。变更算法时对照合成节拍检查时间误差与密度。
4. 提交前核对暂存文件。采用 feat、fix、test、docs、build 等前缀的小型本地提交。未获请求不推送、不发布。
5. 区分结构校验、音频解码、界面交互、实机游玩。只记录实际执行的验证，明示缺失的平台与依赖。

## Tauri 2 与 Rust

- 1.0 主交付为 Linux x86-64。Windows 通过手动工作流选择。段落分析、局部锚点和保护范围变更须复测 test:sections、test:alignment、test:variation 和 test:timeline。发布跑 npm run test:release、scripts/verify_native.py 和隔离的 packaging/arch/verify.sh。公开包需检查第三方许可、归档属主与编译路径。

- 新桌面与 CLI 统一走 src-tauri/src 的 Rust 库。保持 CLI 在 --no-default-features 下可构建。运行时不得回调历史 Python 实现。FFmpeg 和可选分轨保留独立进程，避免阻塞界面线程。
- 更改歌曲字段同步核对 model.rs、document.rs、session.rs、bin/mdc.rs、web/src/model.ts 与 Inspector。草稿、当前编排、恢复副本和已导出文件分别计状态。编辑按整组处理，平移不能丢失手改音符。
- 制谱参数同时核对 Rust 的 Generation 和 web/src/recipe.ts。新增可选工程信息优先放在 project.json 顶层，旧版 Python 会拒绝 settings 中的未知键。重开与首次启动回归用 npm run test:drafts、npm run test:startup。
- 工程字段的外层适配在 model.rs 的 portable_settings 中。分档参数按简单、困难、大师排序，不能按勾选的导出难度重新编号。导出统计使用已量化的歌曲时间，界面回跳时只加一次裁剪起点。
- npm ci 后运行 npm run build、npm run format:check、npm run test:web。进入 src-tauri 运行 cargo fmt --check、cargo test --locked --no-default-features、cargo test --locked 和 cargo clippy --locked --all-targets -- -D warnings。只在需要时更新并提交两个锁文件。
- npm run native:build 编译带内嵌资源的程序。Linux 用 npm run test:desktop 在 Xvfb 里验证实际窗口。scripts/webkit-driver.mjs 驱动的实窗检查会向文件选择器输入测试路径，只允许在专用虚拟显示器中运行。大工程与容量测试见 docs/PERFORMANCE.md 和 scripts/native_fixtures.py。旧版截图用 scripts/screenshots.py 在独立目录复测。
- 启动参数和启动器变更同时运行 test:launch、test:startup 和 test:release。命令行变速表需验证裁剪原点、难度选择和原谱保留。
- 原生实窗测试清单在 .github/workflows/native.yml。拖放和文件选择变更必须复测 test:drop、test:files、test:batch。导入与试听变更另跑 test:video、test:import、test:batch-import。批量队列只保留在本机内存中，重试不可改动成功项。完整 50 项回归入口见 docs/DEVELOPMENT.md。最近谱包与深检用 test:receipts 验证，不持久化文件路径。
- 改动选区时运行 `npm run test:recording`、`npm run test:alignment` 和 `npm run test:variation`，三者共用试听和应用。练习谱用 `npm run test:practice` 与 `npm run test:review` 另测，保持编辑状态、保护区和源文件不变。调整变速或重复逻辑先跑 `cargo test --locked --no-default-features --test practice -- --nocapture` 核对采样时钟。校准不得删除或重排音符，命令行与工作室须保存相同结果。只允许在显式开始后使用当前窗口的按键，工程不得持久化原始按键记录。
- 原生交付须先运行 npm run check:version、npm run test:release。用 npm run release:native 指向全新目录，使用 scripts/verify_native.py 校验产物、源码提交和两个平台的示例。Python 的 scripts/release.py 仅用于历史实现。
- 测试音频用项目自带的 Orbit。分析回归参考 docs/PERFORMANCE.md。新增兼容性改动应把 Rust 写出的文件交给旧版与固定上游解析方法复核，保留真实游戏待验收项。

## Studio 约定

- 修改歌曲字段时同步检查 session.Settings、studio.current/restore、CLI、导出器和工程往返测试。不要将个人绝对路径、模型文件或 Steam 目录写进工程。
- 原曲分析保持默认离线。只有用户主动选择分轨时才能启动 Demucs。缺少依赖要明确提示，禁止将模拟分轨测试描述为真实模型推理。
- 改动时间轴时验证裁剪、长按跨边界、变速前后时间换算和旧谱回读。旧版改动布局后使用 scripts/screenshots.py 检查实际渲染。

## 长期维护

启动时先看 TODO.md、PROGRESS.md、ROADMAP.md 与 Git 状态和历史。先验证基线，按风险在独立开发分支提交。主分支仅作对照。修改完成后记录证据、剩余风险和下一项验收条件。未授权发布或推送。打包时请在独立目录运行，避免替换用户的同名示例。

## 回归入口

- 改 BMS 编码或播放时钟时，用 scripts/check_upstream.py 和 docs/COMPATIBILITY.md 指定的已核对源码复测。上游源码仅存在临时目录中。原生回读使用 `python3 -S scripts/check_upstream.py --native /path/to/mdc /path/to/CustomAlbums ...`，核对原始档位，不把补编档计入。
- 大改音频分析时比较 scripts/measure_onsets.py。涉及容器、回读和裁剪时按需跑 scripts/media_matrix.py --full。长曲与 UI 基准见 docs/PERFORMANCE.md。
- 本地打包用 npm run release:native -- dist/新目录。历史 Python 交付用 scripts/release.py，均默认不附历史。确认 BUILD.json 指向预期提交并校验 SHA256SUMS。不要直接覆盖旧交付目录。
