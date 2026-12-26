pub mod practice;
pub use crate::workload::profile;
use crate::{archive as zipio, arrange, bms, dsp, media, model::*};
use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::BTreeMap,
    fs::File,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
};
use tempfile::TempDir;
use zip::{ZipArchive, ZipWriter};

pub type Compilation = (Value, Vec<(String, String)>, Value);
/// Scoped to one open document. Only the most recent automatic estimate is
/// retained. Manual grids never enter this cache, even when all levels use one.
struct Estimate {
    stop: f64,
    events: Box<[Event]>,
    grid: Grid,
}

#[derive(Default)]
struct TempoCache(std::cell::RefCell<Option<Estimate>>);

impl TempoCache {
    fn resolve(
        &self,
        events: &[Event],
        cfg: &Settings,
        stop: f64,
        compute: impl FnOnce(&[Event], &Settings, f64) -> Grid,
    ) -> Grid {
        if !cfg.variable || cfg.pulse != 0 {
            return Grid {
                origin: cfg.start,
                ..Grid::fixed(cfg.bpm)
            };
        }
        if let Some(entry) = self.0.borrow().as_ref() {
            if entry.grid.origin == cfg.start
                && entry.grid.bpm == cfg.bpm
                && entry.stop == stop
                && entry.events.as_ref() == events
            {
                return entry.grid.clone();
            }
        }
        let grid = compute(events, cfg, stop);
        self.0.replace(Some(Estimate {
            stop,
            events: events.into(),
            grid: grid.clone(),
        }));
        grid
    }
}

pub struct Document {
    tempo_cache: TempoCache,
    pub source: Option<PathBuf>,
    pub temp: TempDir,
    pub project: Project,
    pub duration: f64,
    pub waveform: Vec<f32>,
    // None means the user has not requested sustained-note analysis yet.
    spans: Option<Vec<dsp::Span>>,
    pub cover: Vec<u8>,
    pub tags: media::Tags,
}

fn load_cover(zip: &mut ZipArchive<File>) -> Result<Vec<u8>> {
    let png = zipio::bytes(zip, "cover.png")?;
    let mut reader =
        image::ImageReader::with_format(std::io::Cursor::new(&png), image::ImageFormat::Png);
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(512);
    limits.max_image_height = Some(512);
    limits.max_alloc = Some(12 * 1024 * 1024);
    reader.limits(limits);
    let cover = reader.decode()?;
    ensure!(
        cover.width() == 512 && cover.height() == 512,
        "封面尺寸必须为 512 × 512"
    );
    Ok(png)
}
fn ogg(zip: &mut ZipArchive<File>, key: &str, target: &Path, stop: &AtomicBool) -> Result<()> {
    use std::io::Read;
    zipio::extract(zip, key, &mut File::create(target)?, stop)?;
    let mut f = File::open(target)?;
    let mut buf = [0u8; 27];
    f.read_exact(&mut buf)?;
    ensure!(
        &buf[..5] == b"OggS\0" && buf[26] != 0,
        "{key} 的 OGG 头无效"
    );
    let mut header = vec![0; buf[26] as usize + 7];
    f.read_exact(&mut header)?;
    ensure!(header.ends_with(b"\x01vorbis"), "{key} 缺少 Vorbis 识别头");
    Ok(())
}

