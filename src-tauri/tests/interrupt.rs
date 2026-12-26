//! Only signal the subprocess created by this test, never the test runner,
//! shared terminal or an unrelated FFmpeg process.
#![cfg(unix)]
use anyhow::{ensure, Result};
use nix::{
    sys::signal::{kill, Signal},
    unistd::Pid,
};
use std::{
    fs,
    process::{Command, Stdio},
    time::{Duration, Instant},
};

#[test]
fn interrupted_import_reaps_ffmpeg_and_cleans_its_private_files() -> Result<()> {
    let root = tempfile::tempdir()?;
    let scratch = root.path().join("scratch");
    fs::create_dir(&scratch)?;
    let input = root.path().join("slow.wav");
    let output = root.path().join("prior.mdm");
    let mut source = hound::WavWriter::create(
        &input,
        hound::WavSpec {
            channels: 1,
            sample_rate: 8000,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        },
    )?;
    for _ in 0..300 * 8000 {
        source.write_sample(0_i16)?;
    }
    source.finalize()?;
    fs::write(&output, b"prior content")?;
    for signal in [Signal::SIGINT, Signal::SIGTERM] {
        let mut child = Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg("generate")
            .arg(&input)
            .arg("-o")
            .arg(&output)
            .arg("--overwrite")
            .env("TMPDIR", &scratch)
            .stderr(Stdio::piped())
            .stdout(Stdio::null())
            .spawn()?;
        let start = Instant::now();
        let mut requested = None;
        while child.try_wait()?.is_none() {
            if requested.is_none()
                && fs::read_dir(&scratch)?
                    .flatten()
                    .any(|entry| entry.path().join("music.ogg").is_file())
            {
                kill(Pid::from_raw(child.id() as i32), signal)?;
                requested = Some(Instant::now());
            }
            if start.elapsed() > Duration::from_secs(20) {
                let _ = child.kill();
                let _ = child.wait();
                anyhow::bail!("test CLI did not finish");
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        let result = child.wait_with_output()?;
        let msg = String::from_utf8_lossy(&result.stderr);
        ensure!(requested.is_some(), "decoder was never reached: {msg}");
        assert_eq!(result.status.code(), Some(130), "{msg}");
        assert!(msg.contains("任务已取消"), "{msg}");
        assert!(requested.unwrap().elapsed() < Duration::from_secs(4));
        assert_eq!(fs::read(&output)?, b"prior content");
        assert_eq!(fs::read_dir(&scratch)?.count(), 0);
    }
    Ok(())
}
