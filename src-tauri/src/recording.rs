//! Keyboard takes are only key down/up pairs on the media clock. Never record
//! microphone input or keys outside an explicitly armed selection.
use crate::{
    document::Document,
    media,
    model::{sort, Chart, Grid, Note, Settings},
    protection::{self, Mode, Window},
    variation::Plan,
};
use anyhow::{ensure, Result};
use serde::Deserialize;
use serde_json::json;
use std::sync::atomic::AtomicBool;

const CHORD_MS: u32 = 45;
const HOLD_MS: u32 = 240;
const MIN_GAP: f64 = 0.060 - 1e-8;
const MIN_HOLD: f64 = 0.080 - 1e-8;

/// Absolute song milliseconds of press, lane (11 or 12), release.
#[derive(Clone, Copy, Debug, Deserialize)]
struct Stroke(u32, u8, u32);

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct Take {
    pub level: u8,
    a: u32,
    b: u32,
    strokes: Vec<Stroke>,
    #[serde(default)]
    mode: Mode,
    snap: u8,
    adjust_ms: i16,
    holds: bool,
}

// Match the editor grid, including the crop origin and manual tempo changes.
// For an early stroke, a negative half step ties towards the later beat.
struct Snap(Vec<(f64, f64)>);
impl Snap {
    fn new(origin: f64, grid: &Grid, divisions: u8) -> Self {
        if divisions == 0 {
            return Self(vec![]);
        }
        let step = |tempo: f64| 60. / (tempo * f64::from(divisions));
        let (mut time, mut bar, mut bpm) = (origin, 1, grid.bpm);
        let mut segments = vec![(time, step(bpm))];
        for &(at, next) in &grid.changes {
            time += f64::from(at - bar) * 240. / bpm;
            bar = at;
            bpm = f64::from(next);
            segments.push((time, step(bpm)));
        }
        Self(segments)
    }
    fn nearest(&self, t: f64) -> f64 {
        if self.0.is_empty() {
            return t;
        }
        let index = self.0.partition_point(|&(at, _)| at <= t).saturating_sub(1);
        let (origin, step) = self.0[index];
        origin + ((t - origin) / step + 0.5).floor() * step
    }
}

struct Candidates {
    notes: Chart,
    // A double consumes two keys but is one logical gesture.
    pairs: usize,
    skipped: usize,
}

impl Take {
    fn validate(&mut self, duration: f64, offset: i32) -> Result<Window> {
        let window = Window::selected(self.a, self.b, duration, offset)?;
        ensure!((1..=3).contains(&self.level), "请选择有效难度");
        ensure!(
            (1..=16383).contains(&self.strokes.len()),
            "请在选区内录入 1 至 16,383 次按键"
        );
        ensure!(
            matches!(self.snap, 0 | 1 | 2 | 3 | 4 | 8) && (-250..=250).contains(&self.adjust_ms),
            "录入吸附或补偿无效"
        );
        // Key releases may arrive in a different order from the presses.
        self.strokes.sort_by_key(|s| s.0);
        let mut previous = [None; 2];
        for &Stroke(down, lane, up) in &self.strokes {
            ensure!(
                matches!(lane, 11 | 12)
                    && down >= self.a
                    && down < self.b
                    && up >= down
                    && up <= self.b,
                "按键时间或轨道无效"
            );
            let last = &mut previous[usize::from(lane - 11)];
            ensure!(
                last.is_none_or(|(first, end)| down > first && down >= end),
                "同一按键不能重复按下"
            );
            *last = Some((down, up));
        }
        Ok(window)
    }