fn read_album(z: &mut ZipArchive<File>) -> Result<Project> {
    let info: Value = serde_json::from_slice(&zipio::bytes(z, "info.json")?)?;
    let field = |key: &str| info[key].as_str().unwrap_or_default().to_owned();
    let bpm = field("bpm").parse::<f64>().context("无效的 BPM")?;
    let mut cfg = Settings {
        title: field("name"),
        author: field("author"),
        designer: field("levelDesigner"),
        scene: field("scene"),
        bpm,
        romanized: field("name_romanized"),
        keywords: info["searchTags"]
            .as_array()
            .map(|a| {
                a.iter()
                    .filter_map(Value::as_str)
                    .collect::<Vec<_>>()
                    .join(", ")
            })
            .unwrap_or_default(),
        levels: vec![],
        ..Settings::default()
    };
    ensure!(!cfg.title.trim().is_empty(), "歌曲名为空");
    let mut charts = BTreeMap::new();
    let mut grids = BTreeMap::new();
    for i in 1..=5u8 {
        let key = format!("difficulty{i}");
        let rating = info
            .get(&key)
            .map(|v| v.as_str().context("难度格式错误"))
            .transpose()?
            .unwrap_or("0");
        let name = format!("map{i}.bms");
        ensure!(
            z.index_for_name(&name).is_some() == (rating != "0"),
            "难度与谱面不符 · {i}"
        );
        if rating == "0" {
            continue;
        }
        ensure!(i <= 3, "不能无损导入隐藏难度");
        cfg.stars[i as usize - 1] = rating.parse()?;
        cfg.levels.push(i);
        let (notes, grid) = bms::decode(&zipio::bytes(z, &name)?, &cfg, i)?;
        cfg.variable |= !grid.changes.is_empty();
        charts.insert(i, notes);
        grids.insert(i, grid);
    }
    cfg.check()?;
    ensure!(!charts.is_empty(), "没有有效难度");
    Ok(Project {
        version: 1,
        protected_ranges: Default::default(),
        applied_generation: None,
        settings: cfg,
        charts,
        grids,
        markers: Markers::default(),
        events: vec![],
    })
}

pub fn check_album(path: &Path, deep: bool, stop: &AtomicBool) -> Result<Value> {
    let mut z = zipio::open(path, false)?;
    let p = read_album(&mut z)?;
    load_cover(&mut z)?;
    let dir = tempfile::tempdir()?;
    let mut lengths = vec![];
    for name in ["music.ogg", "demo.ogg"] {
        let target = dir.path().join(name);
        ogg(&mut z, name, &target, stop)?;
        if deep {
            lengths.push(media::decode_duration(&target, stop)?);
        }
    }
    if deep {
        ensure!(
            (2.95..=1200.05).contains(&lengths[0])
                && (0.05..=60.05).contains(&lengths[1])
                && lengths[1] <= lengths[0] + 0.05,
            "主音轨或试听时长错误"
        );
        for notes in p.charts.values() {
            ensure!(
                notes.last().unwrap().0 <= lengths[0] + 0.02,
                "末尾音符超出音乐时长"
            );
        }
    }
    let mut report = json!({"ok":true,"title":p.settings.title,"bpm":p.settings.bpm,"scene":p.settings.scene,"charts":{}});
    for (i, chart) in p.charts {
        report["charts"][i.to_string()] = profile(&chart)?;
    }
    if deep {
        report["duration_seconds"] = lengths[0].into();
        report["preview_seconds"] = lengths[1].into();
    }
    Ok(report)
}

enum Purpose {
    Editor { preload_holds: bool },
    AlbumPlayback(u8),
}

impl Document {
    /// None creates a synthetic local fixture. MDP imports address a single root member.
    pub fn open(
        source: Option<&Path>,
        member: Option<&str>,
        opt: &media::Import,
        stop: &AtomicBool,
    ) -> Result<Self> {
        Self::load(source, member, opt, false, stop)
    }

    /// CLI requests that explicitly rebuild an existing project can reuse the
    /// first decode for hold analysis instead of decoding the OGG twice.
    pub fn load(
        source: Option<&Path>,
        member: Option<&str>,
        opt: &media::Import,
        preload_holds: bool,
        stop: &AtomicBool,
    ) -> Result<Self> {
        Self::read(source, member, opt, Purpose::Editor { preload_holds }, stop)
    }

    /// A guide or practice excerpt must use an existing chart, never a chart
    /// synthesized for a vacant editor tab. MDC always stores all three tabs.
    pub fn for_playback(
        source: &Path,
        member: Option<&str>,
        level: u8,
        stop: &AtomicBool,
    ) -> Result<Self> {
        let kind = extension(source);
        ensure!(
            member.is_none() || kind == "mdp",
            "只有 MDP 曲包可以指定成员"
        );
        if matches!(kind.as_str(), "mdm" | "mdp") {
            Self::read(
                Some(source),
                member,
                &Default::default(),
                Purpose::AlbumPlayback(level),
                stop,
            )
        } else {
            Self::open(Some(source), None, &Default::default(), stop)
        }
    }

