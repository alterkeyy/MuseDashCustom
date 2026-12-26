use super::{checkpoint, ffmpeg, process::pipe, run, vorbis::sample_hint};
use crate::dsp::RATE;
use anyhow::{ensure, Context, Result};
use std::{
    fs,
    io::{self, Read, Seek},
    path::Path,
    process::Command,
    sync::atomic::AtomicBool,
};

// Keep one sample clock for both editing and analysis. Saved projects only
// need the envelope, but must still validate every sample and the exact length.
fn command(src: &Path, left: bool) -> Command {
    let mut cmd = ffmpeg();
    cmd.arg("-xerror").arg("-i").arg(src);
    if left {
        cmd.args(["-af", "pan=mono|c0=c0"]);
    }
    cmd.args(["-t", "1201", "-ac", "1", "-ar", "11025", "-f", "f32le"]);
    cmd
}

fn channel(src: &Path, left: bool, stop: &AtomicBool) -> Result<tempfile::NamedTempFile> {
    let file = tempfile::Builder::new().suffix(".pcm").tempfile()?;
    let mut cmd = command(src, left);
    cmd.arg(file.path());
    run(cmd, 600, stop)?;
    Ok(file)
}

#[derive(Debug)]
pub(crate) struct Signal {
    pub count: usize,
    pub wave: Vec<f32>,
    pub samples: Option<Vec<f32>>,
}

impl Signal {
    fn peak(&self) -> f32 {
        self.wave.iter().copied().fold(0., f32::max)
    }

    fn normalize(&mut self) {
        let peak = self.peak();
        if peak > 1e-6 && peak < 0.03 {
            let gain = 0.5 / peak;
            for x in self
                .wave
                .iter_mut()
                .chain(self.samples.iter_mut().flatten())
            {
                *x *= gain;
            }
        }
    }
}

// Partition the decoded stream at exactly the same integral boundaries as
// dsp::wave. One bucket is at most 7,350 samples even at the 20 minute limit.
fn read_signal(file: &mut fs::File, retain: bool, stop: &AtomicBool) -> Result<Signal> {
    let bytes = file.metadata()?.len();
    ensure!(bytes.is_multiple_of(4), "音频采样数据不完整");
    let count = usize::try_from(bytes / 4)?;
    file.rewind()?;
    points(
        &mut io::BufReader::with_capacity(65536, file),
        count,
        retain,
        stop,
    )
}

fn points(input: &mut impl Read, count: usize, retain: bool, stop: &AtomicBool) -> Result<Signal> {
    ensure!(
        (RATE * 3..=RATE * 1200).contains(&count),
        "请导入 3 秒至 20 分钟的音轨，长文件可先指定片段"
    );
    let mut samples = retain.then(|| Vec::with_capacity(count));
    let mut wave = Vec::with_capacity(crate::dsp::WAVE_POINTS);
    let mut block = vec![0u8; count.div_ceil(crate::dsp::WAVE_POINTS) * 4];
    let mut start = 0;
    for i in 1..=crate::dsp::WAVE_POINTS {
        checkpoint(stop)?;
        let end = (i as u64 * count as u64 / crate::dsp::WAVE_POINTS as u64) as usize;
        let chunk = &mut block[..4 * (end - start)];
        input.read_exact(chunk)?;
        let mut peak = 0f32;
        for bytes in chunk.chunks_exact(4) {
            let value = f32::from_le_bytes(bytes.try_into().unwrap());
            ensure!(value.is_finite(), "音频包含异常样本");
            peak = peak.max(value.abs());
            if let Some(pcm) = &mut samples {
                pcm.push(value);
            }
        }
        wave.push(peak);
        start = end;
    }
    Ok(Signal {
        count,
        wave,
        samples,
    })
}

// A hint is accepted only if the complete FFmpeg output contains exactly the
// predicted number of samples. Decode again via a private file on mismatch.
fn stream_overview(
    src: &Path,
    left: bool,
    count: usize,
    stop: &AtomicBool,
) -> Result<Option<Signal>> {
    let mut cmd = command(src, left);
    cmd.arg("pipe:1");
    pipe(cmd, 600, stop, |stream| {
        let mut input = io::BufReader::with_capacity(65536, stream);
        let signal = match points(&mut input, count, false, stop) {
            Ok(signal) => signal,
            Err(error)
                if error
                    .downcast_ref::<io::Error>()
                    .is_some_and(|e| e.kind() == io::ErrorKind::UnexpectedEof) =>
            {
                return Ok(None)
            }
            Err(error) => return Err(error),
        };
        // Drain the remainder so FFmpeg can report a real decode failure.
        let mut bytes = 0;
        let mut rest = [0u8; 8192];
        loop {
            checkpoint(stop)?;
            let size = input.read(&mut rest)?;
            if size == 0 {
                break;
            }
            bytes += size;
            ensure!(bytes <= RATE * 1201 * 4, "音频输出超过限制");
        }
        Ok((bytes == 0).then_some(signal))
    })
}

