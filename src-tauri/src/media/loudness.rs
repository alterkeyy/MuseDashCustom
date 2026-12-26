//! Measure the selected full mix before export gain, including the actual fades.
//! Only a fixed gain suggestion is written to Settings; never store the signal
//! or the computed meter profile in project.json.
use super::{checkpoint, ffmpeg, mix_filters, process::pipe};
use crate::model::Settings;
use anyhow::{ensure, Context, Result};
use ebur128::{EbuR128, Mode};
use serde::Serialize;
use std::{
    io::{self, Read},
    path::Path,
    sync::atomic::AtomicBool,
};

const RATE: usize = 44100;
const CHANNELS: usize = 2;
// 100 ms blocks give a useful seek location, with bounded memory even at 20 min.
const BLOCK: usize = RATE / 10;
pub const CEILING: f64 = -1.5;
pub const TARGETS: [i8; 5] = [-20, -18, -16, -14, -12];

#[derive(Debug, Serialize)]
pub struct Measurement {
    pub integrated_lufs: f64,
    pub true_peak_dbtp: f64,
    pub range_lu: Option<f64>,
    /// Song time at the start of the loudest 100 ms block.
    pub peak_at: f64,
    pub start: f64,
    pub duration: f64,
    /// Maximum true peak per second of the selected mix, floor at -96 dBTP.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub peaks: Vec<f64>,
}

#[derive(Debug, Serialize)]
pub struct Adjustment {
    pub target_lufs: f64,
    pub gain_db: f64,
    pub estimated_lufs: f64,
    pub estimated_peak_dbtp: f64,
    pub limited_by: Option<&'static str>,
}

pub fn check_target(target: f64) -> Result<()> {
    ensure!(
        (-24.0..=-10.0).contains(&target),
        "目标响度应为 -24 至 -10 LUFS"
    );
    Ok(())
}

impl Measurement {
    pub fn suggest(&self, target: f64) -> Result<Adjustment> {
        check_target(target)?;
        // Round the allowed boost down, never past the peak ceiling.
        let peak_cap = ((CEILING - self.true_peak_dbtp) * 10.).floor() / 10.;
        ensure!(peak_cap >= -24., "所需衰减超过可用范围，请先检查原曲电平");
        let wanted = ((target - self.integrated_lufs) * 10.).round() / 10.;
        let gain = wanted.clamp(-24., peak_cap.min(12.));
        let limit = if wanted > peak_cap && peak_cap <= 12. {
            Some("peak")
        } else if wanted != gain {
            Some("gain")
        } else {
            None
        };
        Ok(Adjustment {
            target_lufs: target,
            gain_db: gain,
            estimated_lufs: self.integrated_lufs + gain,
            estimated_peak_dbtp: self.true_peak_dbtp + gain,
            limited_by: limit,
        })
    }
}

fn analyze(
    mut source: impl Read,
    start: f64,
    duration: f64,
    stop: &AtomicBool,
) -> Result<Measurement> {
    let mut meter = EbuR128::new(
        CHANNELS as u32,
        RATE as u32,
        Mode::I | Mode::TRUE_PEAK | Mode::LRA,
    )?;
    let mut input = vec![0; BLOCK * CHANNELS * 4];
    let mut samples = Vec::with_capacity(BLOCK * CHANNELS);
    let mut peaks: Vec<f64> = vec![];
    let (mut maximum, mut position) = (0.0, 0);
    let mut frames = 0;
    loop {
        checkpoint(stop)?;
        let mut consumed = 0;
        while consumed < input.len() {
            match source.read(&mut input[consumed..]) {
                Ok(0) => break,
                Ok(n) => consumed += n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e.into()),
            }
        }
        if consumed == 0 {
            break;
        }
        ensure!(consumed % (CHANNELS * 4) == 0, "响度测量收到不完整的音频帧");
        samples.clear();
        for b in input[..consumed].chunks_exact(4) {
            let s = f32::from_le_bytes(b.try_into().unwrap());
            ensure!(s.is_finite(), "不能测量异常音频样本");
            samples.push(s);
        }
        meter.add_frames_f32(&samples)?;
        let peak = meter.prev_true_peak(0)?.max(meter.prev_true_peak(1)?);
        ensure!(peak.is_finite(), "无法测量音频峰值");
        if peak > maximum {
            maximum = peak;
            position = frames;
        }
        if frames % RATE == 0 {
            peaks.push(-96.0);
        }
        let interval = peaks.last_mut().context("无法建立峰值概览")?;
        *interval = interval.max(20. * peak.log10());
        frames += samples.len() / CHANNELS;
        ensure!(frames <= RATE * 1201, "响度测量超出时间范围");
    }
    checkpoint(stop)?;
    ensure!(
        (frames as f64 / RATE as f64 - duration).abs() <= 0.08,
        "解码片段长度不一致，未更改增益"
    );
    let integrated_lufs = meter.loudness_global()?;
    ensure!(
        maximum > 0.0 && integrated_lufs.is_finite(),
        "所选片段静音或电平太低，无法给出响度建议"
    );
    let range = meter.loudness_range()?;
    Ok(Measurement {
        start,
        duration,
        integrated_lufs,
        true_peak_dbtp: 20. * maximum.log10(),
        peak_at: start + position as f64 / RATE as f64,
        range_lu: (range.is_finite() && frames >= 6 * RATE).then_some(range),
        peaks,
    })
}

