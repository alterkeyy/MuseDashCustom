//! Each undo step retains a gesture, one changed chart, a grid, a shift or a rebuild.
use crate::protection::Window;
use crate::{document::Document, model::*};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, VecDeque};
use std::sync::atomic::AtomicBool;

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Gesture(pub f64, pub u8, pub String, pub f64);

pub fn gestures(notes: &[Note]) -> Result<Vec<Gesture>> {
    groups(notes)?
        .into_iter()
        .map(|(a, b)| {
            Ok(Gesture(
                notes[a].0,
                notes[a].1,
                notes[a].2.clone(),
                notes[b].0,
            ))
        })
        .collect()
}

/// An insertion/deletion/move is reversible in logical indices even when the
/// raw endpoints surround taps on the opposite lane.
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct Placed {
    pub index: usize,
    pub value: Gesture,
}

impl Placed {
    fn at(chart: &[Note], index: usize, (a, b): (usize, usize)) -> Self {
        Self {
            index,
            value: Gesture(chart[a].0, chart[a].1, chart[a].2.clone(), chart[b].0),
        }
    }
}

#[derive(Debug, PartialEq)]
struct PointChange {
    before: Option<Placed>,
    after: Option<Placed>,
}

#[derive(Debug, PartialEq)]
pub enum Impact {
    Protections,
    Note {
        level: u8,
        remove: Option<usize>,
        insert: Option<Placed>,
    },
    Level(u8),
    Grids,
    Draft,
    AllCharts,
    Rebuilt,
}

enum Source {
    User { duration: f64 },
    History,
}

fn modify(
    chart: &mut Chart,
    index: Option<usize>,
    value: Option<Gesture>,
    source: Source,
) -> Result<PointChange> {
    ensure!(index.is_some() || value.is_some(), "请先选择音符");
    let mut next = chart.clone();
    let before = if let Some(index) = index {
        let (a, b) = *groups(chart)?
            .get(index)
            .context("选择已失效，请重新选择")?;
        if a != b {
            next.remove(b);
        }
        next.remove(a);
        Some(Placed::at(chart, index, (a, b)))
    } else {
        None
    };
    let inserted_time = value.as_ref().map(|v| v.0);
    if let Some(Gesture(start, lane, code, end)) = value {
        let note = Note(start, lane, code.clone());
        if let Source::User { duration } = source {
            ensure!(
                matches!(lane, 11 | 12) && CODES.contains(&code.as_str()),
                "轨道或画笔无效"
            );
            ensure!(
                start >= 0. && start < duration && end < duration,
                "音符超出歌曲范围"
            );
            if note.range() {
                ensure!(end - start >= 0.08 - 1e-8, "长按或连打至少持续 80 毫秒");
                for (a, b) in groups(&next)? {
                    if next[a].range() {
                        ensure!(end < next[a].0 || next[b].0 < start, "持续段不可重叠");
                    }
                }
            } else {
                ensure!(start == end, "请使用单点画笔");
            }
            let clear = next
                .iter()
                .all(|n| (n.0 - start).abs() >= 0.06 - 1e-8 && (n.0 - end).abs() >= 0.06 - 1e-8);
            ensure!(clear, "与已有音符间隔不足 60 毫秒");
        }
        // Replaying a saved edit must also accept imported gestures with a
        // shorter interval, or notes shifted outside the playback range.
        if code == "0E" {
            next.push(Note::new(start, 11, "0E"));
            next.push(Note::new(start, 12, "0E"));
        } else {
            if note.range() {
                next.push(Note(end, lane, code));
            }
            next.push(note);
        }
        sort(&mut next);
    }
    let logical = groups(&next)?;
    let after = if let Some(t) = inserted_time {
        let index = logical
            .binary_search_by(|&(a, _)| next[a].0.total_cmp(&t))
            .map_err(|_| anyhow::anyhow!("找不到编辑后的音符"))?;
        Some(Placed::at(&next, index, logical[index]))
    } else {
        None
    };
    *chart = next;
    Ok(PointChange { before, after })
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "camelCase")]
pub enum Edit {
    Protect {
        level: u8,
        a: u32,
        b: u32,
    },
    Unprotect {
        level: u8,
        index: usize,
    },
    KeepChart,
    Note {
        level: u8,
        index: Option<usize>,
        value: Option<Gesture>,
    },
    Shift {
        offset: i32,
    },
    Region {
        level: u8,
        a: u32,
        b: u32,
        mirror: bool,
    },
    Paste {
        level: u8,
        at: f64,
    },
    Regenerate {
        settings: Box<Settings>,
    },
    Grid {
        level: u8,
        grid: Option<Grid>,
    },
    Undo,
    Redo,
}

