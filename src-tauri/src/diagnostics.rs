//! Offline diagnostics shared by the CLI and desktop. Never serialize stderr,
//! paths, host names, environment variables or song metadata in this report.
use crate::media::{checkpoint, ffmpeg, program, run};
use anyhow::{ensure, Result};
use serde::Serialize;
use std::{env::consts, fs, path::Path, sync::atomic::AtomicBool};

#[derive(Debug, Serialize)]
pub struct Check {
    name: &'static str,
    ok: bool,
    required: bool,
    detail: String,
}

#[derive(Debug, Serialize)]
pub struct Diagnostics {
    pub ok: bool,
    version: &'static str,
    platform: &'static str,
    arch: &'static str,
    checks: Vec<Check>,
}

fn version_token(name: &str, output: &[u8]) -> Option<String> {
    let mut pieces = std::str::from_utf8(output)
        .ok()?
        .lines()
        .next()?
        .split_whitespace();
    if pieces.next()? != name || pieces.next()? != "version" {
        return None;
    }
    let number = pieces.next()?;
    if number.len() > 64
        || !number.bytes().any(|b| b.is_ascii_digit())
        || !number
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b".-_+".contains(&b))
    {
        return None;
    }
    Some(number.to_owned())
}

fn tool_problem(name: &str, error: &anyhow::Error, seconds: u64) -> String {
    use std::io::ErrorKind;
    match error.downcast_ref::<std::io::Error>().map(|e| e.kind()) {
        Some(ErrorKind::TimedOut) => {
            format!("等待 {name} 响应超过 {seconds} 秒。请稍后重试，或在终端运行 {name} -version。")
        }
        Some(ErrorKind::PermissionDenied) => {
            format!("无法启动 {name}，请检查程序及所在目录的执行权限。")
        }
        Some(ErrorKind::NotFound) => {
            format!("找不到 {name}。请将它放在程序旁，或加入 PATH 并重启工作室。")
        }
        _ => format!("无法启动或运行 {name}，请在终端运行 {name} -version 检查安装。"),
    }
}

fn check_executable(name: &'static str, required: bool, stop: &AtomicBool) -> Result<Check> {
    let mut cmd = program(name);
    cmd.arg("-version");
    let timeout = 10;
    let result = run(cmd, timeout, stop);
    checkpoint(stop)?;
    let ok = result.is_ok();
    let detail = match result {
        Ok(bytes) => version_token(name, &bytes).unwrap_or_else(|| "可以启动".into()),
        Err(error) => tool_problem(name, &error, timeout),
    };
    Ok(Check {
        name,
        ok,
        required,
        detail,
    })
}

fn encode_test(dir: &Path, stop: &AtomicBool) -> Result<()> {
    // 250 ms of local silence: no need for lavfi, an input file or a device.
    let pcm = dir.join("sample.pcm");
    fs::write(&pcm, vec![0u8; 44100])?;
    let ogg = dir.join("sample.ogg");
    let mut encode = ffmpeg();
    encode
        .args(["-f", "s16le", "-ar", "44100", "-ac", "2", "-i"])
        .arg(&pcm)
        .args(["-c:a", "libvorbis", "-f", "ogg"])
        .arg(&ogg);
    run(encode, 15, stop)?;
    let mut decode = ffmpeg();
    decode.args(["-xerror", "-f", "ogg", "-i"]).arg(&ogg).args([
        "-t", "1", "-map", "0:a:0", "-ar", "44100", "-ac", "2", "-f", "s16le", "pipe:1",
    ]);
    let decoded = run(decode, 15, stop)?;
    ensure!(
        (40000..=48000).contains(&decoded.len()),
        "Vorbis 解码长度异常"
    );
    Ok(())
}

fn summary(checks: Vec<Check>) -> Diagnostics {
    Diagnostics {
        ok: checks.iter().all(|c| c.ok || !c.required),
        version: env!("CARGO_PKG_VERSION"),
        platform: consts::OS,
        arch: consts::ARCH,
        checks,
    }
}

pub fn diagnose(stop: &AtomicBool) -> Result<Diagnostics> {
    checkpoint(stop)?;
    let mut checks = vec![];
    let temp = tempfile::tempdir();
    checks.push(Check {
        name: "临时目录",
        ok: temp.is_ok(),
        required: true,
        detail: if temp.is_ok() {
            "可以创建临时目录。"
        } else {
            "请检查磁盘空间和系统临时目录的写入权限，再重新检查。"
        }
        .into(),
    });
    let Ok(temp) = temp else {
        return Ok(summary(checks));
    };
    let encoder = check_executable("ffmpeg", true, stop)?;
    let ready = encoder.ok;
    checks.push(encoder);
    let codec_ok = ready && encode_test(temp.path(), stop).is_ok();
    checkpoint(stop)?;
    checks.push(Check {
        name: "OGG Vorbis",
        required: true,
        ok: codec_ok,
        detail: if codec_ok {
            "250 毫秒静音片段编码与解码通过。"
        } else if !ready {
            "请先修复 FFmpeg，再重新检查。"
        } else {
            "编解码检查失败。请确认 ffmpeg 支持 libvorbis 编码，并检查临时目录的写入权限。"
        }
        .into(),
    });
    let mut probe = check_executable("ffprobe", false, stop)?;
    if codec_ok && probe.ok {
        let tags = crate::media::probe(&temp.path().join("sample.ogg"), stop);
        checkpoint(stop)?;
        if !tags.is_ok_and(|v| v.tracks.len() == 1) {
            probe.ok = false;
            probe.detail = "无法读取测试音轨。请检查 ffprobe 版本及安装。".into();
        }
    }
    checks.push(probe);
    Ok(summary(checks))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn report_never_includes_build_flags_or_executable_paths() {
        assert_eq!(
            version_token(
                "ffmpeg",
                b"ffmpeg version n9.1-3-git Copyright\nbuilt in /tmp/dir"
            ),
            Some("n9.1-3-git".into())
        );
        for value in [
            "ffmpeg version /tmp/private-7",
            "ffmpeg version C:\\demo2",
            "configuration: private",
            "ffprobe version 7",
            "",
        ] {
            assert_eq!(version_token("ffmpeg", value.as_bytes()), None);
        }
    }
    #[test]
    fn installation_advice_distinguishes_slow_missing_and_unexecutable_tools() {
        use std::io::{Error, ErrorKind};
        for (kind, reason) in [
            (ErrorKind::TimedOut, "超过 30 秒"),
            (ErrorKind::NotFound, "找不到"),
            (ErrorKind::PermissionDenied, "执行权限"),
            (ErrorKind::InvalidData, "检查安装"),
        ] {
            let cause = anyhow::Error::new(Error::new(kind, "private filename"))
                .context("private directory");
            let message = tool_problem("ffmpeg", &cause, 30);
            assert!(
                message.contains(reason) && message.contains("ffmpeg"),
                "{message}"
            );
            assert!(!message.contains("private"));
        }
    }
    #[test]
    fn health_check_honors_cancellation() {
        assert!(diagnose(&AtomicBool::new(true)).is_err());
    }
}
