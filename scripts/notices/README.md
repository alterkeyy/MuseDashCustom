# Cargo 子包许可补充

`crates.json` 中的依赖在发布到 crates.io 时未附根目录许可。核对下载的 crate 的 `.cargo_vcs_info.json`、仓库固定提交中的子包及 SPDX 信息后，保留相同提交的根许可证。双许可项选用 MIT，清单保留原始 SPDX 表达式。两个 dasp 子包的提交不同，但 MIT 原文完全相同。

selectors 的固定提交在 `selectors/lib.rs` 中指定 Mozilla 官网 MPL 2.0。清单同时保留头注释和官网正文链接。正文只去掉了一个行尾空格。摘要按本目录文件的 UTF-8 和 LF 计算。

升级依赖后运行 `node scripts/test-notices.mjs` 和原生交付脚本，检查 `missing`。新版本需要重新核对提交与许可。不要仅根据相同 SPDX 套用其他项目的版权声明。
