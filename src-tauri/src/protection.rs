//! Guarded spans follow calibrated notes. The archive stores signed
//! milliseconds before the current calibration; the UI sees song time.
use crate::model::{groups, sort, Chart, Note, Project};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const MAX_RANGES: usize = 256;
const EDGE_MARGIN: f64 = 0.06 - 1e-8;
pub type Protected = BTreeMap<u8, Vec<Window>>;

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Window(pub i32, pub i32);

impl Window {
    pub fn selected(a: u32, b: u32, duration: f64, offset: i32) -> Result<Self> {
        ensure!(
            b.saturating_sub(a) >= 250 && b as f64 <= duration * 1000.0 + 0.5,
            "请先设置间隔至少 250 毫秒的 A/B 点"
        );
        Ok(Self(a as i32 - offset, b as i32 - offset))
    }
    fn shifted(self, offset: i32) -> Self {
        Self(self.0 + offset, self.1 + offset)
    }
}

pub fn validate(ranges: &Protected, duration: f64) -> Result<()> {
    for (&level, spans) in ranges {
        ensure!(
            (1..=3).contains(&level) && (1..=MAX_RANGES).contains(&spans.len()),
            "难度或保护区数量无效"
        );
        for (index, &Window(a, b)) in spans.iter().enumerate() {
            ensure!(
                a >= -5000 && b as f64 <= duration * 1000. + 5000.5 && b.saturating_sub(a) >= 250,
                "保护区时间无效"
            );
            ensure!(
                index == 0 || spans[index - 1].1 < a,
                "保护区存在重叠或未排序"
            );
        }
    }
    Ok(())
}

impl Project {
    pub fn visible_protections(&self) -> Protected {
        self.protected_ranges
            .iter()
            .map(|(&level, ranges)| {
                (
                    level,
                    ranges
                        .iter()
                        .map(|r| r.shifted(self.settings.offset))
                        .collect(),
                )
            })
            .collect()
    }

    pub fn with_protection(&self, level: u8, a: u32, b: u32, duration: f64) -> Result<Vec<Window>> {
        ensure!((1..=3).contains(&level), "请选择有效难度");
        let requested = Window::selected(a, b, duration, self.settings.offset)?;
        let merged = self.extended(level, &[requested])?;
        ensure!(
            self.protected_ranges.get(&level) != Some(&merged),
            "这段时间已有保护"
        );
        Ok(merged)
    }

    pub(crate) fn extended(&self, level: u8, windows: &[Window]) -> Result<Vec<Window>> {
        let existing = self
            .protected_ranges
            .get(&level)
            .map(Vec::as_slice)
            .unwrap_or_default();
        let mut ordered = existing.to_vec();
        ordered.extend_from_slice(windows);
        ordered.sort_unstable();
        let mut merged: Vec<Window> = vec![];
        for range in ordered {
            if let Some(prev) = merged.last_mut().filter(|p| p.1 >= range.0) {
                prev.1 = prev.1.max(range.1);
            } else {
                merged.push(range);
            }
        }
        ensure!(merged.len() <= MAX_RANGES, "每个难度最多保留 256 个保护区");
        Ok(merged)
    }
}

// Endpoints match the phrase editor: a note starting exactly at B is
// outside, but a held gesture may release exactly at B.
pub(crate) fn replaceable(
    start: f64,
    end: f64,
    offset: i32,
    ranges: &[Window],
    selection: Option<Window>,
) -> bool {
    // Remove calibration before rounding: at half milliseconds an odd offset
    // would otherwise flip the parity of the nearest-even choice.
    let ms = |time: f64| (time * 1000. - f64::from(offset)).round_ties_even() as i32;
    let (a, b) = (ms(start), ms(end));
    if selection.is_some_and(|w| a < w.0 || a >= w.1 || b > w.1) {
        return false;
    }
    let next = ranges.partition_point(|w| w.1 <= a);
    ranges.get(next).is_none_or(|w| a < w.0 && b <= w.0)
}

fn append(out: &mut Chart, src: &[Note], a: usize, b: usize, delta: f64) {
    for index in [a, b].into_iter().take(if a == b { 1 } else { 2 }) {
        let Note(t, lane, ref code) = src[index];
        out.push(Note::new(t + delta, lane, code));
    }
}

