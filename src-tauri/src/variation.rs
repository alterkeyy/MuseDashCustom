//! Stage a replacement for one difficulty without mutating charts or history.
//! Only an exact, already checked chart can be accepted by a desktop session.
use crate::{
    document::Document,
    editor::{gestures, Gesture},
    media,
    model::Chart,
    protection::Window,
};
use anyhow::{ensure, Context, Result};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{cmp::Ordering, sync::atomic::AtomicBool};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "camelCase", deny_unknown_fields)]
pub enum Target {
    Level,
    Region { a: u32, b: u32 },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Choice {
    pub level: u8,
    pub target: Target,
    pub density: Option<u16>,
    pub style: Option<String>,
    pub features: Option<Vec<String>>,
}

struct Delta {
    first: Option<f64>,
    added: usize,
    removed: usize,
    modified: usize,
    lanes: usize,
    holds: usize,
}

// Both lists are in ascending logical onset order. A double or a hold counts
// only once. A different onset is a removal and an insertion.
fn delta(before: &[Gesture], after: &[Gesture]) -> Delta {
    let (mut a, mut b) = (0, 0);
    let mut diff = Delta {
        first: None,
        added: 0,
        removed: 0,
        modified: 0,
        lanes: 0,
        holds: 0,
    };
    while a < before.len() && b < after.len() {
        let (left, right) = (&before[a], &after[b]);
        if left != right {
            diff.first.get_or_insert(left.0.min(right.0));
        }
        match left.0.total_cmp(&right.0) {
            Ordering::Less => {
                diff.removed += 1;
                a += 1;
            }
            Ordering::Greater => {
                diff.added += 1;
                b += 1;
            }
            Ordering::Equal => {
                diff.modified += usize::from(left != right);
                diff.lanes += usize::from(left.1 != right.1);
                diff.holds += usize::from(
                    (left.2 == "0F" || right.2 == "0F") && (left.2 != right.2 || left.3 != right.3),
                );
                a += 1;
                b += 1;
            }
        }
    }
    if diff.first.is_none() {
        diff.first = before.get(a).or(after.get(b)).map(|g| g.0);
    }
    diff.removed += before.len() - a;
    diff.added += after.len() - b;
    diff
}

fn metrics(items: &[Gesture], area: Option<(f64, f64)>) -> Value {
    let (mut count, mut holds, mut doubles, mut mash) = (0, 0, 0, 0);
    for Gesture(t, _, code, _) in items {
        if area.is_some_and(|(start, end)| *t < start || *t >= end) {
            continue;
        }
        count += 1;
        match code.as_str() {
            "0F" => holds += 1,
            "0E" => doubles += 1,
            "0G" => mash += 1,
            _ => {}
        }
    }
    json!({"groups":count,"holds":holds,"doubles":doubles,"mashes":mash})
}

pub struct Plan {
    pub chart: Chart,
    pub report: Value,
    pub changed: bool,
    pub(crate) excerpt: (f64, f64),
}

impl Choice {
    pub fn preview(&self, doc: &mut Document, stop: &AtomicBool) -> Result<Plan> {
        media::checkpoint(stop)?;
        ensure!((1..=3).contains(&self.level), "请选择单个有效难度");
        let mut cfg = doc.project.settings.clone();
        ensure!(!cfg.unapplied, "请先处理工程中待应用的全局制谱参数");
        let (window, area) = match self.target {
            Target::Level => (None, None),
            Target::Region { a, b } => (
                Some(Window::selected(a, b, doc.duration, cfg.offset)?),
                Some((a as f64 / 1000., b as f64 / 1000.)),
            ),
        };
        if let Some(density) = self.density {
            cfg.density = density;
            cfg.level_density = None;
        }
        if let Some(style) = &self.style {
            cfg.style.clone_from(style);
        }
        if let Some(features) = &self.features {
            cfg.features.clone_from(features);
            cfg.special = false;
        }
        if self.level > 1 {
            doc.prepare_holds(&cfg, stop)?;
        }
        let chart = doc.planned_chart(&cfg, self.level, window)?;
        Plan::compare(doc, self.level, chart, area, stop)
    }
}

impl Plan {
    /// Preview, audition and application share precisely the same chart.
    pub(crate) fn compare(
        doc: &Document,
        level: u8,
        chart: Chart,
        area: Option<(f64, f64)>,
        stop: &AtomicBool,
    ) -> Result<Self> {
        ensure!(!chart.is_empty(), "没有可用的音符，原谱已保留");
        media::checkpoint(stop)?;
        let original = doc.project.charts.get(&level).context("难度不存在")?;
        let before = gestures(original)?;
        let after = gestures(&chart)?;
        let diff = delta(&before, &after);
        let (from, to) = area.unwrap_or((0., doc.duration));
        let start = (diff.first.unwrap_or(from) - 1.).clamp(from, (to - 8.).max(from));
        let end = (start + 8.).min(to);
        // The visual excerpt is bounded for unusually dense imported material.
        // The exact before/after totals above still include every gesture.
        let excerpt = |notes: &[Gesture]| {
            let shown: Vec<_> = notes
                .iter()
                .filter(|g| g.3 >= start && g.0 < end)
                .take(129)
                .collect();
            let clipped = shown.len() > 128;
            (
                json!(shown.into_iter().take(128).collect::<Vec<_>>()),
                clipped,
            )
        };
        let (old, old_clip) = excerpt(&before);
        let (new, new_clip) = excerpt(&after);
        let report = json!({
            "level": level,"area":[from,to],
            "before":metrics(&before,area),"after":metrics(&after,area),
            "delta":{"added":diff.added,"removed":diff.removed,"modified":diff.modified,"lanes":diff.lanes,"holds":diff.holds,"first":diff.first},
            "sample":{"start":start,"end":end,"before":old,"after":new,"limited":old_clip||new_clip}
        });
        media::checkpoint(stop)?;
        Ok(Plan {
            chart,
            report,
            changed: diff.first.is_some(),
            excerpt: (start, end),
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn note(t: f64) -> Gesture {
        Gesture(t, 11, "01".into(), t)
    }
    #[test]
    fn diff_handles_insertions_deletions_and_replaced_gestures() {
        let one = [note(0.), note(1.), note(2.)];
        let two = [note(0.), note(0.5), Gesture(1., 12, "0F".into(), 1.6)];
        let d = delta(&one, &two);
        assert_eq!((d.lanes, d.holds), (1, 1));
        assert_eq!(
            (d.added, d.removed, d.modified, d.first),
            (1, 1, 1, Some(0.5))
        );
        assert_eq!(delta(&one, &one).first, None);
        assert_eq!(delta(&one, &one[..2]).first, Some(2.));
        assert_eq!(delta(&[], &two).added, 3);
    }
}
