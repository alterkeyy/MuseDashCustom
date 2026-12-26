//! Analysis on the same 11,025 Hz mono clock as the existing Studio archives.
use crate::model::Event;
use anyhow::{ensure, Result};
use rustfft::{num_complex::Complex, FftPlanner};
use std::f64::consts::TAU;
use std::sync::atomic::{AtomicBool, Ordering};

pub const RATE: usize = 11025;
pub const WAVE_POINTS: usize = 1800;
const HOP: usize = 110;
pub type Span = (f64, f64);

pub fn percentile(mut a: Vec<f64>, quantile: f64) -> f64 {
    if a.is_empty() {
        return 0.;
    }
    a.sort_unstable_by(f64::total_cmp);
    let index = (a.len() - 1) as f64 * quantile;
    let lo = index.floor() as usize;
    a[lo] + (a[index.ceil() as usize] - a[lo]) * index.fract()
}
fn frames(
    pcm: &[f32],
    len: usize,
    hop: usize,
    stop: &AtomicBool,
    mut consume: impl FnMut(usize, &[f64]),
) -> Result<()> {
    let fft = FftPlanner::new().plan_fft_forward(len);
    let mut bins = vec![Complex::<f64>::default(); len];
    let mut buf = vec![Complex::default(); fft.get_inplace_scratch_len()];
    let mut power = vec![0.; len / 2 + 1];
    let hann: Vec<_> = (0..len)
        .map(|i| 0.5 - 0.5 * (TAU * i as f64 / (len - 1) as f64).cos())
        .collect();
    for (idx, frame) in pcm.windows(len).step_by(hop).enumerate() {
        if idx % 256 == 0 {
            ensure!(!stop.load(Ordering::Relaxed), "任务已取消");
        }
        for ((x, v), gain) in bins.iter_mut().zip(frame).zip(&hann) {
            *x = Complex::new(f64::from(*v) * gain, 0.);
        }
        fft.process_with_scratch(&mut bins, &mut buf);
        for (out, bin) in power.iter_mut().zip(&bins) {
            *out = bin.norm();
        }
        consume(idx, &power);
    }
    Ok(())
}

fn peak(x: &[f32]) -> f32 {
    x.iter().fold(0f32, |a, v| a.max(v.abs()))
}
pub fn wave(pcm: &[f32]) -> Vec<f32> {
    let n = WAVE_POINTS.min(pcm.len());
    (0..n)
        .map(|i| peak(&pcm[i * pcm.len() / n..(i + 1) * pcm.len() / n]))
        .collect()
}

fn localize(frame: &[f32], base: usize) -> Option<f64> {
    let before = peak(&frame[..140]);
    let after = peak(&frame[160..]);
    if after < 1e-7 || (peak(&frame[460..]) < before * 0.1 && after < before * 1.5) {
        return None;
    }
    let pos = if base == 0 && before > after * 0.3 {
        let threshold = peak(frame) * 0.05;
        frame.iter().position(|v| v.abs() > threshold)?
    } else if after > before * 1.32 {
        let threshold = (before * 1.2).max(after * 0.05);
        160 + frame[160..].iter().position(|v| v.abs() >= threshold)?
    } else {
        320
    };
    (pos <= 505).then_some((base + pos) as f64 / RATE as f64)
}

fn autocorrelation_bpm(weights: &[f64], stop: &AtomicBool) -> Result<f64> {
    // Search only base lags and their doubles, then refine around the
    // winning period. Memoization preserves the exact original sum order.
    const MAX_LAG: usize = 85;
    const HARMONICS: usize = 9;
    let n = weights.len();
    ensure!(n > MAX_LAG * 2, "节拍窗口太短");
    let mut cache = [None; (MAX_LAG + 1) * HARMONICS + 1];
    let mut corr = |lag: usize| -> f64 {
        *cache[lag].get_or_insert_with(|| {
            weights[..n - lag]
                .iter()
                .zip(&weights[lag..])
                .map(|(a, b)| a * b)
                .sum()
        })
    };
    let mut lag = 32;
    let mut best_score = f64::NEG_INFINITY;
    for k in 32..=MAX_LAG {
        if k % 8 == 0 {
            crate::media::checkpoint(stop)?;
        }
        let score = corr(k) + 0.35 * corr(k * 2);
        // max_by selects the last equal score; preserve this tie break.
        if score.total_cmp(&best_score).is_ge() {
            lag = k;
            best_score = score;
        }
    }
    let mut periods = Vec::with_capacity(HARMONICS);
    let threshold = 0.2 * corr(lag);
    for mult in 1..=HARMONICS.min(n / (lag * 2)) {
        crate::media::checkpoint(stop)?;
        let center = lag * mult;
        let r = mult.max(2);
        let best = (center - r..=center + r)
            .max_by(|&a, &b| corr(a).total_cmp(&corr(b)))
            .unwrap();
        if corr(best) > threshold {
            periods.push(best as f64 / mult as f64);
        }
    }
    let period = if periods.is_empty() {
        lag as f64
    } else {
        percentile(periods, 0.5)
    };
    Ok(60. * RATE as f64 / HOP as f64 / period)
}

