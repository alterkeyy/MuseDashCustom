use crate::dsp::{percentile, Span};
use crate::model::*;
use anyhow::{ensure, Result};

pub fn pulses(duration: f64, bpm: f64, sub: u8, first: f64) -> Result<Vec<Event>> {
    ensure!(
        (40.0..=300.).contains(&bpm)
            && matches!(sub, 1 | 2 | 4)
            && first >= 0.
            && first < duration - 0.08,
        "请检查首拍位置与速度"
    );
    let period = 60. / bpm / sub as f64;
    let count = ((duration - first - 0.08) / period).ceil() as usize;
    Ok((0..count)
        .map(|i| {
            let s = sub as usize;
            (
                first + i as f64 * period,
                if i % (4 * s) == 0 {
                    1.
                } else if i % s == 0 {
                    0.8
                } else {
                    0.5
                },
                12 - (i % 2) as u8,
            )
        })
        .collect())
}

/// Weighted interval scheduling prevents a crescendo from displacing all earlier hits.
fn select(events: &[Event], cfg: &Settings, level: u8, duration: f64) -> Vec<Event> {
    let track = usize::from(level - 1);
    let density = f64::from(
        cfg.level_density
            .map_or(cfg.density, |values| values[track]),
    );
    let gap = ([0.39, 0.235, 0.135][track] * 100. / density).max(0.10);
    let quantile = ([0.65, 0.35, 0.][track] + (100. - density) * 0.0055).clamp(0., 0.92);
    let candidates: Vec<Event> = events
        .iter()
        .filter_map(|&(time, power, lane)| {
            let t = time + cfg.offset as f64 / 1000.;
            let bias = matches!((cfg.style.as_str(), lane), ("bass", 11) | ("treble", 12));
            (t >= 0. && t < duration - 0.08 && power > 0.).then_some((
                t,
                power * if bias { 0.5 } else { 1. },
                lane,
            ))
        })
        .collect();
    let threshold = percentile(candidates.iter().map(|e| e.1).collect(), quantile);
    let phrase = |e: &Event| (e.0 * cfg.bpm / 480.) as u32;
    let mut filtered = vec![];
    for window in candidates.chunk_by(|a, b| phrase(a) == phrase(b)) {
        let local = percentile(window.iter().map(|e| e.1).collect(), quantile);
        let floor = if window.len() >= 4 || window.iter().all(|e| e.1 < threshold) {
            threshold.min(local.max(threshold * 0.04))
        } else {
            threshold
        };
        filtered.extend(window.iter().copied().filter(|e| e.1 >= floor));
    }
    let mut scores = vec![0.];
    let mut back = Vec::new();
    let mut j = 0;
    for (i, &(t, p, _)) in filtered.iter().enumerate() {
        while j < i && filtered[j].0 <= t - gap + 1e-9 {
            j += 1;
        }
        let value = scores[j] + 1. + p / (p + threshold);
        if value > scores[i] + 1e-10 {
            back.push(Some(j));
            scores.push(value);
        } else {
            back.push(None);
            scores.push(scores[i]);
        }
    }
    let mut out = vec![];
    let mut k = filtered.len();
    while k > 0 {
        if let Some(prev) = back[k - 1] {
            out.push(filtered[k - 1]);
            k = prev;
        } else {
            k -= 1;
        }
    }
    out.reverse();
    out
}

