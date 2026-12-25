# 任务与验收

- P1 外部阻塞 · 两平台同 SHA-256 曲包的真实游戏判定、音频输出与分轨模型。当前未具备相应运行环境，见 docs/VERIFICATION.md。
- P1 外部阻塞 · 在有网络的 CI 上验证三版本 Python、依赖公告和 AppImage 下载。此处没有远端，也没有实际运行远端工作流。

## 0.5 原生迁移
- 进行中 · 使用 Tauri 2 + React/TypeScript 与共享 Rust 库迁移桌面和 CLI，不从新应用启动 Python 或 PySide6。
- 验收 · 用同一份 Orbit、旧 MDC、MDM、MDP 验证往返，用上游固定 C# 方法交叉校验，分别记录前端和后端性能。