struct BeatFit {
    seconds: f64,
    // Integer beat position and the corresponding original onset index.
    aligned: Vec<(f64, usize)>,
}

fn aligned_period(times: &[f64], period: f64, balanced: bool) -> Option<BeatFit> {
    if times.len() < 12 {
        return None;
    }
    let phases: Vec<_> = times.iter().map(|t| (t - times[0]) / period).collect();
    let z: Complex<f64> = phases
        .iter()
        .map(|p| Complex::from_polar(1., TAU * p))
        .sum();
    if z.norm() / (times.len() as f64) < if balanced { 0.54 } else { 0.6 } {
        return None;
    }
    let offset = z.arg() / TAU;
    let mut parity = [0; 2];
    let mut fit = Vec::new();
    for (i, p) in phases.into_iter().enumerate() {
        let index = (p - offset).round();
        if (p - offset - index).abs() < if balanced { 0.1 } else { 0.08 } {
            parity[(index as usize) % 2] += 1;
            fit.push((index, i));
        }
    }
    let n = fit.len() as f64;
    if n / (times.len() as f64) < if balanced { 0.65 } else { 0.72 } {
        return None;
    }
    if balanced && f64::from(parity[0].min(parity[1])) < 0.2 * (fit.last()?.0 - fit.first()?.0 + 1.)
    {
        return None;
    }
    let mean = fit.iter().map(|v| v.0).sum::<f64>() / n;
    let den = fit.iter().map(|v| (v.0 - mean).powi(2)).sum::<f64>();
    if den == 0. {
        return None;
    }
    let seconds = fit
        .iter()
        .map(|&(beat, i)| (beat - mean) * times[i])
        .sum::<f64>()
        / den;
    Some(BeatFit {
        seconds,
        aligned: fit,
    })
}

fn tempo(events: &[Event], weights: &[f64], stop: &AtomicBool) -> Result<f64> {
    let times: Vec<_> = events.iter().map(|e| e.0).collect();
    let gaps: Vec<_> = times.windows(2).map(|v| v[1] - v[0]).collect();
    let period = percentile(gaps.clone(), 0.5);
    if gaps.len() >= 4 && (60. / 188.0..=60. / 70.).contains(&period) {
        let regular: Vec<_> = gaps
            .iter()
            .copied()
            .filter(|x| (x - period).abs() < 0.025f64.min(period * 0.06))
            .collect();
        let fraction = regular.len() as f64 / gaps.len() as f64;
        let stable = if fraction >= 0.8 {
            Some((regular.iter().sum::<f64>() / regular.len() as f64, None))
        } else if fraction >= 0.48 && times.len() >= 16 {
            aligned_period(&times, percentile(regular, 0.5), false)
                .map(|fit| (fit.seconds, Some(fit.aligned)))
        } else {
            None
        };
        if let Some((p, aligned)) = stable {
            let mut bpm = 60. / p;
            if bpm >= 140. && events.len() >= 16 {
                let mut sides = [Vec::new(), Vec::new()];
                if let Some(aligned) = aligned {
                    // Only compare strengths of actual fitted beats. Rounding
                    // rejected echoes to a nearby kick dilutes the strong side
                    // and can make a weak eighth-note pulse look like a beat.
                    for (beat, i) in aligned {
                        sides[beat as usize % 2].push(events[i].1);
                    }
                } else {
                    for &(t, s, _) in events {
                        sides[((t - times[0]) / p).round() as usize % 2].push(s);
                    }
                }
                if sides.iter().all(|s| s.len() >= 6) {
                    sides.sort_by(|a, b| {
                        percentile(a.clone(), 0.5).total_cmp(&percentile(b.clone(), 0.5))
                    });
                    if percentile(sides[0].clone(), 0.5) < 0.38 * percentile(sides[1].clone(), 0.5)
                        && percentile(sides[0].clone(), 0.8)
                            < 0.7 * percentile(sides[1].clone(), 0.3)
                    {
                        bpm *= 0.5;
                    }
                }
            }
            return Ok(bpm);
        }
    }
    let bpm = autocorrelation_bpm(weights, stop)?;
    if !(70.0..=94.).contains(&bpm) || events.len() < 24 {
        return Ok(bpm);
    }
    let cutoff = 0.55 * percentile(events.iter().map(|x| x.1).collect(), 0.85);
    let strong: Vec<_> = events
        .iter()
        .filter(|e| e.1 >= cutoff)
        .map(|x| x.0)
        .collect();
    if strong.len() < 12 {
        return Ok(bpm);
    }
    let range = if strong.last().unwrap() - strong[0] <= 40. {
        41.
    } else {
        24.
    };
    let mut votes = vec![];
    let mut support = 0;
    for block in strong
        .chunk_by(|a, b| ((a - strong[0]) / range).floor() == ((b - strong[0]) / range).floor())
    {
        if let Some(fit) = aligned_period(block, 30. / bpm, true) {
            let fast = 60. / fit.seconds;
            if (fast / bpm - 2.).abs() < 0.02 {
                votes.push(fast);
                support += block.len();
            }
        }
    }
    if support * 100 >= 65 * strong.len() {
        Ok(percentile(votes, 0.5))
    } else {
        Ok(bpm)
    }
}

