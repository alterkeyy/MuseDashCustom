//! Offline timing proof. Cue the serialized BMS schedule rather than unquantized edits.
use crate::{
    archive, bms,
    document::{extension, Document},
    media::{self, Render},
    model::*,
};
use anyhow::{ensure, Result};
use serde_json::{json, Value};
use std::{f64::consts::TAU, fs::File, path::Path, sync::atomic::AtomicBool};
const RATE: usize = 22050;
type Cue<'a> = (usize, u8, &'a str);
fn cues(notes: &[Note]) -> Result<Vec<Cue<'_>>> {
    let mut out = vec![];
    for (a, b) in groups(notes)? {
        let Note(start, lane, code) = &notes[a];
        let end = notes[b].0;
        let mut push = |s: f64, l, c| out.push(((s * RATE as f64).round() as usize, l, c));
        push(*start, *lane, code.as_str());
        match code.as_str() {
            "0G" => {
                let mut t = *start + 0.12;
                while t < end - 1e-9 {
                    push(t, *lane, "0G");
                    t += 0.12;
                }
            }
            "0F" => push(end, *lane, "release"),
            "0E" => push(*start, 12, "0E"),
            _ => {}
        }
    }
    out.sort_unstable_by_key(|e| e.0);
    Ok(out)
}

fn click(buffer: &mut [f32], lane: u8, code: &str) {
    let base = if lane == 11 { 1240. } else { 640. };
    let (hz, glide, len, volume) = match code {
        "0H" => (490., -300., 0.14, 0.63),
        "0F" => (base, 420., 0.11, 0.63),
        "release" => (base, -350., 0.09, 0.47),
        "0G" => (base, 0., 0.035, 0.63),
        "0E" => (base, 0., 0.055, 0.46),
        "22" | "23" => (1780., 0., 0.055, 0.34),
        "04" | "0A" => (base, 0., 0.055, 0.86),
        _ => (base, 0., 0.055, 0.63),
    };
    for (i, y) in buffer
        .iter_mut()
        .take((len * RATE as f64) as usize)
        .enumerate()
    {
        let t = i as f64 / RATE as f64;
        let phase = TAU * t * (hz + 0.5 * glide * t / len);
        let envelope =
            (t / 0.0015).min(1.) * (-4. * t / len).exp() * ((len - t) / 0.006).clamp(0., 1.);
        *y += (volume * envelope * phase.sin()) as f32;
    }
}

fn render_cues(path: &Path, notes: &[Note], length: f64, stop: &AtomicBool) -> Result<()> {
    let mut wave = hound::WavWriter::create(
        path,
        hound::WavSpec {
            channels: 1,
            sample_rate: RATE as u32,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        },
    )?;
    let mut ticks = cues(notes)?.into_iter().peekable();
    let count = (length * RATE as f64).round() as usize;
    // Keep one second of audio plus room for a cue extending beyond the block.
    let mut buffer = vec![0f32; RATE + RATE / 4];
    for first in (0..count).step_by(RATE) {
        media::checkpoint(stop)?;
        while let Some((at, lane, code)) = ticks.next_if(|n| n.0 < first + RATE) {
            click(&mut buffer[at - first..], lane, code);
        }
        for y in &buffer[..RATE.min(count - first)] {
            wave.write_sample((y.clamp(-1., 1.) * 32767.) as i16)?;
        }
        buffer.copy_within(RATE.., 0);
        buffer[RATE / 4..].fill(0.);
    }
    wave.finalize()?;
    Ok(())
}

impl Document {
    pub fn guide(
        &self,
        target: &Path,
        cfg: &Settings,
        level: u8,
        overwrite: impl Into<archive::Publish>,
        stop: &AtomicBool,
    ) -> Result<Value> {
        ensure!(extension(target) == "ogg", "校对音频请使用 .ogg 后缀");
        if let Some(src) = &self.source {
            ensure!(
                !target.exists() || src.canonicalize()? != target.canonicalize()?,
                "请勿覆盖原曲"
            );
        }
        let mut cfg = cfg.clone();
        cfg.levels = vec![level];
        let (_, sheets, _) = self.compile(&cfg)?;
        let (notes, _) = bms::decode(sheets[0].1.as_bytes(), &cfg, level)?;
        let length = cfg.duration(self.duration)?;
        let dir = tempfile::tempdir_in(self.temp.path())?;
        archive::atomic(
            target,
            overwrite,
            stop,
            |file| {
                let cue = dir.path().join("guide.wav");
                let mixed = dir.path().join("mixed.ogg");
                render_cues(&cue, &notes, length, stop)?;
                media::render(
                    self.temp.path(),
                    &mixed,
                    &cfg,
                    self.duration,
                    Render::Guide(&cue),
                    stop,
                )?;
                archive::copy_bounded(&mut File::open(mixed)?, file, archive::MAX_SONG, stop)?;
                Ok(())
            },
            |path| {
                let duration = media::decode_duration(path, stop)?;
                ensure!((duration - length).abs() <= 0.08, "校对音频时长异常");
                Ok(
                    json!({"ok":true,"level":level,"events":notes.len(),"duration_seconds":duration}),
                )
            },
        )
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn cross_release_double_and_mash() -> Result<()> {
        let notes = vec![
            Note::new(0.95, 11, "0F"),
            Note::new(1.04, 12, "01"),
            Note::new(1.5, 11, "0F"),
            Note::new(2., 11, "0E"),
            Note::new(2., 12, "0E"),
            Note::new(2.3, 11, "0G"),
            Note::new(2.6, 11, "0G"),
        ];
        let events = cues(&notes)?;
        assert_eq!(events.len(), 8);
        assert_eq!(events[2].2, "release");
        assert_eq!(events[3].0, events[4].0);
        let tmp = tempfile::tempdir()?;
        let path = tmp.path().join("guide.wav");
        render_cues(&path, &notes, 3., &AtomicBool::new(false))?;
        let pcm = hound::WavReader::open(path)?
            .into_samples::<i16>()
            .collect::<Result<Vec<_>, _>>()?;
        assert_eq!(pcm.len(), 3 * RATE);
        assert!(pcm[RATE..RATE + 150].iter().any(|&v| v != 0));
        Ok(())
    }
}
