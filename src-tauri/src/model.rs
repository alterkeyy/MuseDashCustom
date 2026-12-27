use anyhow::{bail, ensure, Result};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

pub const CODES: [&str; 12] = [
    "01", "04", "0F", "0H", "0E", "0G", "0A", "21", "22", "23", "02", "03",
];
pub const FEATURES: [&str; 7] = [
    "holds", "cross", "doubles", "mash", "gears", "items", "variants",
];

/// Only controls that can be pending in the arrangement editor. Calibration
/// always moves the existing notes immediately, so offset is not part of this.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Generation {
    bpm: f64,
    density: u16,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    level_density: Option<[u16; 3]>,
    pulse: u8,
    first: f64,
    style: String,
    features: Vec<String>,
    special: bool,
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
#[serde(default)]
pub struct Settings {
    pub title: String,
    pub author: String,
    pub designer: String,
    pub romanized: String,
    pub keywords: String,
    pub scene: String,
    pub bpm: f64,
    pub offset: i32,
    pub density: u16,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub level_density: Option<[u16; 3]>,
    pub pulse: u8,
    pub first: f64,
    pub style: String,
    pub features: Vec<String>,
    pub special: bool,
    pub variable: bool,
    pub unapplied: bool,
    pub start: f64,
    pub end: f64,
    pub gain: f64,
    pub fade: f64,
    pub preview: f64,
    pub length: f64,
    pub stars: [u8; 3],
    pub levels: Vec<u8>,
}
impl Default for Settings {
    fn default() -> Self {
        Self {
            title: String::new(),
            author: String::new(),
            designer: "MuseDashCustom".into(),
            romanized: String::new(),
            keywords: String::new(),
            scene: "scene_01".into(),
            bpm: 120.,
            offset: 0,
            density: 100,
            level_density: None,
            pulse: 0,
            first: 0.,
            style: "balanced".into(),
            features: vec![],
            special: false,
            variable: false,
            unapplied: false,
            start: 0.,
            end: 0.,
            gain: 0.,
            fade: 0.,
            preview: -1.,
            length: 20.,
            stars: [3, 6, 9],
            levels: vec![1, 2, 3],
        }
    }
}
impl Settings {
    pub fn needs_holds(&self) -> bool {
        self.pulse == 0 && (self.special || self.features.iter().any(|name| name == "holds"))
    }

    pub fn generation(&self) -> Generation {
        Generation {
            bpm: self.bpm,
            density: self.density,
            level_density: self.level_density,
            pulse: self.pulse,
            first: self.first,
            style: self.style.clone(),
            features: self.features.clone(),
            special: self.special,
        }
    }

    pub(crate) fn with_generation(&self, applied: &Generation) -> Self {
        Self {
            bpm: applied.bpm,
            density: applied.density,
            level_density: applied.level_density,
            pulse: applied.pulse,
            first: applied.first,
            style: applied.style.clone(),
            features: applied.features.clone(),
            special: applied.special,
            unapplied: false,
            ..self.clone()
        }
    }
    pub fn studio() -> Self {
        Self {
            features: FEATURES.map(String::from).to_vec(),
            style: "phrases".into(),
            ..Self::default()
        }
    }
    pub fn check(&self) -> Result<()> {
        ensure!(
            (40.0..=300.).contains(&self.bpm)
                && (-5000..=5000).contains(&self.offset)
                && (40..=180).contains(&self.density)
                && self
                    .level_density
                    .is_none_or(|levels| levels.iter().all(|d| (40..=180).contains(d))),
            "BPM、偏移或密度超出范围"
        );
        ensure!(
            matches!(self.pulse, 0 | 1 | 2 | 4) && (0.0..=1200.).contains(&self.first),
            "人工铺拍参数无效"
        );
        ensure!(
            matches!(
                self.scene.as_str(),
                "scene_01" | "scene_02" | "scene_03" | "scene_04" | "scene_05"
            ),
            "不支持的场景"
        );
        ensure!(
            matches!(
                self.style.as_str(),
                "structure" | "phrases" | "balanced" | "mirror" | "alternate" | "treble" | "bass"
            ) && self.features.iter().all(|k| FEATURES.contains(&k.as_str())),
            "未知分轨风格或玩法"
        );
        ensure!(
            self.levels
                .iter()
                .enumerate()
                .all(|(i, k)| (1..=3).contains(k) && !self.levels[..i].contains(k))
                && self.stars.iter().all(|n| (1..=12).contains(n)),
            "难度或星级无效"
        );
        ensure!(
            [
                &self.title,
                &self.author,
                &self.designer,
                &self.keywords,
                &self.romanized
            ]
            .iter()
            .all(|t| t.chars().count() <= 500),
            "元数据过长"
        );
        ensure!(
            (0.0..=1200.).contains(&self.start)
                && (0.0..=1200.).contains(&self.end)
                && (-24.0..=12.).contains(&self.gain)
                && (0.0..=10.).contains(&self.fade)
                && (-1.0..=1200.).contains(&self.preview)
                && (1.0..=60.).contains(&self.length),
            "音频参数无效"
        );
        Ok(())
    }
    pub fn duration(&self, full: f64) -> Result<f64> {
        self.check()?;
        let end = if self.end > 0. { self.end } else { full };
        let d = end - self.start;
        ensure!(
            d >= 3. && end <= full + 0.001 && self.fade <= d / 2.,
            "裁剪须保留至少 3 秒，淡入淡出不能超过一半"
        );
        ensure!(
            self.preview == -1. || self.preview >= 0. && self.preview < d - 0.1,
            "试听起点超出裁剪范围"
        );
        Ok(d)
    }
}

