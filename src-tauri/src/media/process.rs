//! Keep ownership of a media child until it exits or has actually been reaped.
use super::checkpoint;
use anyhow::{bail, ensure, Context, Result};
use std::{
    fs::File,
    io::{Read, Seek},
    path::Path,
    process::{Child, ChildStdout, Command, Stdio},
    sync::atomic::AtomicBool,
    time::{Duration, Instant},
};

struct Job {
    child: Child,
    errors: File,
    name: String,
}

impl Job {
    fn spawn(cmd: &mut Command, out: Stdio, stop: &AtomicBool) -> Result<Self> {
        checkpoint(stop)?;
        let errors = tempfile::tempfile()?;
        let name = Path::new(cmd.get_program())
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned();
        let child = cmd
            .stdin(Stdio::null())
            .stdout(out)
            .stderr(errors.try_clone()?)
            .spawn()
            .with_context(|| format!("无法启动 {name}，请检查 PATH"))?;
        Ok(Self {
            child,
            errors,
            name,
        })
    }

    fn wait(mut self, secs: u64, stop: &AtomicBool) -> Result<()> {
        let start = Instant::now();
        loop {
            checkpoint(stop)?;
            ensure!(
                start.elapsed() <= Duration::from_secs(secs),
                "{} 运行超时",
                self.name
            );
            if let Some(status) = self.child.try_wait()? {
                if status.success() {
                    return Ok(());
                }
                self.errors.rewind()?;
                let mut msg = vec![];
                self.errors.by_ref().take(1300).read_to_end(&mut msg)?;
                bail!("{} 失败 · {}", self.name, String::from_utf8_lossy(&msg))
            }
            std::thread::sleep(Duration::from_millis(25));
        }
    }
}

impl Drop for Job {
    fn drop(&mut self) {
        if !matches!(self.child.try_wait(), Ok(Some(_))) {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}

pub(crate) fn run(cmd: &mut Command, secs: u64, stop: &AtomicBool) -> Result<Vec<u8>> {
    checkpoint(stop)?;
    let mut output = tempfile::tempfile()?;
    Job::spawn(cmd, output.try_clone()?.into(), stop)?.wait(secs, stop)?;
    let size = output.metadata()?.len();
    ensure!(size <= 2 * 1024 * 1024, "媒体信息过大");
    let mut bytes = Vec::with_capacity(size as usize);
    output.rewind()?;
    output.read_to_end(&mut bytes)?;
    Ok(bytes)
}

/// Only for the direct FFmpeg decoder. Drain stdout independently while the
/// caller monitors cancellation. Job::wait drops/kills the writer before join.
pub(super) fn pipe<T: Send>(
    cmd: &mut Command,
    secs: u64,
    stop: &AtomicBool,
    read: impl FnOnce(ChildStdout) -> Result<T> + Send,
) -> Result<T> {
    let mut job = Job::spawn(cmd, Stdio::piped(), stop)?;
    let output = job.child.stdout.take().context("无法读取音频输出")?;
    std::thread::scope(|threads| {
        let reader = std::thread::Builder::new()
            .name("pcm-reader".into())
            .spawn_scoped(threads, move || read(output))?;
        let status = job.wait(secs, stop);
        let result = reader
            .join()
            .map_err(|_| anyhow::anyhow!("读取音频时发生内部错误"))?;
        status?;
        result
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::Ordering;
    #[test]
    fn cancellation_unblocks_a_live_reader_and_reaps_the_decoder() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let raw = dir.path().join("silence.pcm");
        File::create(&raw)?.set_len(44100 * 2 * 10)?;
        let stop = AtomicBool::new(false);
        let start = Instant::now();
        let error = std::thread::scope(|s| {
            s.spawn(|| {
                std::thread::sleep(Duration::from_millis(180));
                stop.store(true, Ordering::Relaxed);
            });
            pipe(
                super::super::ffmpeg()
                    .args(["-re", "-f", "s16le", "-ar", "44100", "-ac", "1", "-i"])
                    .arg(&raw)
                    .args(["-f", "s16le", "pipe:1"]),
                5,
                &stop,
                |mut out| {
                    std::io::copy(&mut out, &mut std::io::sink())?;
                    Ok(())
                },
            )
            .unwrap_err()
        });
        assert!(error.to_string().contains("取消"));
        assert!(start.elapsed() < Duration::from_secs(4));
        Ok(())
    }
}