// A stable sine leaks into adjacent bins. Spectral flux alone otherwise
// mistakes small round-off changes for rhythmic attacks, especially after Ogg.
fn steady(pcm: &[f32], stop: &AtomicBool) -> Result<bool> {
    let len = 4096;
    let count = (pcm.len() / len).min(96);
    if count < 2 {
        return Ok(false);
    }
    let mut dominant = None;
    let mut pure = true;
    let (mut min, mut max) = (f64::MAX, 0_f64);
    frames(pcm, len, (pcm.len() - len) / (count - 1), stop, |_, s| {
        let mode = (0..s.len()).max_by(|&a, &b| s[a].total_cmp(&s[b])).unwrap();
        let power = |v: &[f64]| v.iter().map(|p| p * p).sum::<f64>();
        let total = power(s);
        pure &= mode == *dominant.get_or_insert(mode)
            && power(&s[mode.saturating_sub(2)..(mode + 3).min(s.len())]) >= 0.995 * total;
        min = min.min(total);
        max = max.max(total);
    })?;
    Ok(pure && min >= max * 0.97)
}

pub fn analyze(pcm: &[f32], stop: &AtomicBool) -> Result<(f64, Vec<Event>)> {
    ensure!(
        pcm.len() >= RATE * 3 && pcm.len() <= RATE * 1200,
        "音频须为 3 秒至 20 分钟"
    );
    ensure!(pcm.iter().all(|x| x.is_finite()), "无效音频样本");
    ensure!(
        !steady(pcm, stop)?,
        "静音或持续单音，非静音素材可在高级导入指定 BPM"
    );
    let mut last = [0.; 257];
    let mut bands = Vec::with_capacity(pcm.len() / HOP);
    frames(pcm, 512, HOP, stop, |_, s| {
        let mut b = [0.; 2];
        for (i, p) in s.iter().enumerate() {
            let p = p.ln_1p();
            b[usize::from(i >= 12)] += (p - last[i]).max(0.);
            last[i] = p;
        }
        bands.push((b[0] / 12., b[1] / 245.));
    })?;
    let n = bands.len();
    let mut prefix = vec![0.];
    for &(a, b) in &bands {
        prefix.push(prefix.last().unwrap() + a + b);
    }
    let weights: Vec<_> = bands
        .iter()
        .enumerate()
        .map(|(i, (a, b))| {
            let sum = prefix[(i + 26).min(n)] - prefix[i.saturating_sub(25)];
            (a + b - 1.25 * sum / 51.).max(0.)
        })
        .collect();
    let limit = 0.16 * percentile(weights.clone(), 0.98);
    let mut events: Vec<Event> = vec![];
    let mut ratios = vec![];
    for (i, &s) in weights.iter().enumerate() {
        if s <= limit.max(1e-6) || s <= weights[(i + n - 1) % n] || s < weights[(i + 1) % n] {
            continue;
        }
        let start = i * HOP;
        if let Some(t) = localize(&pcm[start..(start + 640).min(pcm.len())], start) {
            let ratio = bands[i].1 / (bands[i].0 + 1e-8);
            if let Some(prev) = events.last_mut() {
                if t - prev.0 < 0.065 {
                    if s > prev.1 {
                        prev.1 = s;
                        *ratios.last_mut().unwrap() = ratio;
                    }
                    continue;
                }
            }
            events.push((t, s, 12));
            ratios.push(ratio);
        }
    }
    ensure!(events.len() >= 3, "节拍太少，可指定手动 BPM");
    let split = percentile(ratios.clone(), 0.5);
    for (event, ratio) in events.iter_mut().zip(ratios) {
        if ratio > split {
            event.2 = 11;
        }
    }
    let bpm = tempo(&events, &weights, stop)?;
    let bpm = if (bpm - bpm.round()).abs() < 0.2 {
        bpm.round()
    } else {
        (bpm * 10.).round() / 10.
    };
    Ok((bpm, events))
}