pub type Event = (f64, f64, u8);
pub type Chart = Vec<Note>;
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Note(pub f64, pub u8, pub String);
impl Note {
    pub fn new(t: f64, l: u8, c: &str) -> Self {
        Self(t, l, c.to_owned())
    }
    pub fn range(&self) -> bool {
        matches!(self.2.as_str(), "0F" | "0G")
    }
}
#[derive(Debug, Clone, Serialize, Deserialize, Default, PartialEq)]
#[serde(default)]
pub struct Markers {
    pub a: Option<u32>,
    pub b: Option<u32>,
    pub bookmarks: Vec<(u32, String)>,
}
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct Grid {
    pub bpm: f64,
    #[serde(default)]
    pub origin: f64,
    pub changes: Vec<(u16, u16)>,
}
impl Grid {
    pub fn fixed(bpm: f64) -> Self {
        Self {
            bpm,
            origin: 0.,
            changes: vec![],
        }
    }
    pub fn validate(&self) -> Result<()> {
        ensure!(
            (40.0..=300.).contains(&self.bpm) && (0.0..=1200.).contains(&self.origin),
            "时间网格无效"
        );
        let mut previous = 1;
        for &(bar, bpm) in &self.changes {
            ensure!(
                bar > previous && bar <= 999 && (40..=255).contains(&bpm),
                "变速小节或速度无效"
            );
            previous = bar;
        }
        Ok(())
    }
}
// The v1 Python reader passes "settings" directly to its constructor. Keep
// extensions at the project root while exposing a single recipe over IPC.
mod portable_settings {
    use super::Settings;
    use serde::{Deserialize, Deserializer, Serialize, Serializer};

    #[derive(Serialize, Deserialize)]
    struct Fields {
        settings: Settings,
        #[serde(default, skip_serializing_if = "Option::is_none")]
        level_density: Option<[u16; 3]>,
    }

    pub(super) fn serialize<S: Serializer>(
        value: &Settings,
        serializer: S,
    ) -> Result<S::Ok, S::Error> {
        let mut settings = value.clone();
        let level_density = settings.level_density.take();
        Fields {
            settings,
            level_density,
        }
        .serialize(serializer)
    }

