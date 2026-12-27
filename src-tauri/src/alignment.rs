//! Move whole gestures without replacing their kinds, length or chronological
//! order. Conflict resolution can only revoke proposed moves, never erase hits.
use crate::{
    document::Document,
    media::checkpoint,
    model::{groups, Chart, Note, Settings},
    protection::{replaceable, Window},
    snap::Snap,
    variation::Plan,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::{collections::VecDeque, sync::atomic::AtomicBool};

#[derive(Deserialize, Debug, Clone)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
pub struct Alignment {
    pub level: u8,
    pub a: u32,
    pub b: u32,
    pub snap: u8,
    pub strength: u8,
    pub tolerance_ms: u16,
    pub shift_ms: i16,
    #[serde(default)]
    pub anchor_ms: Option<u32>,
}

#[derive(Serialize, Default, Debug)]
struct Summary {
    selected: usize,
    moved: usize,
    unchanged: usize,
    protected: usize,
    boundary: usize,
    conflicts: usize,
    max_ms: f64,
}

struct Bounds<'a> {
    selection: Window,
    offset: i32,
    locked: &'a [Window],
    duration: f64,
    trim: (f64, f64),
}

impl Bounds<'_> {
    fn clear(&self, t: f64, end: f64) -> bool {
        replaceable(t, end, self.offset, self.locked, Some(self.selection))
    }
    fn exported(&self, t: f64, end: f64) -> bool {
        t >= self.trim.0 && end < self.trim.1
    }
}

impl Alignment {
    fn validate(&self, duration: f64, offset: i32) -> Result<Window> {
        ensure!((1..=3).contains(&self.level), "请选择有效难度");
        ensure!(
            Snap::valid(self.snap)
                && self.strength <= 100
                && (1..=250).contains(&self.tolerance_ms),
            "请检查节拍吸附、力度和容差"
        );
        ensure!(
            (-250..=250).contains(&self.shift_ms),
            "区间平移应在 ±250 毫秒内"
        );
        if let Some(anchor) = self.anchor_ms {
            ensure!(
                self.snap > 0 && (self.a..self.b).contains(&anchor),
                "局部首拍必须位于选区内且启用吸附"
            );
        }
        Window::selected(self.a, self.b, duration, offset)
    }

    fn correction(&self, clock: &Snap, time: f64) -> f64 {
        let shift = f64::from(self.shift_ms) / 1000.;
        let shifted = time + shift;
        let gap = clock.nearest(shifted) - shifted;
        if gap.abs() * 1000. <= f64::from(self.tolerance_ms) + 1e-7 {
            shift + gap * f64::from(self.strength) / 100.
        } else {
            shift
        }
    }

    fn apply(
        &self,
        notes: &[Note],
        clock: &Snap,
        bounds: Bounds<'_>,
        stop: &AtomicBool,
    ) -> Result<(Chart, Summary)> {
        let (from, until) = (f64::from(self.a) / 1000., f64::from(self.b) / 1000.);
        let pairs = groups(notes)?;
        let mut moves = vec![0.; pairs.len()];
        let mut stats = Summary::default();
        let mut keep_inside = f64::NEG_INFINITY;
        for (i, &(head, tail)) in pairs.iter().enumerate() {
            checkpoint(stop)?;
            let (t, end) = (notes[head].0, notes[tail].0);
            let in_area = (from..until).contains(&t);
            let can_move = in_area && t >= keep_inside && bounds.clear(t, end);
            if !can_move && notes[head].range() {
                // Taps inside a protected or boundary-crossing hold belong with it.
                keep_inside = end;
            }
            if !in_area {
                continue;
            }
            stats.selected += 1;
            if !can_move {
                stats.protected += 1;
                continue;
            }
            let change = self.correction(clock, t);
            // Leave sub-millisecond estimation noise alone.
            if change.abs() < 0.0005 - 1e-10 {
                stats.unchanged += 1;
                continue;
            }
            let (next, last) = (t + change, end + change);
            if next < from
                || next >= until
                || last > until
                || last >= bounds.duration
                || bounds.exported(t, end) != bounds.exported(next, last)
                || !bounds.clear(next, last)
                || !bounds.clear(t.min(next), end.max(last))
            {
                stats.boundary += 1;
                continue;
            }
            moves[i] = change;
        }
        ensure!(stats.selected > 0, "选区内没有音符起点，请调整 A/B 点");
        stats.conflicts = resolve(notes, &pairs, &mut moves, stop)?;
        let mut chart = notes.to_vec();
        for ((head, tail), delta) in pairs.iter().copied().zip(moves) {
            if delta == 0. {
                continue;
            }
            chart[head].0 += delta;
            if head != tail {
                chart[tail].0 += delta;
            }
            stats.moved += 1;
            stats.max_ms = stats.max_ms.max(delta.abs() * 1000.);
        }
        ensure!(groups(&chart)? == pairs, "校准会改变音符组合，原谱已保留");
        Ok((chart, stats))
    }

