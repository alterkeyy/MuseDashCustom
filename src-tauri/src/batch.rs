//! Serial conversion bounds decoder and PCM memory across a mixed batch.
use crate::{document::Document, media};
use anyhow::{ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};

pub fn process(
    inputs: &[PathBuf],
    directory: &Path,
    stop: &AtomicBool,
    mut convert: impl FnMut(usize, &Path, &Path) -> Result<Value>,
) -> Result<Value> {
    ensure!(!inputs.is_empty(), "请先选择输入文件");
    let mut used = HashSet::new();
    let mut results = Vec::new();
    let mut failed = 0;
    for (i, input) in inputs.iter().enumerate() {
        if stop.load(Ordering::Relaxed) {
            break;
        }
        let mut attempt = || -> Result<Value> {
            let name = input.file_name().context("文件名无效")?;
            let target = directory.join(name).with_extension("mdm");
            ensure!(
                used.insert(target.to_string_lossy().to_lowercase()),
                "批次中有同名输出"
            );
            let report = convert(i, input, &target)?;
            Ok(json!({"input":input,"path":target,"report":report}))
        };
        match attempt() {
            Ok(value) => results.push(value),
            Err(_) if stop.load(Ordering::Relaxed) => break,
            Err(e) => {
                failed += 1;
                results.push(json!({"input":input,"error":format!("{e:#}")}));
            }
        }
    }
    let skipped = inputs.len() - results.len();
    Ok(
        json!({"ok":failed==0&&skipped==0,"completed":results.len()-failed,"failed":failed,"skipped":skipped,"results":results}),
    )
}

pub fn desktop(
    inputs: &[PathBuf],
    directory: &Path,
    stop: &AtomicBool,
    progress: impl Fn(usize),
) -> Result<Value> {
    process(inputs, directory, stop, |i, input, target| {
        progress(i + 1);
        ensure!(
            crate::archive::stamp(target)?.is_none(),
            "同名文件已存在，未覆盖"
        );
        let doc = Document::open(Some(input), None, &media::Import::default(), stop)?;
        doc.write(target, false, stop)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn failures_duplicates_and_cancellation_are_counted() -> Result<()> {
        let items = ["a/one.wav", "b/ONE.mp3", "err", "two.wav", "three.wav"].map(PathBuf::from);
        let stop = &AtomicBool::new(false);
        let report = process(&items, Path::new("output"), stop, |i, _, p| {
            if i == 2 {
                anyhow::bail!("bad format");
            }
            if i == 3 {
                stop.store(true, Ordering::Relaxed);
            }
            assert_eq!(p.extension().unwrap(), "mdm");
            Ok(Value::Null)
        })?;
        assert_eq!(report["completed"], 2);
        assert_eq!(report["failed"], 2);
        assert_eq!(report["skipped"], 1);
        assert_eq!(report["ok"], false);
        Ok(())
    }
}
