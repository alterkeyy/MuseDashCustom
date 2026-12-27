# 更新日志

## 未发布

- 移除旧版 Python 桌面程序和打包脚本。需要回读对照时，可从 [v1.0.0](https://github.com/alterkeyy/MuseDashCustom/tree/v1.0.0) 取出旧版源码。
- 媒体回归改用 Rust CLI，并独立核对 BMS 事件数。Python 只用于测试和开发工具。

## 1.0.0

- 发布 Linux x86-64 便携包和 [Arch Linux 安装包](https://aur.archlinux.org/packages/musedashcustom-bin)。
- 新增「段落呼应」和局部首拍校准。试编时能比较换轨和长按变化。
- 手改音符和留白默认受保护，可在偏好设置里关闭。
- 支持分档密度、选区跟拍、变速练习谱、批量重试和曲包深检。