    pub(super) fn deserialize<'de, D: Deserializer<'de>>(reader: D) -> Result<Settings, D::Error> {
        let Fields {
            mut settings,
            level_density,
        } = Fields::deserialize(reader)?;
        if settings.level_density.is_some() {
            return Err(serde::de::Error::custom("分档密度应在工程顶层"));
        }
        settings.level_density = level_density;
        Ok(settings)
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Project {
    pub version: u8,
    #[serde(flatten, with = "portable_settings")]
    pub settings: Settings,
    /// Optional top-level v1 field. Old readers ignore it and retain the draft.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub applied_generation: Option<Generation>,
    pub charts: BTreeMap<u8, Chart>,
    pub events: Vec<Event>,
    #[serde(default)]
    pub markers: Markers,
    #[serde(default)]
    pub grids: BTreeMap<u8, Grid>,
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub protected_ranges: crate::protection::Protected,
}
impl Project {
    pub fn restore_generation(&mut self) -> Result<()> {
        let Some(baseline) = &self.applied_generation else {
            bail!("此草稿未记录上次制谱参数，可明确保留现谱或重新生成");
        };
        let restored = self.settings.with_generation(baseline);
        restored.check()?;
        self.settings = restored;
        self.applied_generation = None;
        Ok(())
    }
    /// Calibrate existing objects without replacing hand edits or analytical candidates.
    pub fn shift(&mut self, offset: i32, duration: f64) -> Result<()> {
        ensure!((-5000..=5000).contains(&offset), "偏移必须在 ±5000 毫秒内");
        let delta = f64::from(offset - self.settings.offset) / 1000.;
        ensure!(
            self.charts
                .values()
                .flatten()
                .all(|n| (-10.0..=duration + 10.).contains(&(n.0 + delta))),
            "校准后音符超出工程范围"
        );
        for note in self.charts.values_mut().flatten() {
            note.0 += delta;
        }
        self.settings.offset = offset;
        Ok(())
    }
    pub fn check(&self, duration: f64) -> Result<()> {
        self.settings.check()?;
        crate::protection::validate(&self.protected_ranges, duration)?;
        if let Some(baseline) = &self.applied_generation {
            ensure!(self.settings.unapplied, "工程没有待应用的制谱设置");
            self.settings.with_generation(baseline).check()?;
        }
        ensure!(
            self.version == 1 && self.charts.keys().copied().eq(1..=3),
            "工程版本或难度不匹配"
        );
        ensure!(
            !self.events.is_empty() && self.events.len() <= 125000,
            "候选事件数量异常"
        );
        let mut prev = -1.;
        for &(t, p, l) in &self.events {
            ensure!(
                t >= prev
                    && t >= 0.
                    && t <= duration + 0.1
                    && (0.0..1e6).contains(&p)
                    && matches!(l, 11 | 12),
                "分析事件无效"
            );
            prev = t;
        }
        for notes in self.charts.values() {
            groups(notes)?;
            ensure!(
                notes.iter().all(|n| n.0 >= -10. && n.0 <= duration + 10.),
                "音符超出工程范围"
            );
        }
        for (i, g) in &self.grids {
            ensure!((1..=3).contains(i), "难度不存在");
            g.validate()?;
        }
        let m = &self.markers;
        ensure!(
            m.bookmarks.len() <= 256
                && m.bookmarks.windows(2).all(|w| w[0].0 < w[1].0)
                && m.bookmarks
                    .iter()
                    .all(|(t, s)| *t <= (duration * 1000.) as u32
                        && !s.trim().is_empty()
                        && s.chars().count() <= 48),
            "书签无效"
        );
        ensure!(
            [m.a, m.b]
                .into_iter()
                .flatten()
                .all(|t| t <= (duration * 1000.) as u32),
            "循环点越界"
        );
        if let (Some(a), Some(b)) = (m.a, m.b) {
            ensure!(b >= a + 250, "循环范围过短");
        }
        Ok(())
    }
}

pub fn sort(notes: &mut [Note]) {
    notes.sort_by(|a, b| a.0.total_cmp(&b.0).then(a.1.cmp(&b.1)));
}

/// Indices of whole operations in the flat, time-ordered MDC event stream.
/// A held note may enclose taps on the opposite lane.
pub fn groups(notes: &[Note]) -> Result<Vec<(usize, usize)>> {
    ensure!(notes.len() <= 32766, "音符过多");
    let mut result = Vec::new();
    let mut active: Option<usize> = None;
    let mut i = 0;
    while i < notes.len() {
        let n = &notes[i];
        ensure!(
            n.0.is_finite()
                && (i == 0 || notes[i - 1].0 < n.0)
                && matches!(n.1, 11 | 12)
                && CODES.contains(&n.2.as_str()),
            "音符时间、轨道或编码无效"
        );
        if n.2 == "0E" {
            ensure!(
                active.is_none()
                    && n.1 == 11
                    && notes
                        .get(i + 1)
                        .is_some_and(|other| other.0 == n.0 && other.1 == 12 && other.2 == "0E"),
                "双押需同时包含上下轨"
            );
            result.push((i, i + 1));
            i += 2;
            continue;
        }
        if let Some(j) = active {
            let start = &notes[j];
            if start.1 == n.1 && start.2 == n.2 {
                result.push((j, i));
                active = None;
            } else if start.1 == n.1 || start.2 == "0G" || n.range() || n.2 == "0H" {
                bail!("持续段发生冲突");
            } else {
                result.push((i, i));
            }
        } else if n.range() {
            active = Some(i);
        } else {
            result.push((i, i));
        }
        i += 1;
    }
    ensure!(active.is_none(), "持续段未闭合");
    result.sort_unstable();
    Ok(result)
}

/// A crop includes only complete gestures, even when a hold spans other hits.
pub(crate) fn retained_groups(
    notes: &[Note],
    start: f64,
    stop: f64,
) -> Result<impl Iterator<Item = (usize, usize)> + '_> {
    Ok(groups(notes)?
        .into_iter()
        .filter(move |&(a, b)| notes[a].0 >= start && notes[b].0 < stop))
}

pub fn crop(notes: &[Note], start: f64, stop: f64) -> Result<Chart> {
    let mut out = vec![];
    for (a, b) in retained_groups(notes, start, stop)? {
        for i in [a, b].into_iter().take(if a == b { 1 } else { 2 }) {
            let mut note = notes[i].clone();
            note.0 -= start;
            out.push(note);
        }
    }
    sort(&mut out);
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn preserve_cross_taps() {
        let notes = vec![
            Note::new(0., 11, "0F"),
            Note::new(0.5, 12, "01"),
            Note::new(1., 11, "0F"),
            Note::new(2., 11, "0E"),
            Note::new(2., 12, "0E"),
        ];
        assert_eq!(groups(&notes).unwrap().len(), 3);
        assert_eq!(
            crop(&notes, 0.25, 1.5).unwrap(),
            vec![Note::new(0.25, 12, "01")]
        );
        assert!(groups(&notes[..4]).is_err());
    }
}
