//! Measure the actual cropped, grouped chart against the CustomAlbums bar limit.
//! All times shown to the user are positions in the original project audio.
use crate::{
    bms::{Clock, MAX_BARS},
    document::Document,
    model::{retained_groups, Note, Settings},
};
use anyhow::{ensure, Context, Result};
use serde::Serialize;
use std::collections::BTreeMap;

#[derive(Debug, Serialize)]
pub struct Usage {
    /// Empty levels and levels extending beyond the grid have no final bar.
    pub last_bar: Option<usize>,
    pub first_overflow: Option<f64>,
    pub limit_end: f64,
}

#[derive(Debug, Serialize)]
pub struct Capacity {
    pub max_bars: usize,
    pub levels: BTreeMap<u8, Usage>,
    pub suggested_end: Option<f64>,
}

impl Capacity {
    fn first(&self) -> Option<(u8, f64)> {
        self.levels
            .iter()
            .filter_map(|(&i, u)| u.first_overflow.map(|t| (i, t)))
            .min_by(|a, b| a.1.total_cmp(&b.1))
    }
    pub fn overflowed(&self) -> bool {
        self.first().is_some()
    }

    pub(crate) fn ensure_fits(self) -> Result<()> {
        if let Some((level, at)) = self.first() {
            return Err(Overflow {
                level,
                at,
                capacity: self,
            }
            .into());
        }
        Ok(())
    }
}

/// The CLI displays the first offending event. The studio also offers the
/// same opt-in trim as its background check, even if that query is pending.
#[derive(Debug)]
pub struct Overflow {
    pub capacity: Capacity,
    level: u8,
    at: f64,
}

impl std::error::Error for Overflow {}
impl std::fmt::Display for Overflow {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "难度 {} 在原曲 {:.3} 秒处超出 {MAX_BARS} 小节。",
            self.level, self.at
        )?;
        match self.capacity.suggested_end {
            Some(end) => write!(f, "建议将裁剪终点设为 {end:.3} 秒，或降低 BPM"),
            None => write!(f, "请移动裁剪区间或降低 BPM"),
        }
    }
}

fn usage(notes: &[Note], start: f64, stop: f64, clock: &Clock) -> Result<Usage> {
    let limit = clock.latest_time();
    // The editor keeps charts ordered and validated. The full-track hot path
    // can find the first overflowing endpoint directly, without a group list.
    let (first_overflow, last) = if notes.first().is_some_and(|n| n.0 >= start)
        && notes.last().is_some_and(|n| n.0 < stop)
    {
        let pos = notes.partition_point(|n| n.0 - start <= limit);
        (notes.get(pos).map(|n| n.0), notes.last().map(|n| n.0))
    } else {
        let mut first: Option<f64> = None;
        let mut last: Option<f64> = None;
        for (a, b) in retained_groups(notes, start, stop)? {
            let (left, right) = (notes[a].0, notes[b].0);
            last = Some(last.map_or(right, |t| t.max(right)));
            if right - start > limit {
                // A hold may enclose a tap that overflows before its tail does.
                let late = if left - start > limit { left } else { right };
                first = Some(first.map_or(late, |t| t.min(late)));
            }
        }
        (first, last)
    };
    let last_bar = if first_overflow.is_none() {
        last.map(|t| clock.bar_at(t - start)).transpose()?
    } else {
        None
    };
    Ok(Usage {
        last_bar,
        first_overflow,
        limit_end: start + limit,
    })
}

impl Document {
    fn usage_until(&self, cfg: &Settings, end: f64) -> Result<BTreeMap<u8, Usage>> {
        cfg.levels
            .iter()
            .map(|&level| {
                let chart = self.project.charts.get(&level).context("缺少谱面")?;
                let clock = Clock::new(&self.grid(cfg, level, end))?;
                Ok((level, usage(chart, cfg.start, end, &clock)?))
            })
            .collect()
    }

    pub fn capacity(&self, cfg: &Settings) -> Result<Capacity> {
        cfg.check()?;
        let end = if cfg.end == 0. {
            self.duration
        } else {
            cfg.end
        };
        ensure!(
            end > cfg.start && end <= self.duration + 0.001,
            "裁剪范围无效"
        );
        let levels = self.usage_until(cfg, end)?;
        let mut report = Capacity {
            levels,
            max_bars: MAX_BARS,
            suggested_end: None,
        };
        if !report.overflowed() {
            return Ok(report);
        }
        // Changing the tail can alter the last automatically estimated tempo.
        // Only suggest an endpoint that we have rechecked across every selected
        // level. Bound retries and omit the shortcut if no safe point is found.
        let mut retry;
        let mut current = &report.levels;
        for _ in 0..3 {
            let Some(limit) = current
                .values()
                .filter(|u| u.first_overflow.is_some())
                .map(|u| u.limit_end)
                .min_by(f64::total_cmp)
            else {
                break;
            };
            let cut = (limit * 1000.).floor() / 1000.;
            if cut - cfg.start < 3. {
                break;
            }
            retry = self.usage_until(cfg, cut)?;
            if retry.values().all(|u| u.last_bar.is_some()) {
                report.suggested_end = Some(cut);
                break;
            }
            current = &retry;
        }
        Ok(report)
    }
}