    fn candidates(&self, snap: &Snap, stop: &AtomicBool) -> Result<Candidates> {
        let (start, end) = (f64::from(self.a) / 1000., f64::from(self.b) / 1000.);
        let shifted = |ms| (f64::from(ms) + f64::from(self.adjust_ms)) / 1000.;
        let mut result = Candidates {
            notes: vec![],
            pairs: 0,
            skipped: 0,
        };
        let mut strokes = self.strokes.iter().peekable();
        let mut last = f64::NEG_INFINITY;
        let mut sustained = None::<(u8, f64)>;
        while let Some(&Stroke(down, lane, up)) = strokes.next() {
            media::checkpoint(stop)?;
            let pair = strokes
                .next_if(|other| other.1 != lane && other.0 - down <= CHORD_MS)
                .is_some();
            if pair {
                result.pairs += 1;
            }
            let raw = shifted(down);
            if !(start..end).contains(&raw) {
                result.skipped += 1;
                continue;
            }
            let snapped = snap.nearest(raw);
            // Do not move a press past either edge simply to reach a beat.
            let t = if (start..end).contains(&snapped) {
                snapped
            } else {
                raw
            };
            let release = if !pair && self.holds && up - down >= HOLD_MS {
                let tail = shifted(up).min(end - 0.001);
                let q = snap.nearest(tail);
                let release = if q >= end || q - t < MIN_HOLD {
                    tail
                } else {
                    q
                };
                (release - t >= MIN_HOLD).then_some(release)
            } else {
                None
            };
            let conflict = sustained.is_some_and(|(key, until)| {
                (t - until).abs() < MIN_GAP
                    || t < until && (key == lane || pair || release.is_some())
            });
            if t - last < MIN_GAP || conflict {
                result.skipped += 1;
                continue;
            }
            if pair {
                result.notes.push(Note::new(t, 11, "0E"));
                result.notes.push(Note::new(t, 12, "0E"));
            } else if let Some(until) = release {
                result.notes.push(Note::new(t, lane, "0F"));
                result.notes.push(Note::new(until, lane, "0F"));
                sustained = Some((lane, until));
            } else {
                result.notes.push(Note::new(t, lane, "01"));
            }
            last = t;
        }
        sort(&mut result.notes);
        Ok(result)
    }