/// Keep whole protected gestures, including cross taps enclosed by a kept
/// hold. Only generated material can be discarded at a merge boundary.
pub fn combine(
    project: &Project,
    level: u8,
    proposed: Chart,
    new_offset: i32,
    selection: Option<Window>,
    duration: f64,
) -> Result<Chart> {
    if selection.is_none() && !project.protected_ranges.contains_key(&level) {
        return Ok(proposed);
    }
    let result = merge(
        project,
        level,
        proposed,
        new_offset,
        selection,
        duration,
        Mode::Replace,
    )?;
    ensure!(
        selection.is_none() || result.accepted > 0,
        "选区内没有合适的新音符，请扩大范围或调整保护区"
    );
    Ok(result.chart)
}

#[derive(Clone, Copy, Debug, Default, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub enum Mode {
    #[default]
    Layer,
    Replace,
}

pub(crate) struct Merged {
    pub chart: Chart,
    pub accepted: usize,
}

/// Count complete gestures after protecting spans and rejecting conflicts. In
/// layer mode every original gesture stays in place, even inside the selection.
pub(crate) fn merge(
    project: &Project,
    level: u8,
    proposed: Chart,
    new_offset: i32,
    selection: Option<Window>,
    duration: f64,
    mode: Mode,
) -> Result<Merged> {
    let guards = project
        .protected_ranges
        .get(&level)
        .map(Vec::as_slice)
        .unwrap_or_default();
    let source = project.charts.get(&level).context("难度不存在")?;
    let offset = project.settings.offset;
    let delta = (new_offset - offset) as f64 / 1000.;
    let mut kept = vec![];
    let mut sustained = vec![];
    let mut inside_until = f64::NEG_INFINITY;
    for (a, b) in groups(source)? {
        let (t, end) = (source[a].0, source[b].0);
        if mode == Mode::Replace
            && t >= inside_until
            && replaceable(t, end, offset, guards, selection)
        {
            continue;
        }
        append(&mut kept, source, a, b, delta);
        if source[a].range() {
            inside_until = end;
            sustained.push((t + delta, end + delta));
        }
    }
    sort(&mut kept);
    let mut added = vec![];
    let mut accepted = 0;
    for (a, b) in groups(&proposed)? {
        let (t, end) = (proposed[a].0, proposed[b].0);
        if !replaceable(t, end, new_offset, guards, selection) {
            continue;
        }
        let close = kept.partition_point(|n| n.0 < t - EDGE_MARGIN);
        if kept.get(close).is_some_and(|n| n.0 < end + EDGE_MARGIN) {
            continue;
        }
        let active = sustained.partition_point(|&(_, release)| release < t);
        if sustained
            .get(active)
            .is_some_and(|&(first, _)| first <= end)
        {
            continue;
        }
        append(&mut added, &proposed, a, b, 0.);
        accepted += 1;
    }
    kept.extend(added);
    sort(&mut kept);
    groups(&kept)?;
    ensure!(
        kept.iter().all(|n| (-10.0..=duration + 10.).contains(&n.0)),
        "校准后保护区音符超出工程范围"
    );
    Ok(Merged {
        chart: kept,
        accepted,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn half_open_edges_keep_gestures_whole() {
        let boundary = [Window(63, 350)];
        assert!(replaceable(0.0625, 0.0625, 0, &boundary, None));
        assert!(replaceable(0.0635, 0.0635, 1, &boundary, None));
        let locks = [Window(1000, 2000)];
        let can = |a, b| replaceable(a, b, 0, &locks, None);
        assert!(can(0.25, 1.));
        assert!(!can(1., 1.));
        assert!(!can(0.5, 1.9));
        assert!(!can(1.5, 2.));
        assert!(!can(0.7, 2.5));
        assert!(can(2., 2.));
        assert!(replaceable(1.125, 2.125, 125, &[], Some(locks[0])));
        assert!(!replaceable(2.125, 2.125, 125, &[], Some(locks[0])));
    }
    #[test]
    fn reject_invalid_protection_data() {
        for ranges in [
            vec![],
            vec![Window(i32::MIN, 5000)],
            vec![Window(0, i32::MAX)],
            vec![Window(1200, 1300)],
            vec![Window(0, 1000), Window(500, 1200)],
            vec![Window(2000, 3000), Window(0, 500)],
        ] {
            assert!(validate(&BTreeMap::from([(1, ranges)]), 30.).is_err());
        }
        assert!(validate(&BTreeMap::from([(4, vec![Window(0, 1000)])]), 30.).is_err());
    }
}