    fn read(
        source: Option<&Path>,
        member: Option<&str>,
        opt: &media::Import,
        purpose: Purpose,
        stop: &AtomicBool,
    ) -> Result<Self> {
        let temp = tempfile::tempdir()?;
        let dir = temp.path();
        let music = dir.join("music.ogg");
        let mut tags = media::Tags::default();
        let mut logical = source.map(Path::to_owned);
        let input = match source {
            None => {
                let path = dir.join("Orbit.wav");
                media::demo(&path)?;
                path
            }
            Some(src) if extension(src) == "mdp" => {
                let mut pack = zipio::open(src, true)?;
                let manifest = zipio::pack_index(&mut pack)?;
                let key = member.context("请选择曲包中的一首曲目")?;
                ensure!(
                    manifest["members"]
                        .as_array()
                        .is_some_and(|m| m.iter().any(|v| v == key)),
                    "曲包中找不到所选曲目"
                );
                let path = dir.join("track.mdm");
                zipio::extract(&mut pack, key, &mut File::create(&path)?, stop)?;
                logical = Some(src.with_file_name(key));
                path
            }
            Some(src) => src.to_owned(),
        };
        let kind = extension(&input);
        let mut cover = None;
        let saved = matches!(kind.as_str(), "mdm" | "mdc");
        let mut p = if saved {
            let mut z = zipio::open(&input, false)?;
            cover = Some(load_cover(&mut z)?);
            ogg(&mut z, "music.ogg", &music, stop)?;
            if kind == "mdc" {
                serde_json::from_slice::<Project>(&zipio::bytes(&mut z, "project.json")?)
                    .context("工程 JSON 无法读取")?
            } else {
                read_album(&mut z)?
            }
        } else {
            let options = if source.is_none() {
                &media::Import::default()
            } else {
                opt
            };
            tags = media::convert(&input, dir, options, stop)?;
            let mut cfg = Settings::studio();
            cfg.title = if !tags.title.is_empty() {
                tags.title.clone()
            } else {
                input
                    .file_stem()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .into_owned()
            };
            cfg.author = if source.is_none() {
                "MuseDashCustom".into()
            } else {
                tags.artist.clone()
            };
            Project {
                version: 1,
                protected_ranges: Default::default(),
                applied_generation: None,
                settings: cfg,
                charts: BTreeMap::new(),
                events: vec![],
                markers: Markers::default(),
                grids: BTreeMap::new(),
            }
        };
        let playback = matches!(purpose, Purpose::AlbumPlayback(_));
        if let Purpose::AlbumPlayback(level) = purpose {
            let original = p.charts.get(&level).with_context(|| {
                format!(
                    "原谱不含难度 {level}，请用 --level 选择已有难度 {:?}",
                    p.settings.levels
                )
            })?;
            // The BMS reader already supplied exact grids and timestamps.
            // Keep the normal project invariants without inventing other charts.
            p.events = original.iter().map(|n| (n.0, 1., n.1)).collect();
            for i in 1..=3 {
                p.charts.entry(i).or_default();
            }
        }
        let detect_holds = matches!(
            purpose,
            Purpose::Editor {
                preload_holds: true
            }
        ) || (!saved && (source.is_none() || opt.manual_bpm == 0.));
        let ready = kind == "mdc" || playback;
        let signal = media::signal(&music, !ready || detect_holds, stop)?;
        let duration = signal.count as f64 / dsp::RATE as f64;
        let mut spans = None;
        if detect_holds {
            spans = Some(dsp::sustains(
                signal.samples.as_deref().context("缺少音频样本")?,
                stop,
            )?);
        }
        if ready {
            p.check(duration)?;
        } else {
            let pcm = signal.samples.as_deref().context("缺少音频样本")?;
            if !saved && source.is_some() && opt.manual_bpm != 0. {
                ensure!(
                    pcm.iter().any(|v| v.abs() > 1e-6),
                    "音频为静音，请检查所选音轨"
                );
                p.settings.bpm = opt.manual_bpm;
                p.settings.pulse = 1;
                p.events = arrange::pulses(duration, opt.manual_bpm, 1, 0.)?;
            } else {
                let stem;
                let analyzed = if !saved && source.is_some() && opt.stem != "mix" {
                    stem = media::stem(dir, opt, stop)?;
                    &stem
                } else {
                    pcm
                };
                match dsp::analyze(analyzed, stop) {
                    Ok((bpm, mut events)) => {
                        if !saved {
                            p.settings.bpm = bpm;
                        }
                        events.retain(|e| e.0 < duration);
                        p.events = events;
                    }
                    Err(_) if saved => {
                        media::checkpoint(stop)?;
                        p.events = p
                            .charts
                            .last_key_value()
                            .unwrap()
                            .1
                            .iter()
                            .map(|n| (n.0, 1., n.1))
                            .collect();
                    }
                    Err(err) => return Err(err),
                }
            }
            for level in 1..=3 {
                if let std::collections::btree_map::Entry::Vacant(entry) = p.charts.entry(level) {
                    let chart = arrange::compose(
                        &p.events,
                        spans.as_deref().unwrap_or_default(),
                        duration,
                        &p.settings,
                        level,
                    )?;
                    entry.insert(chart);
                }
            }
            p.check(duration)?;
        }
        drop(signal.samples);
        let cover = match cover {
            Some(existing) => existing,
            None => media::art(&signal.wave)?,
        };
        Ok(Self {
            tempo_cache: TempoCache::default(),
            source: logical,
            temp,
            project: p,
            duration,
            waveform: signal.wave,
            spans,
            cover,
            tags,
        })
    }
    pub fn music(&self) -> PathBuf {
        self.temp.path().join("music.ogg")
    }
    pub(crate) fn prepare_holds(&mut self, cfg: &Settings, stop: &AtomicBool) -> Result<()> {
        media::checkpoint(stop)?;
        cfg.check()?;
        if self.spans.is_none() && cfg.needs_holds() {
            let pcm = media::samples(&self.music(), stop)?;
            self.spans = Some(dsp::sustains(&pcm, stop)?);
        }
        Ok(())
    }