fn decode(
    src: &Path,
    left: bool,
    retain: bool,
    hint: Option<usize>,
    stop: &AtomicBool,
) -> Result<Signal> {
    if let Some(count) = hint {
        if let Some(wave) = stream_overview(src, left, count, stop)? {
            return Ok(wave);
        }
    }
    read_signal(channel(src, left, stop)?.as_file_mut(), retain, stop)
}

pub(crate) fn signal(src: &Path, retain: bool, stop: &AtomicBool) -> Result<Signal> {
    checkpoint(stop)?;
    let hint = if retain { None } else { sample_hint(src) };
    let mut mix = decode(src, false, retain, hint, stop)?;
    let max = mix.peak();
    if max < 0.03 {
        if retain {
            let mut fallback = channel(src, true, stop)?;
            let left = read_signal(fallback.as_file_mut(), false, stop)?;
            if left.peak() > max * 4. {
                // Keep only one full sample buffer, even for anti-phase input.
                drop(mix);
                mix = read_signal(fallback.as_file_mut(), true, stop)?;
            }
        } else {
            let left = decode(src, true, false, hint, stop)?;
            if left.peak() > max * 4. {
                mix = left;
            }
        }
        mix.normalize();
    }
    Ok(mix)
}

pub fn samples(src: &Path, stop: &AtomicBool) -> Result<Vec<f32>> {
    signal(src, true, stop)?.samples.context("缺少音频样本")
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn streamed_wave_requires_exact_length_and_matches_the_file_path() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let source = temp.path().join("source.wav");
        super::super::demo(&source)?;
        let stop = &AtomicBool::new(false);
        super::super::convert(&source, temp.path(), &Default::default(), stop)?;
        let compressed = temp.path().join("music.ogg");
        let full = signal(&compressed, true, stop)?;
        let count = sample_hint(&compressed).unwrap();
        assert_eq!(count, full.count);
        let wave = stream_overview(&compressed, false, count, stop)?.unwrap();
        assert_eq!(wave.wave, full.wave);
        assert!(wave.samples.is_none());
        for wrong in [count - 1, count + 1] {
            assert!(stream_overview(&compressed, false, wrong, stop)?.is_none());
            assert_eq!(
                decode(&compressed, false, false, Some(wrong), stop)?.wave,
                full.wave
            );
        }
        Ok(())
    }

    #[test]
    fn opposite_phase_quiet_stereo_uses_the_same_channel_for_both_views() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("phase.wav");
        let mut out = hound::WavWriter::create(
            &path,
            hound::WavSpec {
                channels: 2,
                sample_rate: RATE as u32,
                bits_per_sample: 16,
                sample_format: hound::SampleFormat::Int,
            },
        )?;
        for i in 0..RATE * 3 + 5 {
            let amplitude = (i % 201) as i16 - 100;
            out.write_sample(amplitude)?;
            out.write_sample(-amplitude)?;
        }
        out.finalize()?;
        let stop = &AtomicBool::new(false);
        let full = signal(&path, true, stop)?;
        let reduced = signal(&path, false, stop)?;
        assert_eq!(full.count, RATE * 3 + 5);
        assert_eq!(full.count, reduced.count);
        assert_eq!(full.wave, reduced.wave);
        assert!((full.peak() - 0.5).abs() < 1e-6);
        assert_eq!(
            full.wave,
            crate::dsp::wave(full.samples.as_deref().unwrap())
        );
        Ok(())
    }

    #[test]
    fn compact_wave_is_sample_exact_for_non_integral_buckets_and_low_gain() -> Result<()> {
        let stop = AtomicBool::new(false);
        let mut file = tempfile::tempfile()?;
        let pcm: Vec<f32> = (0..RATE * 3 + 17)
            .map(|i| ((i * 153 % 701) as f32 - 350.) / 35000.)
            .collect();
        file.write_all(&pcm.iter().flat_map(|s| s.to_le_bytes()).collect::<Vec<_>>())?;
        let mut full = read_signal(&mut file, true, &stop)?;
        let mut compact = read_signal(&mut file, false, &stop)?;
        assert_eq!(compact.count, pcm.len());
        assert_eq!(full.samples.as_deref(), Some(pcm.as_slice()));
        assert!(compact.samples.is_none());
        assert_eq!(compact.wave, crate::dsp::wave(&pcm));
        assert_eq!(compact.wave, full.wave);
        full.normalize();
        compact.normalize();
        assert_eq!(
            compact.wave,
            crate::dsp::wave(full.samples.as_deref().unwrap())
        );
        assert_eq!(compact.peak(), 0.5);
        assert!(read_signal(&mut file, false, &AtomicBool::new(true)).is_err());
        file.rewind()?;
        file.write_all(&f32::NAN.to_le_bytes())?;
        assert!(read_signal(&mut file, false, &stop).is_err());
        file.set_len(4 * (RATE as u64 * 3) - 1)?;
        assert!(read_signal(&mut file, false, &stop).is_err());
        file.set_len(4 * (RATE as u64 * 1200 + 1))?;
        assert!(read_signal(&mut file, false, &stop).is_err());
        Ok(())
    }
}
