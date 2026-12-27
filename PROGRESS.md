# 维护记录

## 1.0.0

- [发布版本](https://github.com/alterkeyy/MuseDashCustom/releases/tag/v1.0.0) 对应 `fdbd90c`。Linux x86-64 便携包和 Arch 包共用同一套 Rust 程序。AUR 配方提交为 `b888052`。
- 发布时验证了 48 组媒体往返、14 组扩展格式和 13 组 WebKitGTK 实窗操作。隔离的 pacman 环境通过安装、升级、回退、卸载和用户工程保留检查。
- [CustomAlbums 解析对照](docs/COMPATIBILITY.md)验证了导出的文件和时间。真实游玩、硬件延迟与 Windows 环境仍待[实测](TODO.md)。

## 仓库清理

- `57d419b` 把节拍和媒体回归接到 Rust，并保留旧版对照选项。`d334cab` 移除旧桌面程序、PyInstaller 和对应工作流。
- 旧标签原有 272 项 Python 测试通过。清理后独立虚拟环境下的 76 项开发工具测试通过。两组测试的范围不同，桌面和 CLI 另由 Rust 与 WebKitGTK 测试覆盖。
