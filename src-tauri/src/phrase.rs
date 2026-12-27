//! Phrase operations are atomic even when a hold surrounds independent taps.
use crate::{dsp::percentile, model::*};
use anyhow::{ensure, Result};

pub struct Phrase {
    pub(crate) duration: f64,
    notes: Chart,
}

fn split(chart: &[Note], a: u32, b: u32, duration: f64) -> Result<(Chart, Chart)> {
    ensure!(
        b as f64 <= duration * 1000. + 0.5 && b.saturating_sub(a) >= 250,
        "请先设置间隔至少 250 毫秒的 A/B 点"
    );
    let (mut selected, mut kept) = (vec![], vec![]);
    for (first, last) in groups(chart)? {
        let left = (chart[first].0 * 1000.).round_ties_even();
        let right = (chart[last].0 * 1000.).round_ties_even();
        let out = if left >= b as f64 || left < a as f64 && right <= a as f64 {
            &mut kept
        } else {
            ensure!(
                left >= a as f64 && right <= b as f64,
                "区间边界穿过长按或连打，请移动 A/B 点"
            );
            &mut selected
        };
        out.push(chart[first].clone());
        if first != last {
            out.push(chart[last].clone());
        }
    }
    ensure!(!selected.is_empty(), "当前区间没有音符");
    sort(&mut selected);
    sort(&mut kept);
    Ok((selected, kept))
}

pub fn transform(chart: &[Note], a: u32, b: u32, duration: f64, mirror: bool) -> Result<Chart> {
    let (selected, mut kept) = split(chart, a, b, duration)?;
    if mirror {
        for Note(t, l, c) in selected {
            let lane = if c == "0H" { l } else { 23 - l };
            let code = match c.as_str() {
                "02" => "03",
                "03" => "02",
                other => other,
            };
            kept.push(Note::new(t, lane, code));
        }
        sort(&mut kept);
    }
    groups(&kept)?;
    Ok(kept)
}

impl Phrase {
    pub fn copy(chart: &[Note], a: u32, b: u32, duration: f64) -> Result<Self> {
        let (mut notes, _) = split(chart, a, b, duration)?;
        for n in &mut notes {
            n.0 = (n.0 - a as f64 / 1000.).max(0.);
        }
        Ok(Self {
            duration: (b - a) as f64 / 1000.,
            notes,
        })
    }
    pub fn paste(&self, chart: &[Note], at: f64, duration: f64) -> Result<Chart> {
        ensure!(
            at >= 0. && at + self.duration <= duration + 0.0005,
            "粘贴区间超出曲尾"
        );
        let mut added = self.notes.clone();
        for n in &mut added {
            n.0 += at;
            ensure!(n.0 < duration, "粘贴音符超出曲尾");
        }
        let mut spans = vec![];
        for source in [chart, &added] {
            for (first, last) in groups(source)? {
                if source[first].range() {
                    spans.push((source[first].0, source[last].0));
                }
            }
        }
        spans.sort_by(|a, b| a.0.total_cmp(&b.0));
        ensure!(
            spans.windows(2).all(|w| w[0].1 < w[1].0),
            "粘贴会改变原有持续段配对"
        );
        added.extend_from_slice(chart);
        sort(&mut added);
        groups(&added)?;
        ensure!(
            added
                .windows(2)
                .all(|w| w[0].0 == w[1].0 || w[1].0 - w[0].0 >= 0.06 - 1e-8),
            "粘贴存在冲突，原谱未修改"
        );
        Ok(added)
    }
}

/// Frontend supplies monotonic tap times in seconds. Ignore key bounce and
/// tolerate a missed beat when at least 65% of intervals agree.
pub fn tap_tempo(taps: &[f64]) -> Result<Option<f64>> {
    ensure!(
        taps.len() <= 9 && taps.iter().all(|t| t.is_finite() && *t >= 0.),
        "敲击时间无效"
    );
    let mut gaps = vec![];
    let mut prev = None;
    for &t in taps {
        if let Some(before) = prev {
            let gap = t - before;
            if gap < 0.18 {
                continue;
            }
            if gap > 1.55 {
                gaps.clear()
            } else {
                gaps.push(gap);
            }
        }
        prev = Some(t);
    }
    let n = gaps.len();
    if n < 3 {
        return Ok(None);
    }
    let median = percentile(gaps.clone(), 0.5);
    gaps.retain(|v| (*v - median).abs() <= median * 0.2);
    if gaps.len() * 100 < n * 65 {
        return Ok(None);
    }
    let bpm = 60. * gaps.len() as f64 / gaps.iter().sum::<f64>();
    Ok((40.0..=300.)
        .contains(&bpm)
        .then_some((bpm * 100.).round() / 100.))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn boundary_crossing_and_overlapping_holds_are_rejected() -> Result<()> {
        let c = vec![
            Note::new(1., 11, "0F"),
            Note::new(1.2, 12, "02"),
            Note::new(1.5, 11, "0F"),
            Note::new(2., 12, "0H"),
        ];
        assert!(Phrase::copy(&c, 1100, 1800, 3.).is_err());
        let phrase = Phrase::copy(&c, 1000, 1500, 3.)?;
        assert!(phrase.paste(&c, 1.1, 3.).is_err());
        assert!(phrase.paste(&[], 2.9, 3.).is_err());
        let dest = phrase.paste(&[], 0., 3.)?;
        assert_eq!(groups(&dest)?.len(), 2);
        assert_eq!(transform(&c, 1000, 2000, 3., false)?, vec![c[3].clone()]);
        let mirrored = transform(&c, 1000, 2250, 3., true)?;
        assert_eq!(mirrored[1], Note::new(1.2, 11, "03"));
        assert_eq!(mirrored[3], c[3]);
        Ok(())
    }
    #[test]
    fn tap_tempo_rejects_irregular_or_incomplete_inputs() -> Result<()> {
        assert_eq!(tap_tempo(&[0., 0.5, 1., 1.5, 2.5])?, Some(120.));
        assert_eq!(tap_tempo(&[0., 0.5, 1., 3.5])?, None);
        assert_eq!(tap_tempo(&[0., 0.5, 1., 1.001])?, None);
        assert_eq!(tap_tempo(&[0., 0.2, 0.7, 1.7])?, None);
        Ok(())
    }
}
