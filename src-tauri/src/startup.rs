//! Only native launch arguments can supply these paths. The webview cannot
//! alter the list, and this entry point neither generates nor writes files.
use serde::Serialize;
use std::{
    ffi::OsString,
    path::{Path, PathBuf},
};

#[derive(Debug, Default, Serialize, PartialEq)]
pub(crate) struct Launch {
    blank: bool,
    files: Vec<PathBuf>,
}

pub(crate) fn parse(args: impl IntoIterator<Item = OsString>) -> Result<Launch, String> {
    let mut args = args.into_iter().peekable();
    if args.peek().is_some_and(|v| v == "--blank") {
        args.next();
        if args.next().is_some() {
            return Err("空白启动 --blank 不能同时指定文件".into());
        }
        return Ok(Launch {
            blank: true,
            files: vec![],
        });
    }
    let literal = args.peek().is_some_and(|v| v == "--");
    if literal {
        args.next();
    }
    let mut files = Vec::new();
    for (index, arg) in args.enumerate() {
        let path = arg.to_str().ok_or("请使用可显示的 Unicode 文件名")?;
        if !literal && path.starts_with('-') {
            return Err(
                "无法识别启动参数。可用 --blank 打开空白窗口，或将本地文件放在 -- 之后。".into(),
            );
        }
        if path.is_empty() || path.contains("://") || network_path(Path::new(path)) {
            return Err(format!("第 {} 项不是本地文件", index + 1));
        }
        let path = std::path::absolute(path).map_err(|_| "无法定位启动文件")?;
        if !path.is_file() {
            return Err(format!(
                "无法读取第 {} 项，请检查文件位置或权限。",
                index + 1
            ));
        }
        files.push(path);
    }
    Ok(Launch {
        blank: false,
        files,
    })
}

#[cfg(windows)]
fn network_path(path: &Path) -> bool {
    use std::path::{Component, Prefix};
    if let Some(Component::Prefix(root)) = path.components().next() {
        return !matches!(root.kind(), Prefix::Disk(_) | Prefix::VerbatimDisk(_));
    }
    false
}
#[cfg(not(windows))]
fn network_path(_path: &Path) -> bool {
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    #[test]
    fn explicit_files_keep_order_and_spaces_without_persisting_a_directory() {
        let dir = tempfile::tempdir().unwrap();
        let a = dir.path().join("中文 空格 #1.mdc");
        let b = dir.path().join("+ 第2个.mdm");
        for file in [&a, &b] {
            fs::write(file, b"fixture").unwrap();
        }
        let request = parse([
            OsString::from("--"),
            b.clone().into_os_string(),
            a.clone().into_os_string(),
        ])
        .unwrap();
        assert_eq!(request.files, vec![b, a]);
        assert!(!request.blank);
    }

    #[test]
    fn default_blank_and_invalid_inputs_are_distinct() {
        assert_eq!(parse([]).unwrap(), Launch::default());
        assert!(parse(["--blank".into()]).unwrap().blank);
        for items in [
            vec!["--blank", "x"],
            vec!["--unknown"],
            vec!["https://example.invalid/x.mp3"],
            vec!["."],
            vec![""],
        ] {
            assert!(parse(items.into_iter().map(OsString::from)).is_err());
        }
        let missing = PathBuf::from("missing-account-private-name").into_os_string();
        assert!(!parse([missing]).unwrap_err().contains("private-name"));
    }
}