pub fn compose(
    events: &[Event],
    spans: &[Span],
    duration: f64,
    cfg: &Settings,
    level: u8,
) -> Result<Chart> {
    cfg.check()?;
    ensure!((1..=3).contains(&level), "难度无效");
    ensure!(
        (0.25..=1200.001).contains(&duration),
        "编排时长超出可用范围"
    );
    let manual;
    let src = if cfg.pulse == 0 {
        events
    } else {
        manual = pulses(duration, cfg.bpm, cfg.pulse, cfg.first)?;
        &manual
    };
    let hits = select(src, cfg, level, duration);
    let sections =
        (cfg.style == "structure").then(|| crate::structure::analyze(src, cfg, duration));
    let has = |key: &str| {
        cfg.features.iter().any(|f| f == key) || cfg.special && matches!(key, "holds" | "gears")
    };
    let beat = 60. / cfg.bpm;
    let holds = cfg.needs_holds();
    let offset = cfg.offset as f64 / 1000.;
    let accent = percentile(hits.iter().map(|e| e.1).collect(), 0.72);
    let mut next_range = 0.;
    let mut next_mash = 4. * beat;
    let mut next_gear = 0.;
    let mut next_double = 2. * beat;
    let mut next_item = 2. * beat;
    let mut released: f64 = -10.;
    let mut notes: Chart = Vec::new();
    let mut i = 0;
    let mut cursor = 0;
    let mut streak = 0;
    let patterns = [
        [12, 11, 12, 11],
        [12, 12, 11, 11],
        [11, 12, 12, 11],
        [11, 11, 12, 11],
    ];
    while i < hits.len() {
        let (t, power, mut lane) = hits[i];
        let prev = t - if i == 0 {
            -10.
        } else {
            released.max(hits[i - 1].0)
        };
        let gap = hits.get(i + 1).map_or(duration, |e| e.0) - t;
        match cfg.style.as_str() {
            "alternate" => lane = 12 - (i % 2) as u8,
            "mirror" => lane = 23 - lane,
            "structure" | "phrases" => {
                lane = if let Some(rows) = &sections {
                    let section = &rows[((t / beat / 8.) as usize).min(rows.len() - 1)];
                    crate::structure::lane(section, t / beat, level)
                } else {
                    patterns[(t / beat / 8.) as usize % 4][i % 4]
                };
                if notes.last().is_some_and(|n| n.1 == lane) {
                    streak += 1;
                } else {
                    streak = 0;
                }
                if streak >= 3 {
                    lane = 23 - lane;
                    streak = 0;
                }
            }
            _ => {}
        }
        while cursor < spans.len() && spans[cursor].1 + offset < t + 0.4 {
            cursor += 1;
        }
        if level > 1 && t >= next_range {
            let sustain = if holds {
                spans.get(cursor).map(|&(a, b)| (a + offset, b + offset))
            } else {
                None
            };
            if let Some((_, finish)) = sustain.filter(|(a, _)| *a <= t + 0.13) {
                let mut end = finish
                    .min(duration - 0.12)
                    .min(t + beat * if level == 3 { 6. } else { 4. });
                let mut j = i + 1;
                while j < hits.len() && hits[j].0 < end + 0.12 {
                    if hits[j].0 >= end - 0.12 {
                        end = hits[j].0 - 0.14;
                        break;
                    }
                    j += 1;
                }
                if end - t >= 0.43 {
                    notes.push(Note::new(t, lane, "0F"));
                    if level == 3 && has("cross") {
                        let mut last = t;
                        for &(u, p, _) in &hits[i + 1..j] {
                            if u - last >= 0.22 && end - u >= 0.17 {
                                notes.push(Note::new(
                                    u,
                                    23 - lane,
                                    if p >= accent { "04" } else { "01" },
                                ));
                                last = u;
                            }
                        }
                    }
                    notes.push(Note::new(end, lane, "0F"));
                    released = end;
                    next_range = end + 3. * beat;
                    cursor += 1;
                    i = j;
                    continue;
                }
            }
            if has("mash")
                && level == 3
                && i + 4 < hits.len()
                && t >= next_mash
                && !sustain.is_some_and(|(a, _)| a < t + 1.6 + beat * 2.)
            {
                let mut j = i;
                while j + 1 < hits.len()
                    && hits[j + 1].0 - hits[j].0 <= (beat * 0.56).min(0.26)
                    && hits[j + 1].0 - t <= 1.6
                {
                    j += 1;
                }
                if j - i >= 4 && hits[j].0 - t >= 0.5 {
                    let end = hits[j].0;
                    notes.push(Note::new(t, lane, "0G"));
                    notes.push(Note::new(end, lane, "0G"));
                    next_range = end + beat * 2.;
                    next_mash = end + beat * 12.;
                    next_double = next_double.max(end + 0.45);
                    i = j + 1;
                    continue;
                }
            }
        }
        let mut code = if power >= accent { "04" } else { "01" };
        if level > 1
            && has("doubles")
            && power >= accent
            && t >= next_double
            && prev.min(gap) >= 0.21
        {
            notes.push(Note::new(t, 11, "0E"));
            notes.push(Note::new(t, 12, "0E"));
            next_double = t + beat * if level == 3 { 6. } else { 10. };
            i += 1;
            continue;
        }
        if level == 3 && has("gears") && t >= next_gear && prev.min(gap) >= 0.42 && t >= 3. {
            code = "0H";
            lane = 12;
            next_gear = t + beat * 12.;
        } else if has("items") && t >= next_item && gap >= 0.35 && power < accent {
            code = if t > 12. && gap >= 0.48 { "22" } else { "23" };
            next_item = t + beat * 14.;
        } else if has("variants") && level > 1 {
            if power >= accent && gap >= 0.35 && i % 3 == 0 {
                code = "0A";
            } else if i % 7 == 4 && prev > 0.2 {
                code = "21";
            } else if prev <= 0.3 && matches!(i % 4, 1 | 2) {
                code = if lane == 12 { "02" } else { "03" };
            }
        }
        notes.push(Note::new(t, lane, code));
        i += 1;
    }
    groups(&notes)?;
    Ok(notes)
}

