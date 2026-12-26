//! A practice export is a separate one-difficulty album. The original project,
//! gain, audio, timing grid, markers and edit history are never mutated.
use super::{extension, Document, TempoCache};
use crate::{
    archive, bms, media,
    model::{groups, retained_groups, sort, Chart, Markers, Note, Project, Settings},
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{path::Path, sync::atomic::AtomicBool};

const RATE: u64 = 44100;
const LEAD: u64 = 2 * RATE;
const FADE: u64 = 220;
fn seconds(frames: u64) -> f64 {
    frames as f64 / RATE as f64
}
fn frames(ms: u32) -> u64 {
    (u64::from(ms) * RATE + 500) / 1000
}

/// Position a six-second excerpt around the densest two seconds of the
/// quantized export. Source times already include any user calibration.
/// Extend either end to include sustained gestures, within the export trim.
fn peak_window(notes: &Chart, start: f64, end: f64, at: f64) -> Result<(u32, u32)> {
    let lo = (start * 1000.).ceil() as u32;
    let hi = (end * 1000.).floor() as u32;
    let size = hi.saturating_sub(lo).min(6000);
    ensure!(size >= 250, "可用片段过短");
    let peak = ((start + at) * 1000.).round() as u32;
    let mut a = peak.saturating_sub(2000).clamp(lo, hi - size);
    let mut b = a + size;
    // Left and right expansion use source endpoints, never rounded BMS
    // positions. Include fractions of a millisecond by rounding outward.
    let ranges: Vec<_> = retained_groups(notes, start, end)?
        .filter(|&(head, _)| notes[head].range())
        .map(|(head, tail)| (notes[head].0 * 1000., notes[tail].0 * 1000.))
        .collect();
    for &(head, tail) in ranges.iter().rev() {
        if head < f64::from(a) && tail > f64::from(a) {
            a = (head.floor() as u32).max(lo);
        }
    }
    for (head, tail) in ranges {
        if head < f64::from(b) && tail > f64::from(b) {
            b = (tail.ceil() as u32).min(hi);
        }
    }
    Ok((a, b))
}

impl Document {
    /// Keep practice suggestions off the actual audio and archive write path.
    pub fn review(&self, settings: &Settings) -> Result<Value> {
        let (_, _, mut report) = self.compile(settings)?;
        let end = if settings.end > 0. {
            settings.end.min(self.duration)
        } else {
            self.duration
        };
        for level in &settings.levels {
            let row = &mut report["charts"][level.to_string()];
            let peak = row["peak_at"].as_f64().context("预检中缺少峰值时间")?;
            row["practice_range_ms"] = json!(peak_window(
                &self.project.charts[level],
                settings.start,
                end,
                peak
            )?);
        }
        Ok(report)
    }
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct Practice {
    pub level: u8,
    pub a: u32,
    pub b: u32,
    pub speed: u16,
    pub repeats: u8,
    pub gap_ms: u16,
}

#[derive(Debug, Clone, Copy)]
struct Schedule {
    source_frames: u64,
    clip: u64,
    period: u64,
    total: u64,
}

impl Practice {
    fn schedule(self, duration: f64) -> Result<Schedule> {
        ensure!((1..=3).contains(&self.level), "请选择一个练习难度");
        ensure!(
            self.b.saturating_sub(self.a) >= 250 && f64::from(self.b) <= duration * 1000. + 0.5,
            "请选择至少 250 毫秒的 A/B 片段"
        );
        ensure!((50..=125).contains(&self.speed), "练习速度应为 50% 到 125%");
        ensure!((1..=12).contains(&self.repeats), "练习轮数应为 1 到 12");
        ensure!(
            (250..=5000).contains(&self.gap_ms),
            "每轮休息时间应为 250 至 5000 毫秒"
        );
        let source_frames = frames(self.b - self.a);
        let speed = u64::from(self.speed);
        let clip = (source_frames * 100 + speed / 2) / speed;
        let period = clip + frames(self.gap_ms.into());
        let total = LEAD + period * u64::from(self.repeats);
        ensure!(
            total <= 1200 * RATE,
            "练习谱超过 20 分钟，请缩短选区或减少轮数"
        );
        ensure!(total >= 3 * RATE, "练习谱不足 3 秒，请延长选区或增加轮数");
        Ok(Schedule {
            source_frames,
            clip,
            period,
            total,
        })
    }

    fn chart(
        self,
        source: &Chart,
        schedule: Schedule,
        stop: &AtomicBool,
    ) -> Result<(Chart, usize, usize)> {
        let a = f64::from(self.a) / 1000.;
        let b = f64::from(self.b) / 1000.;
        let mut unit = vec![];
        let (mut retained, mut omitted) = (0, 0);
        for (head, tail) in groups(source)? {
            let (start, end) = (source[head].0, source[tail].0);
            if start >= b || end < a {
                continue;
            }
            if start < a || end > b {
                if source[head].range() && end > a {
                    omitted += 1;
                }
                continue;
            }
            for index in [head, tail] {
                let Note(time, lane, ref code) = source[index];
                let relative = (time - a) * 100. / f64::from(self.speed);
                unit.push(Note::new(relative, lane, code));
                if head == tail {
                    break;
                }
            }
            retained += 1;
        }
        ensure!(retained > 0, "所选难度在区间内没有完整音符，请移动 A/B 点");
        ensure!(
            unit.len() * usize::from(self.repeats) <= 32766,
            "练习音符太多，请减少轮数或缩小选区"
        );
        sort(&mut unit);
        let mut chart = Vec::with_capacity(unit.len() * usize::from(self.repeats));
        for pass in 0..self.repeats {
            media::checkpoint(stop)?;
            // Use an integer sample origin per pass instead of accumulating
            // rounded seconds. The rendered audio uses this same period.
            let origin = seconds(LEAD + u64::from(pass) * schedule.period);
            chart.extend(
                unit.iter()
                    .map(|Note(t, l, code)| Note::new(origin + t, *l, code)),
            );
        }
        Ok((chart, retained, omitted))
    }

    pub fn prepare<'doc>(
        self,
        source: &'doc Document,
        settings: &Settings,
        stop: &AtomicBool,
    ) -> Result<PracticePlan<'doc>> {
        media::checkpoint(stop)?;
        ensure!(!settings.unapplied, "请先应用或还原制谱参数");
        settings.check()?;
        ensure!(
            settings.offset == source.project.settings.offset,
            "校准值已变化，请重试"
        );
        let schedule = self.schedule(source.duration)?;
        let original = source
            .project
            .charts
            .get(&self.level)
            .context("所选练习难度不存在")?;
        let (notes, count, omitted) = self.chart(original, schedule, stop)?;
        let duration = seconds(schedule.total);
        let title = bms::clean(&settings.title);
        ensure!(!title.is_empty(), "请先填写曲名");
        let name = title.chars().take(108).collect::<String>();
        let difficulty = ["简单", "困难", "大师"][usize::from(self.level - 1)];
        let minute = self.a / 60_000;
        let second = self.a / 1000 % 60;
        let scaled = settings.bpm * f64::from(self.speed) / 100.;
        let bpm = if scaled < 40. {
            scaled * 2.
        } else if scaled > 300. {
            scaled / 2.
        } else {
            scaled
        };
        let cfg = Settings {
            title: format!(
                "{name} · {difficulty}练习 {minute:02}:{second:02} {}% ×{}",
                self.speed, self.repeats
            ),
            bpm: (bpm * 1000.).round() / 1000.,
            levels: vec![self.level],
            start: 0.,
            end: 0.,
            offset: 0,
            pulse: 0,
            first: 0.,
            variable: false,
            gain: 0.,
            fade: 0.,
            preview: seconds(LEAD),
            length: seconds(schedule.clip).clamp(1., 20.),
            ..settings.clone()
        };
        // Keep a temporary, valid project so ordinary compile, chart capacity,
        // archive writing and overwrite protections remain the only export path.
        let events = groups(&notes)?
            .into_iter()
            .map(|(head, _)| (notes[head].0, 1., notes[head].1))
            .collect();
        let mut charts = (1..=3)
            .map(|level| (level, Chart::new()))
            .collect::<std::collections::BTreeMap<_, _>>();
        charts.insert(self.level, notes);
        let project = Project {
            version: 1,
            settings: cfg,
            charts,
            events,
            markers: Markers::default(),
            grids: Default::default(),
            applied_generation: None,
            protected_ranges: Default::default(),
        };
        project.check(duration)?;
        let doc = Document {
            tempo_cache: TempoCache::default(),
            temp: tempfile::tempdir_in(source.temp.path())?,
            source: source.source.clone(),
            project,
            duration,
            waveform: vec![],
            spans: None,
            cover: source.cover.clone(),
            tags: media::Tags::default(),
        };
        let (_, sheets, report) = doc.compile(&doc.project.settings)?;
        let stats = &report["charts"][self.level.to_string()];
        let total = count * usize::from(self.repeats);
        ensure!(stats["objects"] == total, "练习谱数量与编译结果不符");
        let (quantized, _) =
            bms::decode(sheets[0].1.as_bytes(), &doc.project.settings, self.level)?;
        let summary = json!({
           "title":doc.project.settings.title,"level":self.level,"bpm":doc.project.settings.bpm,
           "speed":self.speed,"repeats":self.repeats,"lead_seconds":seconds(LEAD),
           "start_ms":self.a,"end_ms":self.b,
           "clip_seconds":seconds(schedule.clip),"rest_seconds":seconds(schedule.period-schedule.clip),
           "duration_seconds":duration,"per_repeat":count,"groups":total,
           "omitted_ranges":omitted,"last_bar":stats["last_bar"]
        });
        Ok(PracticePlan {
            spec: self,
            schedule,
            source,
            gain: settings.gain,
            doc,
            quantized,
            summary,
        })
    }
}