pub fn sustains(pcm: &[f32], stop: &AtomicBool) -> Result<Vec<Span>> {
    let mut spans = vec![];
    let mut active: [Option<(usize, usize, f64)>; 190] = [None; 190];
    let store = |out: &mut Vec<Span>, first: usize, last: usize| {
        if last - first >= 14 {
            out.push((first as f64 * 0.04, last as f64 * 0.04 + 512. / RATE as f64));
        }
    };
    frames(pcm, 1024, 441, stop, |frame, spec| {
        let max = spec[6..190].iter().copied().fold(0f64, f64::max);
        let mut peaks = [false; 190];
        for i in 7..189 {
            peaks[i] =
                spec[i] > (max * 0.23).max(0.18) && spec[i] > spec[i - 1] && spec[i] >= spec[i + 1];
        }
        for (bin, track) in active.iter_mut().enumerate().take(189).skip(7) {
            let Some((first, last, high)) = *track else {
                continue;
            };
            if let Some(p) = [bin, bin - 1, bin + 1]
                .into_iter()
                .find(|&f| peaks[f] && spec[f] > 0.16 * high)
            {
                *track = Some((first, frame, high.max(spec[p])));
                peaks[p] = false;
            } else if frame - last >= 2 {
                store(&mut spans, first, last);
                *track = None;
            }
        }
        for i in 7..189 {
            if peaks[i] && active[i].is_none() {
                active[i] = Some((frame, frame, spec[i]));
            }
        }
    })?;
    for (first, last, _) in active.into_iter().flatten() {
        store(&mut spans, first, last);
    }
    spans.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut merged: Vec<Span> = vec![];
    for span in spans {
        if let Some(prev) = merged.last_mut() {
            if span.0 - prev.0 < 0.16 {
                prev.1 = prev.1.max(span.1);
                continue;
            }
        }
        merged.push(span);
    }
    Ok(merged)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn silence_and_steady_tone_are_not_rhythm() {
        let stop = &AtomicBool::new(false);
        for hz in [0., 87.1, 440., 701.3] {
            let pcm: Vec<_> = (0..RATE * 3)
                .map(|i| (i as f64 * TAU * hz / RATE as f64).sin() as f32)
                .collect();
            assert!(analyze(&pcm, stop).is_err());
        }
    }
    #[test]
    fn shortest_clip_has_two_lags() {
        let weights = vec![1.; 296];
        assert!(autocorrelation_bpm(&weights, &AtomicBool::new(false))
            .unwrap()
            .is_finite());
        assert!(autocorrelation_bpm(&weights, &AtomicBool::new(true)).is_err());
        assert!(autocorrelation_bpm(&weights[..170], &AtomicBool::new(false)).is_err());
    }
    // Frozen eager implementation used for regression and benchmark comparisons.
    fn reference_bpm(weights: &[f64]) -> f64 {
        let n = weights.len();
        let mut corr = vec![0.; (n / 2 + 18).clamp(171, 790)];
        for (lag, c) in corr.iter_mut().enumerate() {
            *c = weights[..n - lag]
                .iter()
                .zip(&weights[lag..])
                .map(|(a, b)| a * b)
                .sum()
        }
        let score = |k: usize| corr[k] + 0.35 * corr[k * 2];
        let lag = (32..86)
            .max_by(|a, b| score(*a).total_cmp(&score(*b)))
            .unwrap();
        let mut periods = vec![];
        for mult in 1..=9.min(n / (lag * 2)) {
            let center = lag * mult;
            let r = mult.max(2);
            let best = (center - r..=center + r)
                .max_by(|a, b| corr[*a].total_cmp(&corr[*b]))
                .unwrap();
            if corr[best] > 0.2 * corr[lag] {
                periods.push(best as f64 / mult as f64)
            }
        }
        let period = if periods.is_empty() {
            lag as f64
        } else {
            percentile(periods, 0.5)
        };
        60. * RATE as f64 / HOP as f64 / period
    }

    #[test]
    fn sparse_correlation_matches_all_lags_for_ties_and_irregular_beats() {
        let stop = &AtomicBool::new(false);
        for len in [296, 310, 1023, 1548, 4096] {
            for period in [0, 32, 54, 85, 97] {
                let weights = (0..len)
                    .map(|i| {
                        if period == 0 {
                            0.
                        } else if i % period == 0 {
                            1.
                        } else {
                            (i * i % 193) as f64 / 949.
                        }
                    })
                    .collect::<Vec<_>>();
                let exact = autocorrelation_bpm(&weights, stop).unwrap();
                assert_eq!(exact.to_bits(), reference_bpm(&weights).to_bits());
            }
        }
    }

    #[test]
    #[ignore = "release-only timing comparison on a synthetic 17 minute strength envelope"]
    fn compare_tempo_cost() {
        use std::{hint::black_box, time::Instant};
        let stop = &AtomicBool::new(false);
        let n = 1020 * RATE / HOP;
        let weights = (0..n)
            .map(|i| {
                if i % 49 == 0 {
                    1.
                } else {
                    ((i % 9923).pow(2) % 193) as f64 / 949.
                }
            })
            .collect::<Vec<_>>();
        let mut old = vec![];
        let mut new = vec![];
        for i in 0..=7 {
            let before = Instant::now();
            let reference = reference_bpm(black_box(&weights));
            let middle = Instant::now();
            let candidate = autocorrelation_bpm(black_box(&weights), stop).unwrap();
            let end = Instant::now();
            assert_eq!(candidate.to_bits(), reference.to_bits());
            if i > 0 {
                old.push((middle - before).as_secs_f64() * 1000.);
                new.push((end - middle).as_secs_f64() * 1000.);
            }
        }
        eprintln!(
            "tempo median (ms) eager {:.3} sparse {:.3}",
            percentile(old, 0.5),
            percentile(new, 0.5)
        );
    }
    // A quiet echo after every other kick creates extra, off-grid events.
    // It must not change the strong/weak pattern of the fitted beats.
    #[test]
    fn offbeat_echoes_do_not_double_the_estimate_or_halve_a_fast_pulse() -> Result<()> {
        let stop = AtomicBool::new(false);
        for bpm in [73.41, 80.63, 87.90, 92.22] {
            let step = 30. / bpm;
            for (weak, want) in [(0.22, bpm), (0.91, bpm * 2.)] {
                for echo in [0.069, 0.083, 0.098] {
                    let mut hits = Vec::new();
                    for i in 0..36 {
                        let t = 0.34 + f64::from(i) * step;
                        hits.push((
                            t,
                            if i % 2 == 0 { 1. } else { weak },
                            if i % 2 == 0 { 12 } else { 11 },
                        ));
                        if i % 4 == 0 {
                            hits.push((t + echo, 0.086, 11));
                        }
                    }
                    let observed = tempo(&hits, &[0.; 1000], &stop)?;
                    assert!(
                        (observed - want).abs() < 0.01,
                        "echo={echo}, wanted {want} vs {observed}"
                    );
                }
            }
        }
        Ok(())
    }

    #[test]
    fn synthetic() {
        for bpm in [73., 95., 120., 137.5, 160., 184.] {
            let mut pcm = vec![0.; RATE * 10];
            for i in 0.. {
                let pos = (RATE as f64 * (0.21 + i as f64 * 60. / bpm)) as usize;
                if pos + 20 > pcm.len() {
                    break;
                }
                pcm[pos..pos + 20].fill(0.6);
            }
            let (found, events) = analyze(&pcm, &AtomicBool::new(false)).unwrap();
            assert!((found - bpm).abs() <= 0.2, "{bpm} got {found}");
            for (i, e) in events.iter().enumerate() {
                assert!((e.0 - 0.21 - i as f64 * 60. / bpm).abs() < 0.003);
            }
        }
    }
    #[test]
    fn detect_held() {
        let mut x = vec![0.; RATE * 4];
        for (i, p) in x.iter_mut().enumerate().take(2 * RATE).skip(RATE / 2) {
            *p = (i as f64 * TAU * 440. / RATE as f64).sin() as f32;
        }
        let spans = sustains(&x, &AtomicBool::new(false)).unwrap();
        assert!(spans.iter().any(|(a, b)| *a < 0.55 && *b > 1.9));
    }
}
