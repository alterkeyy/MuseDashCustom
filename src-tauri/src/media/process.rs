//! Keep ownership of a media child until it exits or has actually been reaped.
use super::checkpoint;
use anyhow::{bail, ensure, Context, Result};
use process_wrap::std::{ChildWrapper, CommandWrap};
use std::{
    fs::File,
    io::{Read, Seek},
    path::Path,
    process::{ChildStdout, Command, Stdio},
    sync::atomic::AtomicBool,
    time::{Duration, Instant},
};

struct Job {
    child: Box<dyn ChildWrapper>,
    errors: File,
    name: String,
    #[cfg(windows)]
    leader_exit: Option<Instant>,
}

impl Job {
    fn spawn(mut cmd: Command, out: Stdio, stop: &AtomicBool) -> Result<Self> {
        checkpoint(stop)?;
        let errors = tempfile::tempfile()?;
        let name = Path::new(cmd.get_program())
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .into_owned();
        cmd.stdin(Stdio::null())
            .stdout(out)
            .stderr(errors.try_clone()?);
        let mut tree = CommandWrap::from(cmd);
        // A PATH entry may point at a launcher. Isolate this invocation
        // before it starts, including any workers inheriting our pipes.
        #[cfg(unix)]
        tree.wrap(process_wrap::std::ProcessGroup::leader());
        #[cfg(windows)]
        {
            use process_wrap::std::{CreationFlags, JobObject, KillOnDrop};
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            tree.wrap(CreationFlags(CREATE_NO_WINDOW))
                .wrap(JobObject)
                .wrap(KillOnDrop);
        }
        let child = tree
            .spawn()
            .with_context(|| format!("无法启动 {name}，请检查 PATH"))?;
        Ok(Self {
            child,
            errors,
            name,
            #[cfg(windows)]
            leader_exit: None,
        })
    }

    fn status(&mut self) -> std::io::Result<Option<std::process::ExitStatus>> {
        let status = self.child.try_wait()?;
        #[cfg(windows)]
        if status.is_none() && matches!(self.name.trim_end_matches(".exe"), "ffmpeg" | "ffprobe") {
            // JobObject::try_wait waits for all associated processes. In Wine,
            // a helper may outlive an already successful, synchronous FFmpeg.
            // SAFETY: only poll the native leader already polled by JobObject.
            // Child::try_wait caches the exit status. Do not move the child,
            // take any handles or change job ownership. Drop below still reaps
            // the whole job, including when the operation is cancelled.
            let leader = unsafe { self.child.try_inner_child_mut() };
            if let Some(leader) = leader {
                if let Some(code) = leader.try_wait()? {
                    let first = self.leader_exit.get_or_insert_with(Instant::now);
                    if first.elapsed() >= Duration::from_millis(300) {
                        return Ok(Some(code));
                    }
                }
            }
        }
        Ok(status)
    }