pub fn measure(
    music: &Path,
    cfg: &Settings,
    duration: f64,
    stop: &AtomicBool,
) -> Result<Measurement> {
    checkpoint(stop)?;
    let full = cfg.duration(duration)?;
    let mut command = ffmpeg();
    command
        .args(["-xerror", "-ss"])
        .arg(format!("{:.6}", cfg.start))
        .arg("-i")
        .arg(music)
        .args(["-map", "0:a:0", "-t"])
        .arg(format!("{full:.6}"))
        .arg("-af")
        .arg(mix_filters(0., cfg.fade, full, 0.))
        .args(["-ar", "44100", "-ac", "2", "-f", "f32le", "pipe:1"]);
    pipe(command, 600, stop, |input| {
        analyze(input, cfg.start, full, stop)
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn stereo(phase: f32) -> Vec<u8> {
        let sample = (0..RATE * 7).flat_map(|i| {
            let amp = if i < RATE * 5 { 0.08 } else { 0.4 };
            let value =
                ((i as f64 * std::f64::consts::TAU * 1000. / RATE as f64).sin() * amp) as f32;
            [value, value * phase]
        });
        sample.flat_map(f32::to_le_bytes).collect()
    }

    #[test]
    fn stereo_is_measured_per_channel_and_keeps_absolute_time() -> Result<()> {
        let stop = &AtomicBool::new(false);
        let a = analyze(Cursor::new(stereo(1.)), 2.25, 7., stop)?;
        let b = analyze(Cursor::new(stereo(-1.)), 2.25, 7., stop)?;
        assert_eq!(a.integrated_lufs, b.integrated_lufs);
        assert_eq!(a.true_peak_dbtp, b.true_peak_dbtp);
        assert_eq!(a.peaks.len(), 7);
        assert!(a.peak_at >= 7.25 && a.peak_at < 9.25);
        assert!((a.true_peak_dbtp - 20. * 0.4_f64.log10()).abs() < 0.3);
        assert!(a.peaks[5] > a.peaks[2] + 12.);
        assert!(a.range_lu.is_some());
        Ok(())
    }

    #[test]
    fn fixed_gain_preserves_headroom_and_handles_limits() -> Result<()> {
        let mut reading = Measurement {
            integrated_lufs: -23.,
            true_peak_dbtp: -3.79,
            range_lu: None,
            peak_at: 0.,
            start: 0.,
            duration: 5.,
            peaks: vec![],
        };
        let plan = reading.suggest(-16.)?;
        assert_eq!(plan.gain_db, 2.2);
        assert_eq!(plan.limited_by, Some("peak"));
        assert!(plan.estimated_peak_dbtp <= CEILING);
        reading.true_peak_dbtp = -31.;
        reading.integrated_lufs = -48.;
        assert_eq!(reading.suggest(-18.)?.gain_db, 12.);
        assert_eq!(reading.suggest(-18.)?.limited_by, Some("gain"));
        reading.integrated_lufs = -12.;
        assert_eq!(reading.suggest(-16.)?.gain_db, -4.);
        assert_eq!(reading.suggest(-16.)?.limited_by, None);
        reading.true_peak_dbtp = 24.;
        assert!(reading.suggest(-20.).is_err());
        for bad in [f64::NAN, -9.99, -24.01] {
            assert!(check_target(bad).is_err())
        }
        Ok(())
    }

    #[test]
    fn reject_silence_partial_frames_invalid_samples_and_cancellation() {
        let stop = AtomicBool::new(false);
        let bad = f32::NAN.to_le_bytes();
        for input in [
            vec![],
            vec![0; 77],
            [bad, bad].concat(),
            vec![0; 3 * RATE * CHANNELS * 4],
        ] {
            assert!(analyze(Cursor::new(input), 0., 3., &stop).is_err());
        }
        stop.store(true, std::sync::atomic::Ordering::Relaxed);
        let err = analyze(io::empty(), 0., 3., &stop).unwrap_err();
        assert!(err.to_string().contains("取消"));
    }
}