    pub(crate) fn planned_chart(
        &self,
        cfg: &Settings,
        level: u8,
        selection: Option<crate::protection::Window>,
    ) -> Result<Chart> {
        let proposed = arrange::compose(
            &self.project.events,
            self.spans.as_deref().unwrap_or_default(),
            self.duration,
            cfg,
            level,
        )?;
        crate::protection::combine(
            &self.project,
            level,
            proposed,
            cfg.offset,
            selection,
            self.duration,
        )
    }

    pub(crate) fn replace_charts(
        &mut self,
        cfg: &Settings,
        stop: &AtomicBool,
    ) -> Result<(BTreeMap<u8, Chart>, Settings)> {
        self.prepare_holds(cfg, stop)?;
        let mut charts = BTreeMap::new();
        for level in 1..=3 {
            media::checkpoint(stop)?;
            charts.insert(level, self.planned_chart(cfg, level, None)?);
        }
        media::checkpoint(stop)?;
        let old = std::mem::replace(&mut self.project.settings, cfg.clone());
        self.project.settings.unapplied = false;
        self.project.applied_generation = None;
        Ok((std::mem::replace(&mut self.project.charts, charts), old))
    }
    pub fn regenerate(&mut self, cfg: &Settings, stop: &AtomicBool) -> Result<()> {
        self.replace_charts(cfg, stop).map(|_| ())
    }
    pub fn grid(&self, cfg: &Settings, level: u8, stop: f64) -> Grid {
        if !cfg.variable || cfg.pulse != 0 {
            return Grid::fixed(cfg.bpm);
        }
        if let Some(grid) = self
            .project
            .grids
            .get(&level)
            .filter(|g| g.bpm == cfg.bpm && g.origin == cfg.start)
        {
            let mut next = grid.clone();
            let (mut t, mut bar, mut speed) = (cfg.start, 1, cfg.bpm);
            next.changes.retain(|&(at, bpm)| {
                t += (at - bar) as f64 * 240. / speed;
                bar = at;
                speed = bpm as f64;
                t < stop
            });
            return next;
        }
        self.estimate(cfg, stop)
    }
    pub fn estimate(&self, cfg: &Settings, stop: f64) -> Grid {
        self.tempo_cache
            .resolve(&self.project.events, cfg, stop, arrange::estimate_grid)
    }
    pub fn compile(&self, cfg: &Settings) -> Result<Compilation> {
        ensure!(!cfg.unapplied, "制谱参数尚未应用，请先重新生成或还原参数");
        let full = cfg.duration(self.duration)?;
        ensure!(!cfg.levels.is_empty(), "请至少选择一个难度");
        let mut cfg = cfg.clone();
        cfg.title = bms::clean(&cfg.title);
        ensure!(!cfg.title.is_empty(), "请填写曲名");
        if cfg.author.trim().is_empty() {
            cfg.author = "Unknown".into()
        }
        if cfg.designer.trim().is_empty() {
            cfg.designer = "MuseDashCustom".into()
        }
        let mut info = json!({"name":cfg.title,"author":bms::clean(&cfg.author),"levelDesigner":bms::clean(&cfg.designer),"name_romanized":bms::clean(&cfg.romanized),"scene":cfg.scene,"bpm":cfg.bpm.to_string(),"searchTags":cfg.keywords.split([',','，']).map(str::trim).filter(|x|!x.is_empty()).collect::<Vec<_>>()});
        let mut sheets = vec![];
        let mut report = json!({"title":cfg.title,"duration_seconds":full,"charts":{}});
        let end = if cfg.end == 0. {
            self.duration
        } else {
            cfg.end
        };
        for &level in &cfg.levels {
            let chart = self.project.charts.get(&level).context("缺少谱面")?;
            let notes = crop(chart, cfg.start, end)?;
            let grid = self.grid(&cfg, level, end);
            let clock = bms::Clock::new(&grid)?;
            if notes.last().is_some_and(|n| n.0 > clock.latest_time()) {
                self.capacity(&cfg)?.ensure_fits()?;
            }
            let (data, quantized) = bms::encode_chart(&cfg, level, &grid, &clock, notes)?;
            let mut stats = profile(&quantized)?;
            stats["last_bar"] = clock
                .bar_at(quantized.last().context("没有可导出的音符")?.0)?
                .into();
            stats["trimmed"] = (chart.len() - quantized.len()).into();
            stats["tempo_changes"] = grid.changes.len().into();
            report["charts"][level.to_string()] = stats;
            info[format!("difficulty{level}")] = cfg.stars[level as usize - 1].to_string().into();
            sheets.push((format!("map{level}.bms"), data));
        }
        Ok((info, sheets, report))
    }

