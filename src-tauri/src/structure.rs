//! Offline rhythm segmentation. These are suggestions, never authoritative
//! lyrics or semantic labels. Motifs depend on onset shapes, not filenames.
use crate::model::{Event, Project, Settings};
use serde::Serialize;

const BINS: usize = 16;
#[derive(Default)]
struct Profile {
    bins: [f64; BINS],
    energy: f64,
    hits: usize,
    phase: [f64; 2],
    strongest: f64,
    anchor: u32,
}
impl Profile {
    fn similarity(&self, other: &Self) -> f64 {
        let norm = |bins: &[f64]| bins.iter().map(|v| v * v).sum::<f64>().sqrt();
        let scale = norm(&self.bins) * norm(&other.bins);
        if scale <= 1e-12 {
            return 0.;
        }
        let rhythm = self
            .bins
            .iter()
            .zip(other.bins)
            .map(|(a, b)| a * b)
            .sum::<f64>()
            / scale;
        rhythm * (self.energy.min(other.energy) / self.energy.max(other.energy)).sqrt()
    }
}

#[derive(Serialize, Debug)]
pub struct Section {
    pub a: u32,
    pub b: u32,
    pub role: &'static str,
    pub energy: u8,
    pub confidence: u8,
    pub motif: usize,
    pub occurrence: usize,
    pub anchor: Option<u32>,
    #[serde(skip)]
    pattern: [u8; 8],
}

/// A saved draft still displays the last applied chart. With old drafts the
/// original generation is unknown, so never manufacture uncommitted pulses.
pub fn sections_for_project(project: &Project, duration: f64) -> anyhow::Result<Vec<Section>> {
    let applied = project
        .applied_generation
        .as_ref()
        .map(|g| project.settings.with_generation(g));
    let cfg = applied.as_ref().unwrap_or(&project.settings);
    // Historical projects may have a first beat outside the audio, even
    // though their stored charts are valid. Preserve them for inspection.
    if cfg.pulse != 0 && !cfg.unapplied && cfg.first < duration - 0.08 && duration <= 1200.001 {
        let pulses = crate::arrange::pulses(duration, cfg.bpm, cfg.pulse, cfg.first)?;
        Ok(analyze(&pulses, cfg, duration))
    } else {
        Ok(analyze(&project.events, cfg, duration))
    }
}