    pub fn preview(mut self, doc: &Document, cfg: &Settings, stop: &AtomicBool) -> Result<Plan> {
        media::checkpoint(stop)?;
        let window = self.validate(doc.duration, doc.project.settings.offset)?;
        cfg.check()?;
        let end = if cfg.end == 0. { doc.duration } else { cfg.end };
        let grid = doc.grid(cfg, self.level, end);
        let snap = Snap::new(cfg.start, &grid, self.snap);
        let candidate = self.candidates(&snap, stop)?;
        let merged = protection::merge(
            &doc.project,
            self.level,
            candidate.notes,
            doc.project.settings.offset,
            Some(window),
            doc.duration,
            self.mode,
        )?;
        ensure!(
            merged.accepted > 0,
            "没有可放入的音符。请检查录入补偿、已有音符和保护区。"
        );
        let area = Some((f64::from(self.a) / 1000., f64::from(self.b) / 1000.));
        let mut plan = Plan::compare(doc, self.level, merged.chart, area, stop)?;
        let blocked = self.strokes.len() - candidate.pairs - candidate.skipped - merged.accepted;
        plan.report["recording"] = json!({
            "keys":self.strokes.len(), "pairs":candidate.pairs,
            "accepted":merged.accepted, "skipped":candidate.skipped, "blocked":blocked
        });
        Ok(plan)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::groups;
    use serde_json::json;

    fn take(strokes: serde_json::Value) -> Take {
        serde_json::from_value(json!({
            "level":2,"a":1000,"b":6000,"snap":0,"adjustMs":0,
            "holds":true,"strokes":strokes
        }))
        .unwrap()
    }

    #[test]
    fn snap_follows_crop_and_tempo_changes() {
        let map = Snap::new(
            0.125,
            &Grid {
                origin: 0.125,
                bpm: 120.,
                changes: vec![(2, 150), (3, 60)],
            },
            2,
        );
        for (raw, want) in [
            (0., 0.125),
            (0.353, 0.375),
            (2.121, 2.125),
            (2.301, 2.325),
            (3.715, 3.725),
            (4.15, 4.225),
        ] {
            assert!((map.nearest(raw) - want).abs() < 1e-8, "{raw}");
        }
    }

    #[test]
    fn validate_the_whole_performance_before_any_replacement() {
        for input in [
            json!([]),
            json!([[999, 11, 1010]]),
            json!([[1000, 10, 1200]]),
            json!([[6000, 12, 6000]]),
            json!([[5000, 12, 6001]]),
            json!([[2000, 11, 1910]]),
            json!([[1100, 12, 2000], [1500, 12, 2020]]),
            json!([[2000, 11, 2000], [2000, 11, 2000]]),
        ] {
            assert!(take(input).validate(7., 0).is_err());
        }
        let mut t = take(json!([[1050, 11, 1070]]));
        t.adjust_ms = 251;
        assert!(t.validate(7., 0).is_err());
        t.adjust_ms = 0;
        t.snap = 9;
        assert!(t.validate(7., 0).is_err());
        t.snap = 0;
        t.strokes = vec![Stroke(1000, 11, 1000); 16384];
        assert!(t.validate(7., 0).is_err());
    }

    #[test]
    fn chord_window_cross_taps_and_release_guards_use_the_playback_clock() -> Result<()> {
        let mut t = take(json!([
            [1000, 12, 1040],
            [1045, 11, 1050],
            [1500, 11, 1700],
            [1400, 12, 2300],
            [2241, 11, 2250],
            [2320, 11, 2330],
            [3000, 11, 3240],
            [3160, 12, 3190],
            [3800, 12, 4039],
            [5500, 11, 6000]
        ]));
        t.validate(6., 0)?;
        let result = t.candidates(&Snap(vec![]), &AtomicBool::new(false))?;
        assert_eq!(result.pairs, 1);
        assert_eq!(result.skipped, 2);
        assert_eq!(groups(&result.notes)?.len(), 7);
        assert_eq!(result.notes[0], Note::new(1., 11, "0E"));
        assert_eq!(result.notes[2], Note::new(1.4, 12, "0F"));
        assert_eq!(result.notes[3], Note::new(1.5, 11, "01"));
        assert_eq!(result.notes[5], Note::new(3., 11, "0F"));
        assert_eq!(result.notes[8], Note::new(3.8, 12, "01"));
        assert!((result.notes.last().unwrap().0 - 5.999).abs() < 1e-7);
        assert!(t.candidates(&Snap(vec![]), &AtomicBool::new(true)).is_err());
        Ok(())
    }

    #[test]
    fn compensate_then_snap_and_keep_unquantized_boundary_taps() -> Result<()> {
        let mut t = take(json!([
            [1001, 11, 2000],
            [2010, 12, 2040],
            [2210, 12, 2250],
            [5998, 11, 6000]
        ]));
        t.adjust_ms = -60;
        t.holds = false;
        t.validate(6., 0)?;
        let c = t.candidates(&Snap(vec![(0., 0.5)]), &AtomicBool::new(false))?;
        assert_eq!(c.skipped, 2);
        assert_eq!(
            c.notes,
            vec![Note::new(2., 12, "01"), Note::new(5.938, 11, "01")]
        );
        Ok(())
    }

    #[test]
    fn dense_mixed_takes_keep_whole_groups_and_auditable_counts() -> Result<()> {
        let mut t = take(json!([]));
        t.b = 30000;
        // Uneven release order, occasional simultaneous presses and overlapping
        // holds, on both sides of a tempo transition.
        for i in 0..54 {
            let down = 1040 + i * 510;
            t.strokes
                .push(Stroke(down, 11, down + if i % 3 == 0 { 473 } else { 33 }));
            let next = down + (i * 47) % 280;
            t.strokes
                .push(Stroke(next, 12, next + if i % 4 == 0 { 246 } else { 55 }));
        }
        t.validate(30., 0)?;
        for sub in [0, 1, 2, 3, 4, 8] {
            for adjust in [-250, 0, 37, 250] {
                t.adjust_ms = adjust;
                let grid = Grid {
                    origin: 0.,
                    bpm: 147.5,
                    changes: vec![(3, 180), (6, 96)],
                };
                let c = t.candidates(&Snap::new(0., &grid, sub), &AtomicBool::new(false))?;
                assert_eq!(
                    c.skipped + c.pairs + groups(&c.notes)?.len(),
                    t.strokes.len()
                );
                assert!(c.notes.iter().all(|n| (1.0..30.).contains(&n.0)));
                for pair in c.notes.windows(2) {
                    assert!(
                        pair[1].0 - pair[0].0 >= MIN_GAP
                            || pair[1].0 == pair[0].0 && pair[0].2 == "0E"
                    );
                }
            }
        }
        Ok(())
    }
}