pub struct PracticePlan<'doc> {
    spec: Practice,
    schedule: Schedule,
    source: &'doc Document,
    gain: f64,
    doc: Document,
    quantized: Chart,
    pub summary: Value,
}

impl PracticePlan<'_> {
    fn render(&self, limit: u64, stop: &AtomicBool) -> Result<()> {
        let s = self.schedule;
        let wanted = limit - LEAD;
        let cycle = s.period.min(wanted);
        let clip = s.clip.min(cycle);
        let speed = RATE * u64::from(self.spec.speed) / 100;
        let mut cmd = media::ffmpeg();
        cmd.args(["-xerror", "-ss"])
            .arg(format!("{:.3}", f64::from(self.spec.a) / 1000.))
            .arg("-i")
            .arg(self.source.music())
            .args(["-map", "0:a:0"]);
        // Rate conversion intentionally changes pitch. It keeps the audio clock
        // linear even for transients, unlike a pitch-preserving time stretch.
        let mut filters=format!(
            "aformat=sample_rates={RATE}:channel_layouts=stereo,atrim=end_sample={},asetpts=N/SR/TB,asetrate={speed},aresample={RATE},atrim=end_sample={clip},apad=whole_len={clip},afade=t=in:ss=0:ns={FADE},afade=t=out:ss={}:ns={FADE},apad=whole_len={cycle},asetpts=N/SR/TB",
            s.source_frames,s.clip-FADE
        );
        let scratch = tempfile::tempdir_in(self.doc.temp.path())?;
        if wanted > cycle {
            // Streaming a seekable float WAV avoids keeping a multi-minute
            // loop in RAM or adding a lossy encoder delay on every repeat.
            let unit = scratch.path().join("pass.wav");
            cmd.arg("-af")
                .arg(filters)
                .args(["-c:a", "pcm_f32le", "-map_metadata", "-1"])
                .arg(&unit);
            media::run(cmd, 600, stop)?;
            let wav = hound::WavReader::open(&unit)?;
            ensure!(
                wav.spec().sample_rate == RATE as u32
                    && wav.spec().channels == 2
                    && u64::from(wav.duration()) == cycle,
                "练习片段采样计数不符"
            );
            drop(wav);
            cmd = media::ffmpeg();
            cmd.args(["-xerror", "-stream_loop"])
                .arg((wanted.div_ceil(cycle) - 1).to_string())
                .arg("-i")
                .arg(&unit);
            filters = "asetpts=N/SR/TB".into();
        }
        // Silence emitted by apad can have missing timestamps. Reset the
        // time base after padding and again after prepending the lead-in.
        filters.push_str(&format!(
            ",volume={}dB,adelay=2000:all=1,atrim=end_sample={limit},asetpts=N/SR/TB",
            self.gain
        ));
        cmd.arg("-af")
            .arg(filters)
            .args(["-map_metadata", "-1", "-c:a", "libvorbis", "-q:a", "5"])
            .arg(self.doc.music());
        media::run(cmd, 600, stop)?;
        let measured = media::decode_duration(&self.doc.music(), stop)?;
        ensure!(
            (measured - seconds(limit)).abs() < 0.05,
            "练习音频与目标时长不符"
        );
        Ok(())
    }

    pub fn audition(&self, stop: &AtomicBool) -> Result<Vec<u8>> {
        let limit = self.schedule.total.min(8 * RATE);
        self.render(limit, stop)?;
        self.doc
            .audition(&self.quantized, (0., seconds(limit)), stop)
    }

    pub fn write(&self, target: &Path, mode: archive::Publish, stop: &AtomicBool) -> Result<Value> {
        ensure!(extension(target) == "mdm", "练习谱请导出为 MDM");
        self.render(self.schedule.total, stop)?;
        self.doc.write(target, mode, stop)?;
        Ok(self.summary.clone())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn suggestions_expand_sustains_without_losing_file_time_or_crossing_trim() -> Result<()> {
        let notes = vec![
            Note::new(4.1203, 11, "0F"),
            Note::new(5.51, 12, "01"),
            Note::new(6., 11, "0F"),
            Note::new(7., 12, "01"),
            Note::new(10.2, 12, "0G"),
            Note::new(12.8763, 12, "0G"),
        ];
        assert_eq!(peak_window(&notes, 1., 15., 6.)?, (4120, 12877));
        assert_eq!(peak_window(&notes, 4.5, 11.5, 2.5)?, (5000, 11000));
        assert_eq!(peak_window(&notes, 4.5, 8.25, 1.)?, (4500, 8250));
        assert_eq!(peak_window(&vec![], 0., 12., 0.)?, (0, 6000));
        assert_eq!(peak_window(&vec![], 0., 12., 11.9)?, (6000, 12000));
        Ok(())
    }

    fn spec() -> Practice {
        Practice {
            a: 1500,
            b: 4000,
            level: 3,
            repeats: 4,
            gap_ms: 377,
            speed: 83,
        }
    }
    #[test]
    fn reject_invalid_bounds_and_limit_total_time() {
        let p = spec();
        for invalid in [
            Practice { a: 3751, ..p },
            Practice { b: 9001, ..p },
            Practice { b: 1000, ..p },
            Practice { speed: 49, ..p },
            Practice { speed: 126, ..p },
            Practice { gap_ms: 249, ..p },
            Practice { repeats: 13, ..p },
            Practice { repeats: 0, ..p },
            Practice { level: 4, ..p },
            Practice {
                repeats: 1,
                a: 1000,
                b: 1250,
                gap_ms: 400,
                ..p
            },
        ] {
            assert!(invalid.schedule(9.).is_err(), "{invalid:?}");
        }
        assert!(Practice {
            a: 0,
            b: 120_000,
            repeats: 10,
            ..p
        }
        .schedule(180.)
        .is_err());
    }
    #[test]
    fn no_split_sustains_and_off_lane_taps_remain_playable() -> Result<()> {
        let p = spec();
        let input = vec![
            Note::new(1., 11, "0F"),
            Note::new(1.5, 12, "01"),
            Note::new(2., 11, "0F"),
            Note::new(2.9, 11, "0E"),
            Note::new(2.9, 12, "0E"),
            Note::new(3.4, 12, "0G"),
            Note::new(4., 12, "0G"),
            Note::new(4.01, 12, "04"),
        ];
        let schedule = p.schedule(10.)?;
        let (notes, count, omitted) = p.chart(&input, schedule, &AtomicBool::new(false))?;
        assert_eq!((count, omitted, groups(&notes)?.len()), (3, 1, 12));
        for (i, pass) in notes.chunks(5).enumerate() {
            let time = seconds(LEAD + i as u64 * schedule.period);
            assert_eq!(pass[0], Note::new(time, 12, "01"));
            assert_eq!(pass[1].0, pass[2].0);
            assert_eq!(pass[4].2, "0G");
            assert!((pass[4].0 - time - 250. / 83.).abs() < 1e-8);
        }
        Ok(())
    }
    #[test]
    fn empty_or_oversized_regions_are_refused_without_allocating_the_full_copy() -> Result<()> {
        let p = spec();
        let sch = p.schedule(10.)?;
        let stop = &AtomicBool::new(false);
        let empty = vec![Note::new(1., 11, "0F"), Note::new(4.5, 11, "0F")];
        assert!(p.chart(&empty, sch, stop).is_err());
        let dense = (0..10_000)
            .map(|i| Note::new(1.5 + f64::from(i) / 5000., 11, "01"))
            .collect();
        assert!(p.chart(&dense, sch, stop).is_err());
        Ok(())
    }
}
