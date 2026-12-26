//! Exported guides use the serialized BMS clock. Trial excerpts follow the
//! editable chart on the screen, before final crop and quantization.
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
fn cues(notes: &[Note], origin: f64) -> Result<Vec<Cue<'_>>> {
    let mut out = vec![];
    for (a, b) in groups(notes)? {
        let Note(start, lane, code) = &notes[a];
        let end = notes[b].0;
        let mut push = |s: f64, l, c| {
            if s >= origin {
                out.push((((s - origin) * RATE as f64).round() as usize, l, c))
            }
        };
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

fn render_cues(
    path: &Path,
    notes: &[Note],
    origin: f64,
    length: f64,
    stop: &AtomicBool,
) -> Result<()> {
    let mut wave = hound::WavWriter::create(
        path,
        hound::WavSpec {
            channels: 1,
            sample_rate: RATE as u32,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        },
    )?;
    let mut ticks = cues(notes, origin)?.into_iter().peekable();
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
    pub(crate) fn audition(
        &self,
        notes: &[Note],
        (start, end): (f64, f64),
        stop: &AtomicBool,
    ) -> Result<Vec<u8>> {
        let length = end - start;
        ensure!(
            start >= 0.0 && end <= self.duration + 0.001 && (0.249..=8.001).contains(&length),
            "试编片段范围异常"
        );
        media::checkpoint(stop)?;
        let dir = tempfile::tempdir_in(self.temp.path())?;
        let cue = dir.path().join("ticks.wav");
        let out = dir.path().join("audition.ogg");
        render_cues(&cue, notes, start, length, stop)?;
        media::render(
            self.temp.path(),
            &out,
            &Settings::default(),
            self.duration,
            Render::Audition {
                cues: &cue,
                start,
                length,
            },
            stop,
        )?;
        media::checkpoint(stop)?;
        ensure!(
            std::fs::metadata(&out)?.len() <= 4 * 1024 * 1024,
            "试编片段过大"
        );
        Ok(std::fs::read(out)?)
    }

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
                render_cues(&cue, &notes, 0., length, stop)?;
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
    fn minimum_trial_window_can_be_played_and_leaves_no_partial_files() -> Result<()> {
        let stop = &AtomicBool::new(false);
        let doc = Document::open(None, None, &Default::default(), stop)?;
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("short.ogg");
        let count = || std::fs::read_dir(doc.temp.path()).unwrap().count();
        let before = count();
        std::fs::write(
            &file,
            doc.audition(&doc.project.charts[&3], (3., 3.25), stop)?,
        )?;
        assert!((media::decode_duration(&file, stop)? - 0.25).abs() < 0.05);
        assert!(doc.audition(&[], (0., 9.), stop).is_err());
        assert!(doc
            .audition(&[], (0., 0.25), &AtomicBool::new(true))
            .is_err());
        assert_eq!(before, count());
        Ok(())
    }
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
        let events = cues(&notes, 0.)?;
        assert_eq!(events.len(), 8);
        assert_eq!(events[2].2, "release");
        assert_eq!(events[3].0, events[4].0);
        let later = cues(&notes, 1.25)?;
        assert_eq!(later.len(), 6);
        assert_eq!(
            later[0],
            ((0.25 * RATE as f64).round() as usize, 11, "release")
        );
        let middle = cues(&notes, 2.4)?;
        assert_eq!(middle.len(), 2);
        assert!(middle[0].0 > 0);
        let tmp = tempfile::tempdir()?;
        let path = tmp.path().join("guide.wav");
        render_cues(&path, &notes, 0., 3., &AtomicBool::new(false))?;
        let pcm = hound::WavReader::open(path)?
            .into_samples::<i16>()
            .collect::<Result<Vec<_>, _>>()?;
        assert_eq!(pcm.len(), 3 * RATE);
        assert!(pcm[RATE..RATE + 150].iter().any(|&v| v != 0));
        Ok(())
    }
}
