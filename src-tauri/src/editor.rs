//! Edits operate on complete gestures. History owns changed lanes only, never audio or PCM.
use crate::{document::Document, model::*};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, VecDeque};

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

fn replace(
    chart: &[Note],
    index: Option<usize>,
    value: Option<Gesture>,
    duration: f64,
) -> Result<Chart> {
    let mut next = chart.to_owned();
    ensure!(index.is_some() || value.is_some(), "请先选择音符");
    if let Some(i) = index {
        let (a, b) = *groups(chart)?.get(i).context("选择已失效，请重新选择")?;
        if b != a {
            next.remove(b);
        }
        next.remove(a);
    }
    if let Some(Gesture(start, lane, code, end)) = value {
        ensure!(
            matches!(lane, 11 | 12) && CODES.contains(&code.as_str()),
            "轨道或画笔无效"
        );
        let note = Note(start, lane, code.clone());
        ensure!(
            start >= 0. && start < duration && end < duration,
            "音符超出歌曲范围"
        );
        if note.range() {
            ensure!(end - start >= 0.08, "长按或连打至少持续 80 毫秒");
            for (a, b) in groups(&next)? {
                if next[a].range() {
                    ensure!(end < next[a].0 || next[b].0 < start, "持续段不可重叠");
                }
            }
        } else {
            ensure!(start == end, "请使用单点画笔");
        }
        ensure!(
            next.iter()
                .all(|n| (n.0 - start).abs() >= 0.06 - 1e-8 && (n.0 - end).abs() >= 0.06 - 1e-8),
            "与已有音符间隔不足 60 毫秒"
        );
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
    groups(&next)?;
    Ok(next)
}

#[derive(Deserialize)]
#[serde(tag = "op", rename_all = "camelCase")]
pub enum Edit {
    Note {
        level: u8,
        index: Option<usize>,
        value: Option<Gesture>,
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
    Chart(u8, Chart),
    Rebuild(BTreeMap<u8, Chart>, Box<Settings>),
    Grid(u8, Option<Grid>),
}
impl Change {
    fn size(&self) -> usize {
        match self {
            Self::Chart(_, c) => c.len(),
            Self::Rebuild(c, _) => c.values().map(Vec::len).sum(),
            Self::Grid(..) => 0,
        }
    }
    fn swap(&mut self, p: &mut Project) {
        match self {
            Self::Chart(level, c) => std::mem::swap(c, p.charts.get_mut(level).unwrap()),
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
    }
}

#[derive(Default)]
pub struct History {
    past: VecDeque<Change>,
    future: Vec<Change>,
}

impl History {
    pub fn available(&self) -> [bool; 2] {
        [!self.past.is_empty(), !self.future.is_empty()]
    }
    fn push(&mut self, change: Change) {
        self.past.push_back(change);
        while self.past.len() > 50 || self.past.iter().map(Change::size).sum::<usize>() > 250_000 {
            self.past.pop_front();
        }
    }
    /// Returns true when the generation controls must be refreshed.
    pub fn apply(&mut self, doc: &mut Document, edit: Edit) -> Result<bool> {
        let p = &mut doc.project;
        let change = match edit {
            Edit::Undo => {
                let mut c = self.past.pop_back().context("没有可撤销的编辑")?;
                c.swap(p);
                let rebuilt = matches!(c, Change::Rebuild(..));
                self.future.push(c);
                return Ok(rebuilt);
            }
            Edit::Redo => {
                let mut c = self.future.pop().context("没有可重做的编辑")?;
                c.swap(p);
                let rebuilt = matches!(c, Change::Rebuild(..));
                self.push(c);
                return Ok(rebuilt);
            }
            Edit::Note {
                level,
                index,
                value,
            } => {
                let chart = p.charts.get_mut(&level).context("无效难度")?;
                let next = replace(chart, index, value, doc.duration)?;
                Change::Chart(level, std::mem::replace(chart, next))
            }
            Edit::Grid { level, grid } => {
                ensure!((1..=3).contains(&level), "无效难度");
                if let Some(ref g) = grid {
                    g.validate()?;
                }
                let mut c = Change::Grid(level, grid);
                c.swap(p);
                c
            }
            Edit::Regenerate { settings } => {
                let c = Change::Rebuild(p.charts.clone(), Box::new(p.settings.clone()));
                doc.regenerate(&settings)?;
                c
            }
        };
        self.future.clear();
        let rebuilt = matches!(change, Change::Rebuild(..));
        self.push(change);
        Ok(rebuilt)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