    fn wait(mut self, secs: u64, stop: &AtomicBool) -> Result<()> {
        let start = Instant::now();
        loop {
            checkpoint(stop)?;
            if start.elapsed() > Duration::from_secs(secs) {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::TimedOut,
                    format!("{} 运行超时", self.name),
                )
                .into());
            }
            if let Some(status) = self.status()? {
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

pub(crate) fn run(cmd: Command, secs: u64, stop: &AtomicBool) -> Result<Vec<u8>> {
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
    cmd: Command,
    secs: u64,
    stop: &AtomicBool,
    read: impl FnOnce(ChildStdout) -> Result<T> + Send,
) -> Result<T> {
    let mut job = Job::spawn(cmd, Stdio::piped(), stop)?;
    let output = job.child.stdout().take().context("无法读取音频输出")?;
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
    #[cfg(windows)]
    #[test]
    fn completed_encoder_does_not_wait_for_an_idle_helper() -> Result<()> {
        const CHILD: &str = "MDC_TEST_IDLE_HELPER";
        const THIS: &str =
            "media::process::tests::completed_encoder_does_not_wait_for_an_idle_helper";
        if let Ok(mode) = std::env::var(CHILD) {
            if mode == "idle" {
                std::thread::sleep(Duration::from_secs(8));
            } else {
                // The outer job owns this helper. Its handle must be closed when
                // the leader exits, and the job must reap the idle descendant.
                let helper = Command::new(std::env::current_exe()?)
                    .env(CHILD, "idle")
                    .args(["--exact", THIS])
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .spawn()?;
                drop(helper);
                println!("leader finished");
            }
            return Ok(());
        }
        let dir = tempfile::tempdir()?;
        let binary = dir.path().join("ffmpeg.exe");
        std::fs::copy(std::env::current_exe()?, &binary)?;
        let mut cmd = Command::new(&binary);
        cmd.env(CHILD, "start")
            .args(["--exact", THIS, "--nocapture"]);
        let output = run(cmd, 5, &AtomicBool::new(false))?;
        ensure!(
            String::from_utf8_lossy(&output).contains("leader finished"),
            "encoder did not complete"
        );
        Ok(())
    }

    #[test]
    fn expired_deadline_is_not_reported_as_an_absent_tool() {
        let mut cmd = super::super::ffmpeg();
        cmd.args([
            "-re",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:d=1",
            "-f",
            "null",
            "-",
        ]);
        let err = run(cmd, 0, &AtomicBool::new(false)).unwrap_err();
        assert_eq!(
            err.downcast_ref::<std::io::Error>().map(|e| e.kind()),
            Some(std::io::ErrorKind::TimedOut)
        );
        assert!(err.to_string().contains("超时"));
    }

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
            let mut cmd = super::super::ffmpeg();
            cmd.args(["-re", "-f", "s16le", "-ar", "44100", "-ac", "1", "-i"])
                .arg(&raw)
                .args(["-f", "s16le", "pipe:1"]);
            pipe(cmd, 5, &stop, |mut out| {
                std::io::copy(&mut out, &mut std::io::sink())?;
                Ok(())
            })
            .unwrap_err()
        });
        assert!(error.to_string().contains("取消"));
        assert!(start.elapsed() < Duration::from_secs(4));
        Ok(())
    }
    // A launcher (for example a package manager shim) may start another
    // process which inherits stdout. Stopping only the launcher leaves the
    // PCM reader blocked until the full media source finishes.
    #[test]
    fn cancellation_stops_the_decoder_behind_a_launcher() -> Result<()> {
        const CHILD: &str = "MDC_TEST_PCM_LAUNCHER";
        if std::env::var_os(CHILD).is_some() {
            let status = super::super::ffmpeg()
                .args([
                    "-re",
                    "-f",
                    "s16le",
                    "-ar",
                    "44100",
                    "-ac",
                    "1",
                    "-i",
                    "fixture.pcm",
                    "-f",
                    "s16le",
                    "pipe:1",
                ])
                .status()?;
            ensure!(status.success(), "test decoder failed");
            return Ok(());
        }
        let dir = tempfile::tempdir()?;
        File::create(dir.path().join("fixture.pcm"))?.set_len(44100 * 2 * 8)?;
        let mut launcher = Command::new(std::env::current_exe()?);
        launcher.current_dir(dir.path()).env(CHILD, "1").args([
            "--exact",
            "media::process::tests::cancellation_stops_the_decoder_behind_a_launcher",
            "--nocapture",
        ]);
        let stop = AtomicBool::new(false);
        let mut cancelled = None;
        let result = pipe(launcher, 20, &stop, |mut stream| {
            // Far more than the libtest header. Begin timing only once the
            // actual decoder is demonstrably alive, independent of cold startup.
            let mut packet = [0; 4096];
            stream.read_exact(&mut packet)?;
            cancelled = Some(Instant::now());
            stop.store(true, Ordering::Relaxed);
            std::io::copy(&mut stream, &mut std::io::sink())?;
            Ok(())
        });
        let elapsed = cancelled.context("wrapper never delivered PCM")?.elapsed();
        ensure!(
            result.unwrap_err().to_string().contains("取消"),
            "missing cancellation"
        );
        ensure!(
            elapsed < Duration::from_secs(4),
            "reader remained blocked for {elapsed:?}"
        );
        Ok(())
    }
}