    pub fn preview(&self, doc: &Document, settings: &Settings, stop: &AtomicBool) -> Result<Plan> {
        checkpoint(stop)?;
        ensure!(!settings.unapplied, "请先处理工程中待应用的制谱参数");
        let offset = doc.project.settings.offset;
        let selection = self.validate(doc.duration, offset)?;
        let original = doc
            .project
            .charts
            .get(&self.level)
            .context("找不到当前难度")?;
        let end = settings.start + settings.duration(doc.duration)?;
        let bounds = Bounds {
            selection,
            offset,
            duration: doc.duration,
            trim: (settings.start, end),
            locked: doc
                .project
                .protected_ranges
                .get(&self.level)
                .map(Vec::as_slice)
                .unwrap_or_default(),
        };
        let grid = doc.grid(settings, self.level, end);
        let clock = Snap::new(settings.start, &grid, self.snap).anchored(self.anchor_ms);
        let (chart, stats) = self.apply(original, &clock, bounds, stop)?;
        let area = Some((f64::from(self.a) / 1000., f64::from(self.b) / 1000.));
        let mut plan = Plan::compare(doc, self.level, chart, area, stop)?;
        plan.report["alignment"] = serde_json::to_value(stats)?;
        Ok(plan)
    }
}

// Visit an edge again only when a move affecting it has been revoked. Each
// gesture can revert at most once, even in a long chain of close notes.
fn resolve(
    notes: &[Note],
    pairs: &[(usize, usize)],
    moves: &mut [f64],
    stop: &AtomicBool,
) -> Result<usize> {
    let mut owner = vec![0; notes.len()];
    for (id, &(a, b)) in pairs.iter().enumerate() {
        owner[a] = id;
        owner[b] = id;
    }
    let mut pending: VecDeque<_> = (1..notes.len()).collect();
    let mut reverted = 0;
    while let Some(right) = pending.pop_front() {
        checkpoint(stop)?;
        let left = right - 1;
        let (a, b) = (owner[left], owner[right]);
        if a == b || moves[a] == moves[b] {
            continue;
        }
        let gap = notes[right].0 - notes[left].0;
        // A close spacing inherited from an imported chart may stay in place,
        // but must not be shortened further by a correction.
        if gap + moves[b] - moves[a] >= gap.min(0.060) - 1e-8 {
            continue;
        }
        for id in [a, b] {
            if moves[id] == 0. {
                continue;
            }
            moves[id] = 0.;
            reverted += 1;
            let (first, last) = pairs[id];
            for i in [first, last] {
                if i > 0 {
                    pending.push_back(i);
                }
                if i + 1 < notes.len() {
                    pending.push_back(i + 1);
                }
                if first == last {
                    break;
                }
            }
        }
    }
    Ok(reverted)
}

#[cfg(test)]
mod tests;
