//! Explicit verification is read-only. Keep the full file hash out of the
//! automatic export path so large packs pay for it only on request.
use crate::{
    archive,
    document::{check_album, extension},
    media::checkpoint,
};
use anyhow::{ensure, Context, Result};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{fs::File, io::Read, path::Path, sync::atomic::AtomicBool};

fn hex(bytes: &[u8]) -> String {
    use std::fmt::Write;
    let mut result = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        write!(result, "{byte:02x}").expect("writing to a String cannot fail");
    }
    result
}

pub(crate) fn digest_file(path: &Path, stop: &AtomicBool) -> Result<(u64, String)> {
    checkpoint(stop)?;
    let mut file = File::open(path)?;
    let size = file.metadata()?.len();
    let mut hash = Sha256::new();
    let mut block = vec![0; 256 * 1024];
    let mut seen = 0;
    loop {
        checkpoint(stop)?;
        let count = file.read(&mut block)?;
        if count == 0 {
            break;
        }
        seen += count as u64;
        ensure!(seen <= size, "文件在校验期间发生变化，请重试");
        hash.update(&block[..count]);
    }
    ensure!(seen == size, "文件在校验期间发生变化，请重试");
    Ok((seen, hex(&hash.finalize())))
}

pub fn inspect(path: &Path, deep: bool, stop: &AtomicBool) -> Result<Value> {
    checkpoint(stop)?;
    let kind = extension(path);
    ensure!(matches!(kind.as_str(), "mdm" | "mdp"), "请选择 MDM 或 MDP");
    let file = path
        .canonicalize()
        .context("无法打开归档，请确认文件未被移动")?;
    let before = archive::stamp(&file)?.context("文件不存在，请重新选择")?;
    let mut report = if kind == "mdp" {
        archive::check_pack(&file, deep, stop)?
    } else {
        check_album(&file, deep, stop)?
    };
    if deep {
        let (bytes, digest) = digest_file(&file, stop)?;
        report["file_bytes"] = bytes.into();
        report["sha256"] = digest.into();
    }
    checkpoint(stop)?;
    ensure!(
        archive::stamp(&file)? == Some(before) && path.canonicalize()? == file,
        "文件在校验期间发生变化，请重试"
    );
    Ok(report)
}

/// Reopen only the requested preview. A new file at the same path cannot
/// silently substitute a different sound for the one in a previous report.
pub fn preview(
    path: &Path,
    member: Option<&str>,
    expected: &str,
    stop: &AtomicBool,
) -> Result<Vec<u8>> {
    checkpoint(stop)?;
    ensure!(
        expected.len() == 64 && expected.bytes().all(|c| c.is_ascii_hexdigit()),
        "请先完成深度校验"
    );
    let dir;
    let mut zip = match (extension(path).as_str(), member) {
        ("mdp", Some(name)) => {
            dir = tempfile::tempdir()?;
            let single = archive::unpack_member(path, name, dir.path(), stop)?;
            archive::open(&single, false)?
        }
        ("mdm", None) => archive::open(path, false)?,
        _ => anyhow::bail!("请选择已校验的单曲或曲包成员"),
    };
    let mut audio = Vec::new();
    archive::extract(&mut zip, "demo.ogg", &mut audio, stop)?;
    ensure!(
        audio.starts_with(b"OggS\0") && hex(&Sha256::digest(&audio)).eq_ignore_ascii_case(expected),
        "选曲试听已变化，请重新校验谱包"
    );
    checkpoint(stop)?;
    Ok(audio)
}