pub fn analyze(events: &[Event], cfg: &Settings, duration: f64) -> Vec<Section> {
    if !(40.0..=300.).contains(&cfg.bpm) || !(0.25..=1200.001).contains(&duration) {
        return vec![];
    }
    let width = 480. / cfg.bpm;
    let limit = (duration * 1000.).round() as u32;
    // A very short final remainder belongs with the preceding section.
    let count = ((duration - 0.25) / width).floor().max(0.) as usize + 1;
    let mut profiles: Vec<Profile> = (0..count).map(|_| Profile::default()).collect();
    for &(time, power, _) in events {
        let t = time + f64::from(cfg.offset) / 1000.;
        if !(0.0..duration).contains(&t) || !power.is_finite() || power <= 0. {
            continue;
        }
        let index = ((t / width) as usize).min(count - 1);
        let p = &mut profiles[index];
        let pos = (t / width - index as f64) * BINS as f64;
        let bin = (pos.round() as usize).min(BINS - 1);
        let weight = power.sqrt();
        p.bins[bin] += weight;
        p.energy += weight;
        p.hits += 1;
        let (sin, cos) = (pos * std::f64::consts::TAU).sin_cos();
        p.phase[0] += cos * weight;
        p.phase[1] += sin * weight;
        if weight > p.strongest {
            p.strongest = weight;
            p.anchor = (t * 1000.).round() as u32;
        }
    }
    let peak = profiles
        .iter()
        .map(|p| p.energy)
        .fold(0., f64::max)
        .max(1e-9);
    // Compare each window to a bounded dictionary of recent motif exemplars.
    // The earliest occurrence keeps its ID even when its exemplar is evicted.
    let mut dictionary = std::collections::VecDeque::<usize>::new();
    let mut repeats = vec![0; count];
    let mut result = Vec::with_capacity(count);
    for (i, p) in profiles.iter().enumerate() {
        let a = (i as f64 * width * 1000.).round() as u32;
        let b = if i + 1 == count {
            limit
        } else {
            ((i + 1) as f64 * width * 1000.).round() as u32
        };
        let mut best = 0.79;
        let mut motif = i;
        if p.hits >= 3 {
            for &j in &dictionary {
                let score = p.similarity(&profiles[j]);
                if score > best {
                    best = score;
                    motif = j;
                }
            }
            if motif == i {
                dictionary.push_back(i);
                if dictionary.len() > 48 {
                    dictionary.pop_front();
                }
            }
        }
        let confidence = if p.hits < 3 {
            0
        } else {
            (100. * p.phase[0].hypot(p.phase[1]) / p.energy)
                .round()
                .min(100.) as u8
        };
        result.push(Section {
            a,
            b,
            role: "verse",
            energy: if p.hits == 0 {
                0
            } else {
                (p.energy / peak * 100.).round().max(1.) as u8
            },
            pattern: [0; 8],
            confidence,
            motif: motif + 1,
            occurrence: repeats[motif],
            anchor: (p.hits > 0 && b > a).then(|| p.anchor.clamp(a, b - 1)),
        });
        repeats[motif] += 1;
    }
    for (i, s) in result.iter_mut().enumerate() {
        s.role = match s.energy {
            0 => "rest",
            1..=55 if i == 0 => "intro",
            1..=55 if i + 1 == count => "outro",
            1..=30 => "break",
            65.. if repeats[s.motif - 1] >= 2 => "chorus",
            90.. => "peak",
            _ => "verse",
        };
    }
    // Energy can cross a label threshold on a repeated phrase. Keep the
    // exemplar's playing pattern while allowing the display labels to differ.
    for i in 0..result.len() {
        let reference = result[i].motif - 1;
        result[i].pattern = match result[reference].role {
            "chorus" | "peak" => [0, 1, 0, 1, 1, 0, 1, 0],
            "intro" | "break" | "outro" => [0, 0, 1, 1, 0, 0, 1, 1],
            _ => [0, 1, 1, 0, 1, 0, 0, 1],
        };
    }
    result
}

pub(crate) fn lane(section: &Section, beat: f64, level: u8) -> u8 {
    let local = ((beat * 2. % BINS as f64).round() as usize).min(BINS - 1);
    let pulse = if level == 1 {
        local / 2
    } else {
        (local / 2 + local % 2 * 3) % 8
    };
    let turn = level > 1 && local >= 12 && section.occurrence % 2 == 1;
    11 + (section.pattern[pulse] ^ ((section.motif % 2) as u8) ^ u8::from(turn))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn repeated_motifs_keep_main_pattern_and_vary_endings() {
        let events: Vec<_> = (0..24)
            .map(|i| {
                (
                    i as f64 / 2.,
                    if (8..16).contains(&i) { 0.02 } else { 1. },
                    11,
                )
            })
            .collect();
        let result = analyze(&events, &Settings::default(), 12.);
        assert_eq!(result.len(), 3);
        assert_eq!(result[0].role, "chorus");
        assert_eq!(result[1].role, "break");
        assert_eq!(result[0].motif, result[2].motif);
        assert_eq!(result[0].confidence, 100);
        assert_eq!(lane(&result[0], 1., 3), lane(&result[2], 17., 3));
        assert_ne!(lane(&result[0], 7., 3), lane(&result[2], 23., 3));
    }
    #[test]
    fn sparse_and_drifting_sections_do_not_fake_a_beat() {
        let events = vec![
            (0.0, 1., 11),
            (0.625, 1., 12),
            (1., 1., 11),
            (1.625, 1., 12),
            (8.1, 1., 11),
        ];
        let result = analyze(&events, &Settings::default(), 8.2);
        assert_eq!(result[0].confidence, 0);
        assert_eq!(result[1].anchor, Some(8100));
        assert_eq!(result.last().unwrap().b, 8200);
        let r = analyze(&[], &Settings::default(), 12.);
        assert!(r.iter().all(|s| s.anchor.is_none() && s.role == "rest"));
    }
}