    pub fn write(
        &self,
        target: &Path,
        mode: impl Into<zipio::Publish>,
        stop: &AtomicBool,
    ) -> Result<Value> {
        let kind = extension(target);
        ensure!(
            matches!(kind.as_str(), "mdm" | "mdc"),
            "输出必须是 .mdm 或 .mdc"
        );
        if kind == "mdm"
            && self.source.as_ref().is_some_and(|p| {
                p.canonicalize()
                    .ok()
                    .is_some_and(|old| Some(old) == target.canonicalize().ok())
            })
        {
            bail!("请另存谱包，不要覆盖源文件");
        }
        self.project.check(self.duration)?;
        let cfg = &self.project.settings;
        let workspace = tempfile::tempdir_in(self.temp.path())?;
        zipio::atomic(
            target,
            mode,
            stop,
            |file| {
                let mut archive = ZipWriter::new(file);
                zipio::put(&mut archive, "cover.png", &self.cover)?;
                let original = self.music();
                let mut music = original.clone();
                if kind == "mdc" {
                    zipio::put(
                        &mut archive,
                        "project.json",
                        &serde_json::to_vec(&self.project)?,
                    )?;
                } else {
                    let (info, sheets, _) = self.compile(cfg)?;
                    if cfg.start > 0. || cfg.end > 0. || cfg.gain != 0. || cfg.fade > 0. {
                        music = workspace.path().join("main.ogg");
                        media::render(
                            self.temp.path(),
                            &music,
                            cfg,
                            self.duration,
                            media::Render::Full,
                            stop,
                        )?;
                    }
                    let demo = workspace.path().join("demo.ogg");
                    media::render(
                        self.temp.path(),
                        &demo,
                        cfg,
                        self.duration,
                        media::Render::Preview,
                        stop,
                    )?;
                    zipio::put(
                        &mut archive,
                        "info.json",
                        &serde_json::to_vec_pretty(&info)?,
                    )?;
                    zipio::add_file(&mut archive, "demo.ogg", &demo, stop)?;
                    for (name, data) in sheets {
                        zipio::put(&mut archive, &name, data.as_bytes())?;
                    }
                }
                zipio::add_file(&mut archive, "music.ogg", &music, stop)?;
                archive.finish()?;
                Ok(())
            },
            |path| {
                if kind == "mdm" {
                    check_album(path, false, stop)
                } else {
                    let mut archive = zipio::open(path, false)?;
                    let parsed: Project =
                        serde_json::from_slice(&zipio::bytes(&mut archive, "project.json")?)?;
                    parsed.check(self.duration)?;
                    load_cover(&mut archive)?;
                    ogg(
                        &mut archive,
                        "music.ogg",
                        &workspace.path().join("verified.ogg"),
                        stop,
                    )?;
                    Ok(json!({"ok":true,"project":cfg.title}))
                }
            },
        )
    }
}
pub fn extension(path: &Path) -> String {
    path.extension()
        .unwrap_or_default()
        .to_string_lossy()
        .to_ascii_lowercase()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reopened_project_defers_holds_and_preserves_wave_and_chart() -> Result<()> {
        let running = &AtomicBool::new(false);
        let original = Document::open(None, None, &Default::default(), running)?;
        let project = original.temp.path().join("test.mdc");
        original.write(&project, false, running)?;
        let mut doc = Document::open(Some(&project), None, &Default::default(), running)?;
        assert!(doc.spans.is_none());
        assert_eq!(doc.waveform, original.waveform);
        assert_eq!(doc.duration, original.duration);
        assert_eq!(doc.cover, media::art(&doc.waveform)?);
        let recipe = doc.project.settings.clone();
        doc.compile(&recipe)?;
        assert!(doc.spans.is_none());
        assert!(doc.regenerate(&recipe, &AtomicBool::new(true)).is_err());
        assert!(doc.spans.is_none());
        assert_eq!(doc.project.charts, original.project.charts);
        let mut disabled = recipe.clone();
        disabled.features.retain(|v| v != "holds");
        doc.regenerate(&disabled, running)?;
        assert!(doc.spans.is_none());
        doc.regenerate(&recipe, running)?;
        assert!(doc.spans.is_some());
        assert_eq!(doc.spans, original.spans);
        assert_eq!(doc.project.charts, original.project.charts);
        // Once computed the same project must not require another decode.
        std::fs::rename(doc.music(), doc.temp.path().join("held.ogg"))?;
        doc.regenerate(&recipe, running)?;
        assert_eq!(doc.project.charts, original.project.charts);
        Ok(())
    }

    #[test]
    fn automatic_grid_cache_is_bound_to_the_signal_and_trim() {
        let cache = TempoCache::default();
        let mut cfg = Settings {
            variable: true,
            ..Default::default()
        };
        let mut events = vec![(1., 1., 11)];
        let computations = std::cell::Cell::new(0);
        let compute = |events: &[Event], cfg: &Settings, end: f64| {
            computations.set(computations.get() + 1);
            arrange::estimate_grid(events, cfg, end)
        };
        for _ in 0..3 {
            cache.resolve(&events, &cfg, 42., compute);
        }
        cfg.density = 50;
        cfg.offset = 10;
        cache.resolve(&events, &cfg, 42., compute);
        assert_eq!(computations.get(), 1);
        cfg.start = 1.;
        assert_eq!(cache.resolve(&events, &cfg, 42., compute).origin, 1.);
        cfg.bpm = 141.;
        assert_eq!(cache.resolve(&events, &cfg, 42., compute).bpm, 141.);
        cache.resolve(&events, &cfg, 41., compute);
        events[0].1 = 2.;
        cache.resolve(&events, &cfg, 41., compute);
        assert_eq!(computations.get(), 5);
        cfg.pulse = 1;
        assert!(cache
            .resolve(&events, &cfg, 41., compute)
            .changes
            .is_empty());
        cfg.pulse = 0;
        cache.resolve(&events, &cfg, 41., compute);
        assert_eq!(computations.get(), 5);
    }
}