pub fn estimate_grid(events: &[Event], cfg: &Settings, stop: f64) -> Grid {
    let mut grid = Grid {
        origin: cfg.start,
        ..Grid::fixed(cfg.bpm)
    };
    if !cfg.variable || cfg.pulse != 0 {
        return grid;
    }
    let mut bar = 1;
    let mut t = cfg.start;
    let mut bpm = cfg.bpm;
    while t + 5. < stop && bar < 999 {
        if bar > 1 {
            let lo = events.partition_point(|e| e.0 < t);
            let hi = events.partition_point(|e| e.0 < (t + 10.).min(stop));
            let mut bins = [0f64; 1001];
            for &(s, v, _) in &events[lo..hi] {
                let i = ((s - t) * 100.).round() as usize;
                bins[i] = bins[i].max(v);
            }
            let mut smoothed = [0f64; 1001];
            for (i, &v) in bins.iter().enumerate() {
                if v > 0. {
                    for (k, w) in [0.2, 0.7, 1., 0.7, 0.2].iter().enumerate() {
                        if (2..1003).contains(&(i + k)) {
                            smoothed[i + k - 2] += v * w;
                        }
                    }
                }
            }
            let corr = |lag: usize| {
                smoothed[lag..]
                    .iter()
                    .zip(&smoothed)
                    .map(|(a, b)| a * b)
                    .sum::<f64>()
            };
            let mut c = [0.; 434];
            for (k, v) in c.iter_mut().enumerate() {
                *v = corr(k);
            }
            let score = |i: usize| c[i] + 0.4 * c[i * 2];
            let lag = (32..86)
                .max_by(|a, b| score(*a).total_cmp(&score(*b)))
                .unwrap();
            let mut speeds = vec![];
            for n in 1..=5 {
                let p = (lag * n - 3..=lag * n + 3)
                    .max_by(|a, b| c[*a].total_cmp(&c[*b]))
                    .unwrap();
                if c[p] > 0.15 * c[0] {
                    speeds.push(6000. * n as f64 / p as f64);
                }
            }
            if !speeds.is_empty() {
                let speed = percentile(speeds, 0.5).round();
                if c[lag] > 0.27 * c[0]
                    && (speed - bpm).abs() >= 4.
                    && (0.65..1.6).contains(&(speed / bpm))
                {
                    bpm = speed;
                    grid.changes.push((bar, bpm as u16));
                }
            }
        }
        t += 960. / bpm;
        bar += 4;
    }
    grid
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn crescendo_keeps_beats() {
        let events: Vec<_> = (0..120)
            .map(|i| (i as f64 / 10., i as f64 + 1., 11))
            .collect();
        let counts: Vec<_> = (1..=3)
            .map(|level| {
                compose(&events, &[], 15., &Settings::default(), level)
                    .unwrap()
                    .len()
            })
            .collect();
        assert_eq!(counts, [18, 35, 60]);
    }
    #[test]
    fn changes_on_bars() {
        let events: Vec<_> = (0..16)
            .map(|i| (i as f64 * 0.5, 1., 11))
            .chain((0..40).map(|i| (8. + i as f64 * 0.4, 1., 11)))
            .collect();
        let cfg = Settings {
            variable: true,
            ..Settings::default()
        };
        assert_eq!(estimate_grid(&events, &cfg, 24.).changes, [(5, 150)]);
    }
}