enum Change {
    Guarded(Box<Change>, Box<Change>),
    Protections(u8, Vec<Window>),
    Draft(bool),
    Point(u8, PointChange),
    Chart(u8, Chart),
    Shift(i32),
    Rebuild(BTreeMap<u8, Chart>, Box<Settings>),
    Grid(u8, Option<Grid>),
}
impl Change {
    fn impact(&self) -> Impact {
        match self {
            Self::Guarded(op, _) => op.impact(),
            Self::Protections(..) => Impact::Protections,
            Self::Draft(_) => Impact::Draft,
            Self::Point(level, point) => Impact::Note {
                level: *level,
                remove: point.before.as_ref().map(|p| p.index),
                insert: point.after.clone(),
            },
            Self::Chart(level, _) => Impact::Level(*level),
            Self::Grid(..) => Impact::Grids,
            Self::Shift(..) => Impact::AllCharts,
            Self::Rebuild(..) => Impact::Rebuilt,
        }
    }
    fn size(&self) -> usize {
        match self {
            Self::Guarded(op, locks) => op.size() + locks.size(),
            Self::Protections(_, ranges) => ranges.len(),
            Self::Point(..) => 2,
            Self::Chart(_, c) => c.len(),
            Self::Rebuild(c, _) => c.values().map(Vec::len).sum(),
            Self::Grid(..) | Self::Shift(_) | Self::Draft(_) => 0,
        }
    }
    fn swap(&mut self, p: &mut Project, duration: f64) -> Result<()> {
        match self {
            Self::Guarded(op, locks) => {
                op.swap(p, duration)?;
                locks.swap(p, duration)?;
            }
            Self::Protections(level, protected) => {
                let previous = p.protected_ranges.remove(level).unwrap_or_default();
                if !protected.is_empty() {
                    p.protected_ranges.insert(*level, std::mem::take(protected));
                }
                *protected = previous;
            }
            Self::Draft(unapplied) => std::mem::swap(unapplied, &mut p.settings.unapplied),
            Self::Shift(offset) => {
                let current = p.settings.offset;
                p.shift(*offset, duration)?;
                *offset = current;
            }
            Self::Point(level, step) => {
                let chart = p.charts.get_mut(level).context("无效难度")?;
                *step = modify(
                    chart,
                    step.after.as_ref().map(|p| p.index),
                    step.before.as_ref().map(|p| p.value.clone()),
                    Source::History,
                )?;
            }
            Self::Chart(level, c) => {
                std::mem::swap(c, p.charts.get_mut(level).context("无效难度")?)
            }
            Self::Rebuild(charts, cfg) => {
                std::mem::swap(charts, &mut p.charts);
                std::mem::swap(cfg.as_mut(), &mut p.settings);
            }
            Self::Grid(level, g) => {
                let previous = p.grids.remove(level);
                if let Some(value) = g.take() {
                    p.grids.insert(*level, value);
                }
                *g = previous;
            }
        }
        Ok(())
    }
}

#[derive(Default)]
pub struct History {
    past: VecDeque<Change>,
    future: Vec<Change>,
    clip: Option<crate::phrase::Phrase>,
}

impl History {
    pub(crate) fn accept_chart(
        &mut self,
        doc: &mut Document,
        level: u8,
        chart: Chart,
    ) -> Result<Impact> {
        let current = doc.project.charts.get_mut(&level).context("难度不存在")?;
        let previous = std::mem::replace(current, chart);
        self.future.clear();
        self.push(Change::Chart(level, previous));
        Ok(Impact::Level(level))
    }

    pub fn copy(&mut self, doc: &Document, level: u8, a: u32, b: u32) -> Result<()> {
        let chart = doc.project.charts.get(&level).context("无效难度")?;
        self.clip = Some(crate::phrase::Phrase::copy(chart, a, b, doc.duration)?);
        Ok(())
    }
    pub fn available(&self) -> [bool; 2] {
        [!self.past.is_empty(), !self.future.is_empty()]
    }
    fn push(&mut self, change: Change) {
        self.past.push_back(change);
        while self.past.len() > 50 || self.past.iter().map(Change::size).sum::<usize>() > 250_000 {
            self.past.pop_front();
        }
    }
    /// Report precisely the state affected by this step, including inverse edits.
    pub fn apply(&mut self, doc: &mut Document, edit: Edit, stop: &AtomicBool) -> Result<Impact> {
        self.apply_mode(doc, edit, stop, false)
    }
    pub(crate) fn apply_mode(
        &mut self,
        doc: &mut Document,
        edit: Edit,
        stop: &AtomicBool,
        guard: bool,
    ) -> Result<Impact> {
        let p = &mut doc.project;
        let region = match &edit {
            Edit::Region { level, a, b, .. } => Some((*level, *a, *b)),
            Edit::Paste { level, at } => self.clip.as_ref().map(|clip| {
                (
                    *level,
                    (at * 1000.).round() as u32,
                    ((at + clip.duration) * 1000.).round() as u32,
                )
            }),
            _ => None,
        };
        let mut change = match edit {
            Edit::Protect { level, a, b } => {
                let ranges = p.with_protection(level, a, b, doc.duration)?;
                let mut c = Change::Protections(level, ranges);
                c.swap(p, doc.duration)?;
                c
            }
            Edit::Unprotect { level, index } => {
                let mut ranges = p
                    .protected_ranges
                    .get(&level)
                    .context("当前难度没有保护区")?
                    .clone();
                ensure!(index < ranges.len(), "请重新选择保护区");
                ranges.remove(index);
                let mut c = Change::Protections(level, ranges);
                c.swap(p, doc.duration)?;
                c
            }
            Edit::Undo => {
                let c = self.past.back_mut().context("没有可撤销的编辑")?;
                c.swap(p, doc.duration)?;
                let impact = c.impact();
                self.future.push(self.past.pop_back().unwrap());
                return Ok(impact);
            }
            Edit::Redo => {
                let c = self.future.last_mut().context("没有可重做的编辑")?;
                c.swap(p, doc.duration)?;
                let impact = c.impact();
                let change = self.future.pop().unwrap();
                self.push(change);
                return Ok(impact);
            }
            Edit::KeepChart => {
                ensure!(
                    p.settings.unapplied && p.applied_generation.is_none(),
                    "当前不是缺少原参数的草稿"
                );
                p.settings.unapplied = false;
                Change::Draft(true)
            }
            Edit::Shift { offset } => {
                let previous = p.settings.offset;
                p.shift(offset, doc.duration)?;
                Change::Shift(previous)
            }
            Edit::Note {
                level,
                index,
                value,
            } => {
                let chart = p.charts.get_mut(&level).context("无效难度")?;
                let point = modify(
                    chart,
                    index,
                    value,
                    Source::User {
                        duration: doc.duration,
                    },
                )?;
                Change::Point(level, point)
            }
            Edit::Region {
                level,
                a,
                b,
                mirror,
            } => {
                let chart = p.charts.get_mut(&level).context("无效难度")?;
                let next = crate::phrase::transform(chart, a, b, doc.duration, mirror)?;
                Change::Chart(level, std::mem::replace(chart, next))
            }
            Edit::Paste { level, at } => {
                let chart = p.charts.get_mut(&level).context("无效难度")?;
                let next =
                    self.clip
                        .as_ref()
                        .context("请先复制区间")?
                        .paste(chart, at, doc.duration)?;
                Change::Chart(level, std::mem::replace(chart, next))
            }
            Edit::Grid { level, grid } => {
                ensure!((1..=3).contains(&level), "无效难度");
                if let Some(ref g) = grid {
                    g.validate()?;
                }
                let mut c = Change::Grid(level, grid);
                c.swap(p, doc.duration)?;
                c
            }
            Edit::Regenerate { settings } => {
                let (charts, original) = doc.replace_charts(&settings, stop)?;
                Change::Rebuild(charts, Box::new(original))
            }
        };
        if guard {
            let p = &mut doc.project;
            // Validate the combined lock set before committing either half to history.
            let mut windows = Vec::new();
            let offset = p.settings.offset;
            let level = if let Change::Point(level, point) = &change {
                let limit = (doc.duration * 1000.).round() as i32;
                for item in [&point.before, &point.after].into_iter().flatten() {
                    let Gesture(t, _, _, end) = &item.value;
                    let left = ((*t * 1000.).floor() as i32 - 125).clamp(0, limit - 250);
                    let right = ((*end * 1000.).ceil() as i32 + 125).clamp(left + 250, limit);
                    windows.push(Window(left - offset, right - offset));
                }
                Some(*level)
            } else if let Some((level, a, b)) = region {
                windows.push(Window(a as i32 - offset, b as i32 - offset));
                Some(level)
            } else {
                None
            };
            if let Some(level) = level {
                let merged = match p.extended(level, &windows) {
                    Ok(merged) => merged,
                    Err(err) => {
                        change.swap(p, doc.duration)?;
                        return Err(
                            err.context("自动保护已达上限，编辑未生效。请合并保护区或关闭自动保护")
                        );
                    }
                };
                if p.protected_ranges.get(&level) != Some(&merged) {
                    let mut locks = Change::Protections(level, merged);
                    locks.swap(p, doc.duration)?;
                    change = Change::Guarded(Box::new(change), Box::new(locks));
                }
            }
        }
        self.future.clear();
        let impact = change.impact();
        self.push(change);
        Ok(impact)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn replace(
        chart: &[Note],
        index: Option<usize>,
        value: Option<Gesture>,
        duration: f64,
    ) -> Result<Chart> {
        let mut next = chart.to_vec();
        modify(&mut next, index, value, Source::User { duration })?;
        Ok(next)
    }
    #[test]
    fn single_edits_return_the_canonical_indices_and_can_be_replayed() -> Result<()> {
        let mut chart = vec![
            Note::new(1., 11, "0F"),
            Note::new(1.5, 12, "04"),
            Note::new(2., 11, "0F"),
            Note::new(2.5, 12, "01"),
        ];
        let original = chart.clone();
        let mut saved = History::default();
        let mut project = Project {
            version: 1,
            protected_ranges: Default::default(),
            applied_generation: None,
            settings: Settings::default(),
            charts: BTreeMap::from([(3, chart.clone())]),
            events: vec![],
            grids: Default::default(),
            markers: Default::default(),
        };
        let change = modify(
            &mut chart,
            Some(0),
            Some(Gesture(3., 12, "0E".into(), 3.)),
            Source::User { duration: 4. },
        )?;
        project.charts.insert(3, chart.clone());
        let mut operation = Change::Point(3, change);
        let forward = operation.impact();
        assert_eq!(
            forward,
            Impact::Note {
                level: 3,
                remove: Some(0),
                insert: Some(Placed {
                    index: 2,
                    value: Gesture(3., 11, "0E".into(), 3.)
                })
            }
        );
        operation.swap(&mut project, 4.)?;
        assert_eq!(project.charts[&3], original);
        assert_eq!(
            operation.impact(),
            Impact::Note {
                level: 3,
                remove: Some(2),
                insert: Some(Placed {
                    index: 0,
                    value: Gesture(1., 11, "0F".into(), 2.)
                })
            }
        );
        operation.swap(&mut project, 4.)?;
        assert_eq!(operation.impact(), forward);
        assert_eq!(project.charts[&3], chart);
        saved.push(operation);
        assert_eq!(saved.past.back().unwrap().size(), 2);
        Ok(())
    }

    #[test]
    fn undo_preserves_short_imported_notes_and_shifted_tails() -> Result<()> {
        for first in [-0.01, 0.2] {
            let original = vec![
                Note::new(first, 11, "01"),
                Note::new(first + 0.04, 11, "04"),
            ];
            let mut chart = original.clone();
            let removed = modify(&mut chart, Some(0), None, Source::User { duration: 1. })?;
            let before = removed.before.unwrap();
            let restored = modify(
                &mut chart,
                None,
                Some(before.value.clone()),
                Source::History,
            )?;
            assert_eq!(restored.after, Some(before));
            assert_eq!(chart, original);
            assert!(modify(
                &mut chart,
                None,
                Some(Gesture(0.25, 11, "0F".into(), 0.31)),
                Source::User { duration: 1. }
            )
            .is_err());
            assert_eq!(chart, original);
        }
        Ok(())
    }

    #[test]
    fn edit_pairs_atomically() -> Result<()> {
        let range = |a, b| Some(Gesture(a, 11, "0F".into(), b));
        let held = replace(&[], None, range(1., 3.), 6.)?;
        assert!(replace(&held, None, range(1.5, 2.5), 6.).is_err());
        assert!(replace(&held, None, range(2., 4.), 6.).is_err());
        let tap = Gesture(2., 12, "04".into(), 2.);
        let cross = replace(&held, None, Some(tap.clone()), 6.)?;
        assert_eq!(gestures(&cross)?[1], tap);
        let removed = replace(&cross, Some(0), None, 6.)?;
        assert_eq!(gestures(&removed)?, vec![tap]);
        let double = replace(
            &removed,
            Some(0),
            Some(Gesture(3., 12, "0E".into(), 3.)),
            6.,
        )?;
        assert_eq!(double.len(), 2);
        assert!(replace(&double, Some(0), None, 6.)?.is_empty());
        Ok(())
    }
}
