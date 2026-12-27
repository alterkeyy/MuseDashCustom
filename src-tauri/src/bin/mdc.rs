//! Headless entrypoint. Buildable without Tauri, WebKit or a display.
use anyhow::{ensure, Context, Result};
use clap::{Args, Parser, Subcommand};
use serde_json::{json, Value};
use std::{
    path::{Path, PathBuf},
    process::ExitCode,
    sync::{
        atomic::{AtomicBool, Ordering},
        Arc,
    },
};
use studio::{
    archive,
    document::{extension, practice::Practice, Document},
    editor::{Edit, History},
    media,
    model::Grid,
    variation::{Choice, Plan, Target},
};

#[derive(Parser)]
#[command(version, about = "MuseDashCustom · 离线生成 CustomAlbums 谱包")]
struct Cli {
    #[command(subcommand)]
    action: Action,
    #[arg(
        long,
        visible_alias = "force",
        global = true,
        help = "明确允许替换目标文件"
    )]
    overwrite: bool,
    #[arg(long, global = true, help = "输出紧凑 JSON")]
    json: bool,
}

#[derive(Subcommand)]
enum Action {
    /// 离线检查 FFmpeg、ffprobe、临时目录与 Vorbis 编解码
    Doctor,
    /// 将工程、单曲或指定曲包成员的选区重复为单档练习谱
    Practice {
        input: PathBuf,
        #[arg(long, help = "MDP 曲包内的文件名")]
        member: Option<String>,
        #[arg(short, long, required_unless_present = "dry_run")]
        output: Option<PathBuf>,
        #[arg(
            long,
            conflicts_with = "output",
            help = "只编译练习谱并显示数量和时长，不输出文件"
        )]
        dry_run: bool,
        #[arg(long,value_parser=clap::value_parser!(u8).range(1..=3))]
        level: u8,
        #[arg(long,num_args=2,value_names=["开始","结束"],value_parser=seconds,required_unless_present="peak",conflicts_with="peak")]
        range: Vec<f64>,
        /// 自动练习导出后最密两秒附近的片段，尽量保留完整长按和连打
        #[arg(long)]
        peak: bool,
        #[arg(long,default_value_t=100,value_parser=clap::value_parser!(u16).range(50..=125),help="速度百分比，速度和音高同步改变")]
        speed: u16,
        #[arg(long,default_value_t=3,value_parser=clap::value_parser!(u8).range(1..=12),help="练习轮数")]
        repeats: u8,
        #[arg(long,default_value_t=1000,value_parser=clap::value_parser!(u16).range(250..=5000),help="每轮结束后的静音毫秒数")]
        gap_ms: u16,
    },
    /// 试编 MDC 的一个难度或指定区间，全曲制谱设置不变
    Vary {
        input: PathBuf,
        #[arg(short, long, required_unless_present = "dry_run")]
        output: Option<PathBuf>,
        #[arg(long, conflicts_with = "output", help = "预览变化，不写文件")]
        dry_run: bool,
        #[arg(long,value_parser=clap::value_parser!(u8).range(1..=3))]
        level: u8,
        #[arg(long,num_args=2,value_names=["开始","结束"],value_parser=seconds)]
        range: Option<Vec<f64>>,
        #[arg(long)]
        density: Option<u16>,
        #[arg(long)]
        style: Option<String>,
        #[arg(long, value_delimiter=',',num_args=1..=7)]
        features: Option<Vec<String>>,
    },
    /// 按节拍校准选区，保留音符数量、组合、保护区和其他难度
    Align {
        input: PathBuf,
        #[arg(short, long, required_unless_present = "dry_run")]
        output: Option<PathBuf>,
        #[arg(
            long,
            conflicts_with = "output",
            help = "只看调整统计与对比片段，不写文件"
        )]
        dry_run: bool,
        #[arg(long,value_parser=clap::value_parser!(u8).range(1..=3))]
        level: u8,
        #[arg(long,num_args=2,value_names=["开始","结束"],value_parser=seconds,required=true)]
        range: Vec<f64>,
        #[arg(
            long,
            default_value_t = 4,
            help = "每拍细分数，允许 1、2、3、4、8，填 0 仅平移"
        )]
        snap: u8,
        #[arg(long,default_value_t=80,value_parser=clap::value_parser!(u8).range(0..=100),help="吸附力度百分比")]
        strength: u8,
        #[arg(long,default_value_t=45,value_parser=clap::value_parser!(u16).range(1..=250),help="只吸附距网格不超过指定毫秒数的音符")]
        tolerance_ms: u16,
        #[arg(long,allow_negative_numbers=true,default_value_t=0,value_parser=clap::value_parser!(i16).range(-250..=250),help="吸附前平移，负值提前")]
        shift_ms: i16,
        #[arg(long, help = "原曲中的局部首拍位置（毫秒），仅影响所在变速段")]
        anchor_ms: Option<u32>,
    },
    /// 在 MDC 内添加或解除单个难度的自动编排保护区
    Protect {
        input: PathBuf,
        #[arg(short, long)]
        output: PathBuf,
        #[arg(long,value_parser=clap::value_parser!(u8).range(1..=3))]
        level: u8,
        #[arg(long,num_args=2,value_names=["开始","结束"],value_parser=seconds,
            conflicts_with="remove",required_unless_present="remove")]
        range: Option<Vec<f64>>,
        #[arg(long,value_parser=clap::value_parser!(u16).range(1..),help="从 1 开始的本难度保护区序号")]
        remove: Option<u16>,
    },
    /// 将音视频、MDC 或 MDM 输出为 .mdm 或 .mdc
    Generate {
        input: PathBuf,
        #[arg(
            short,
            long,
            default_value = ".",
            help = "输出目录或明确的 .mdc / .mdm 文件"
        )]
        output: PathBuf,
        #[arg(long, help = "MDP 曲包内的文件名")]
        member: Option<String>,
        #[command(flatten)]
        options: Box<Options>,
    },
    /// 使用量化后的谱面时间混合带击打提示的校对音频
    Guide {
        input: PathBuf,
        #[arg(short, long)]
        output: PathBuf,
        #[arg(long, default_value_t = 3)]
        level: u8,
        #[arg(long)]
        member: Option<String>,
    },
    /// 逐首生成 MDM，单曲出错后继续
    Batch {
        #[arg(required = true)]
        inputs: Vec<PathBuf>,
        #[arg(
            long,
            conflicts_with = "overwrite",
            help = "同名输出自动添加编号，不覆盖已有文件"
        )]
        numbered: bool,
        #[arg(short, long)]
        output: PathBuf,
        #[command(flatten)]
        options: Box<Options>,
    },
    /// 创建内置 Orbit 示例
    Demo {
        #[arg(short, long)]
        output: PathBuf,
    },
    /// 校验 MDM、MDP 或恢复检查 MDC
    Check {
        input: PathBuf,
        #[arg(long, help = "完整解码主音轨和试听")]
        deep: bool,
    },
    /// 多首 MDM 合为 MDP
    Pack {
        #[arg(required = true)]
        inputs: Vec<PathBuf>,
        #[arg(short, long)]
        output: PathBuf,
        #[arg(long)]
        title: String,
        #[arg(long, default_value = "#b9a7ff")]
        color: String,
    },
    /// 读取媒体音轨、起点与预计时长，或列出曲包成员
    Probe { input: PathBuf },
}

#[derive(Args, Default)]
struct Options {
    #[arg(long, value_parser=["restore","apply","keep"],
        help="草稿处理方式。restore 还原原参数，apply 重制三档，keep 沿用缺失原参数的旧谱")]
    draft: Option<String>,
    #[arg(long)]
    title: Option<String>,
    #[arg(long)]
    author: Option<String>,
    #[arg(long)]
    designer: Option<String>,
    #[arg(long)]
    romanized: Option<String>,
    #[arg(long,num_args=3,value_names=["简单","困难","大师"])]
    stars: Option<Vec<u8>>,
    #[arg(long,conflicts_with="levels",value_parser=["all","1","2","3"])]
    difficulty: Option<String>,
    #[arg(long, conflicts_with = "cover")]
    embedded_cover: bool,
    #[arg(long, help = "仅分析和编译，不写目标文件")]
    dry_run: bool,
    #[arg(long,value_parser=["auto","cpu","cuda"],default_value="auto")]
    device: String,
    /// 按文件时间定位，长度从所选音轨的实际音频开始计算
    #[arg(long,num_args=2,value_names=["起点","时长"],value_parser=seconds,conflicts_with_all=["extract_start","extract_length"])]
    extract: Option<Vec<f64>>,
    #[arg(long)]
    scene: Option<String>,
    #[arg(long)]
    cover: Option<PathBuf>,
    #[arg(long)]
    keywords: Option<String>,
    #[arg(long, default_value_t = 1)]
    track: u16,
    #[arg(long, default_value_t = 0.)]
    extract_start: f64,
    #[arg(long, default_value_t = 0.)]
    extract_length: f64,
    #[arg(long,default_value="mix",value_parser=["mix","drums","bass","vocals","other"])]
    stem: String,
    #[arg(long)]
    bpm: Option<f64>,
    #[arg(long, help = "每拍 1、2 或 4 个候选，0 使用原曲起音")]
    pulse: Option<u8>,
    #[arg(long)]
    first: Option<f64>,
    #[arg(long, allow_negative_numbers = true)]
    offset: Option<i32>,
    #[arg(long)]
    density: Option<u16>,
    #[arg(long, num_args=3, value_names=["简单","困难","大师"], conflicts_with="density",
        help="独立设置三档的密度百分比，每档 40 至 180")]
    level_density: Option<Vec<u16>>,
    #[arg(long)]
    style: Option<String>,
    #[arg(long, value_delimiter = ',',num_args=1..=7)]
    features: Option<Vec<String>>,
    #[arg(long, value_delimiter = ',')]
    levels: Option<Vec<u8>>,
    #[arg(long)]
    variable: bool,
    /// 给指定导出档位设置变速表，例如 9=152,17=128。小节从裁剪起点计数
    #[arg(long,value_delimiter=',',value_parser=tempo_step,value_name="小节=BPM,...")]
    tempo_map: Option<Vec<(u16, u16)>>,
    #[arg(long)]
    start: Option<f64>,
    #[arg(long)]
    end: Option<f64>,
    #[arg(long, allow_negative_numbers = true)]
    gain: Option<f64>,
    #[arg(
        long,
        allow_negative_numbers = true,
        conflicts_with = "gain",
        help = "按所选片段的响度建议固定增益，-24 至 -10 LUFS，保留 1.5 dB 峰值余量"
    )]
    target_lufs: Option<f64>,
    #[arg(long)]
    fade: Option<f64>,
    #[arg(long)]
    preview: Option<f64>,
    #[arg(long)]
    length: Option<f64>,
}

fn tempo_step(value: &str) -> Result<(u16, u16), String> {
    let invalid = "变速项请用 小节=BPM，小节 2 至 999，速度 40 至 255";
    let (at, tempo) = value.split_once('=').ok_or(invalid)?;
    let bar = at.trim().parse::<u16>().map_err(|_| invalid)?;
    let bpm = tempo.trim().parse::<u16>().map_err(|_| invalid)?;
    if !(2..=999).contains(&bar) || !(40..=255).contains(&bpm) {
        return Err(invalid.into());
    }
    Ok((bar, bpm))
}

fn seconds(value: &str) -> Result<f64, String> {
    let parts = value.split(':').collect::<Vec<_>>();
    if !(1..=3).contains(&parts.len()) {
        return Err("请使用秒数或时:分:秒".into());
    }
    let mut total = 0.;
    for (i, part) in parts.iter().enumerate() {
        let n = part.parse::<f64>().map_err(|_| "无效时间")?;
        if !n.is_finite() || n < 0. || i > 0 && n >= 60. || i + 1 < parts.len() && n.fract() != 0. {
            return Err("时间范围不正确".into());
        }
        total = total * 60. + n;
    }
    Ok(total)
}

fn region_points(points: &[f64]) -> Result<(u32, u32)> {
    let [a, b] = points else {
        anyhow::bail!("请指定开始和结束时间")
    };
    ensure!(*a <= 1200. && *b <= 1200., "时间超出工程范围");
    Ok((
        (a * 1000.).round_ties_even() as u32,
        (b * 1000.).round_ties_even() as u32,
    ))
}

fn selected_features(features: Vec<String>) -> Vec<String> {
    if features == ["all"] {
        studio::model::FEATURES.map(String::from).to_vec()
    } else if features == ["none"] {
        vec![]
    } else {
        features
    }
}

impl Options {
    fn generate(
        &self,
        input: &Path,
        member: Option<&str>,
        output: &Path,
        overwrite: bool,
        stop: &AtomicBool,
    ) -> Result<Value> {
        if let Some(target) = self.target_lufs {
            media::loudness::check_target(target)?;
        }
        let mode = if self.dry_run {
            archive::Publish::New
        } else {
            archive::Publish::plan(output, overwrite)?
        };
        let saved = matches!(extension(input).as_str(), "mdc" | "mdm" | "mdp");
        ensure!(
            !saved
                || (self.track == 1
                    && self.stem == "mix"
                    && self.extract.is_none()
                    && !self.embedded_cover
                    && self.extract_start == 0.
                    && self.extract_length == 0.),
            "音轨、分轨与截取只适用于原媒体"
        );
        let manual = self.pulse.is_some_and(|v| v != 0) && !saved;
        ensure!(!manual || self.stem == "mix", "人工铺拍无需分轨");
        let import = media::Import {
            track: self.track,
            start: self.extract.as_ref().map_or(self.extract_start, |v| v[0]),
            length: self.extract.as_ref().map_or(self.extract_length, |v| v[1]),
            manual_bpm: if manual {
                self.bpm.context("人工铺拍请指定 --bpm")?
            } else {
                0.
            },
            stem: self.stem.clone(),
            device: self.device.clone(),
        };
        let arrange = self.draft.as_deref() == Some("apply")
            || self.density.is_some()
            || self.level_density.is_some()
            || self.pulse.is_some()
            || self.first.is_some()
            || self.style.is_some()
            || self.features.is_some();
        let preload_holds = saved
            && arrange
            && self.pulse.unwrap_or_default() == 0
            && self
                .features
                .as_ref()
                .is_none_or(|values| values.iter().any(|v| matches!(v.as_str(), "all" | "holds")));
        let mut doc = Document::load(Some(input), member, &import, preload_holds, stop)?;
        if let Some(mode) = self.draft.as_deref() {
            ensure!(
                doc.project.settings.unapplied,
                "当前工程没有待应用的制谱参数"
            );
            match mode {
                "restore" => doc.project.restore_generation()?,
                "keep" => {
                    ensure!(
                        doc.project.applied_generation.is_none(),
                        "此草稿已记录原参数，请使用 --draft restore 还原"
                    );
                    doc.project.settings.unapplied = false;
                }
                "apply" => {}
                _ => anyhow::bail!("不支持的草稿处理方式"),
            }
        }
        let mut cfg = doc.project.settings.clone();
        if let Some(path) = &self.cover {
            doc.cover = media::picture(path)?;
        } else if self.embedded_cover {
            if let Some(index) = doc.tags.cover {
                doc.cover = media::extract_cover(input, index, doc.temp.path(), stop)?;
            }
        }
        let regenerate = arrange
            || (!saved && self.offset.is_some())
            || (self.bpm.is_some() && (!saved || cfg.pulse != 0));
        ensure!(
            !regenerate || !matches!(self.draft.as_deref(), Some("restore" | "keep")),
            "保留现谱时不能同时传入重制参数"
        );
        macro_rules! override_fields {
            ($($field:ident),*) => {$(if let Some(value) = &self.$field { cfg.$field = value.clone(); })*}
        }
        override_fields!(
            title, author, designer, romanized, keywords, scene, bpm, pulse, first, offset,
            density, style, features, levels, start, end, gain, fade, preview, length
        );
        if let Some(v) = &self.stars {
            cfg.stars = v.as_slice().try_into().context("请提供三档星级")?;
        }
        if let Some(v) = &self.level_density {
            cfg.level_density = Some(v.as_slice().try_into().context("请提供三档密度")?);
        } else if self.density.is_some() {
            cfg.level_density = None;
        }
        if let Some(v) = &self.difficulty {
            cfg.levels = if v == "all" {
                vec![1, 2, 3]
            } else {
                vec![v.parse()?]
            };
        }
        cfg.features = selected_features(cfg.features);
        cfg.variable |= self.variable || self.tempo_map.is_some();
        if let Some(changes) = &self.tempo_map {
            ensure!(cfg.pulse == 0, "人工铺拍不支持变速表，请先关闭固定铺拍");
            ensure!(!cfg.unapplied || regenerate, "请先处理未应用的制谱参数");
            ensure!(!cfg.levels.is_empty(), "请指定至少一个难度");
            cfg.duration(doc.duration)?;
            let map = Grid {
                bpm: cfg.bpm,
                origin: cfg.start,
                changes: changes.clone(),
            };
            map.validate().context("变速小节须严格递增，不可重复")?;
            let end = if cfg.end > 0. { cfg.end } else { doc.duration };
            for &level in &cfg.levels {
                doc.project.grids.insert(level, map.clone());
                ensure!(
                    doc.grid(&cfg, level, end).changes.len() == changes.len(),
                    "变速小节已到达或超过导出终点"
                );
            }
        }
        if self.features.is_some() {
            cfg.special = false;
        }
        let adjustment = if let Some(target) = self.target_lufs {
            let mut input = media::loudness::measure(&doc.music(), &cfg, doc.duration, stop)?;
            let plan = input.suggest(target)?;
            cfg.gain = plan.gain_db;
            // The desktop uses the full peak plot. CLI summaries stay compact.
            input.peaks.clear();
            Some(json!({"input":input,"plan":plan,"ceiling":media::loudness::CEILING}))
        } else {
            None
        };
        if regenerate {
            doc.regenerate(&cfg, stop)?;
        } else {
            doc.project.shift(cfg.offset, doc.duration)?;
            doc.project.settings = cfg;
        }
        let mut report = if self.dry_run {
            doc.review(&doc.project.settings)?
        } else {
            doc.write(output, mode, stop)?
        };
        if let Some(scan) = adjustment {
            report["loudness"] = scan;
        }
        Ok(report)
    }
}

fn check_project(input: &Path, stop: &AtomicBool) -> Result<Value> {
    let doc = Document::open(Some(input), None, &Default::default(), stop)?;
    // A portable draft can be valid without a usable export range.
    let mut result = json!({
        "ok":true, "title":doc.project.settings.title,
        "unapplied":doc.project.settings.unapplied,
        "can_restore":doc.project.applied_generation.is_some(),
        "density":doc.project.settings.density,
        "level_density":doc.project.settings.level_density,
        "protected_ranges":doc.project.visible_protections(),
        "sections":studio::structure::analyze(&doc.project.events,&doc.project.settings,doc.duration),
        "duration_seconds":doc.duration,"events":doc.project.events.len()
    });
    match doc.capacity(&doc.project.settings) {
        Ok(capacity) => result["capacity"] = serde_json::to_value(capacity)?,
        Err(e) => result["capacity_error"] = e.to_string().into(),
    }
    Ok(result)
}

fn review_edit(
    input: &Path,
    output: Option<PathBuf>,
    overwrite: bool,
    level: u8,
    stop: &AtomicBool,
    prepare: impl FnOnce(&mut Document) -> Result<Plan>,
) -> Result<Value> {
    ensure!(extension(input) == "mdc", "本操作请打开 MDC 工程");
    let destination = output
        .map(|path| -> Result<_> {
            ensure!(extension(&path) == "mdc", "调整结果请保存为 MDC");
            let mode = archive::Publish::plan(&path, overwrite)?;
            Ok((path, mode))
        })
        .transpose()?;
    let mut doc = Document::open(Some(input), None, &Default::default(), stop)?;
    let plan = prepare(&mut doc)?;
    let mut result = plan.report;
    result["changed"] = plan.changed.into();
    result["saved"] = destination.is_some().into();
    if let Some((path, mode)) = destination {
        doc.project.charts.insert(level, plan.chart);
        doc.write(&path, mode, stop)?;
    }
    Ok(result)
}

fn main() -> Result<ExitCode> {
    let cli = Cli::parse();
    let stop = Arc::new(AtomicBool::new(false));
    let requested = Arc::clone(&stop);
    // A media process has its own group. Let normal cancellation drop the
    // group, its pipe reader and the temporary file before the CLI exits.
    if ctrlc::set_handler(move || requested.store(true, Ordering::Relaxed)).is_err() {
        eprintln!("当前终端不支持协作取消，强制关闭可能留下临时文件");
    }
    match execute(cli, &stop) {
        Ok(()) => Ok(ExitCode::SUCCESS),
        Err(_) if stop.load(Ordering::Relaxed) => {
            eprintln!("任务已取消，已完成的输出文件会保留");
            Ok(ExitCode::from(130))
        }
        Err(error) => Err(error),
    }
}

fn execute(cli: Cli, stop: &AtomicBool) -> Result<()> {
    let mut failure = None;
    let result = match cli.action {
        Action::Doctor => {
            let report = studio::diagnostics::diagnose(stop)?;
            if !report.ok {
                failure = Some("核心环境检查未通过，详见结果");
            }
            serde_json::to_value(report)?
        }
        Action::Practice {
            input,
            member,
            output,
            level,
            range,
            peak,
            speed,
            repeats,
            gap_ms,
            ..
        } => {
            ensure!(
                matches!(extension(&input).as_str(), "mdc" | "mdm" | "mdp"),
                "请选择 MDC 工程、MDM 单曲或 MDP 曲包"
            );
            let explicit = (!peak).then(|| region_points(&range)).transpose()?;
            let destination = output
                .map(|path| -> Result<_> {
                    ensure!(extension(&path) == "mdm", "练习谱请导出为 MDM");
                    let mode = archive::Publish::plan(&path, cli.overwrite)?;
                    Ok((path, mode))
                })
                .transpose()?;
            let doc = Document::for_playback(&input, member.as_deref(), level, stop)?;
            let (a, b) = if let Some(points) = explicit {
                points
            } else {
                let mut settings = doc.project.settings.clone();
                settings.levels = vec![level];
                let mut report = doc.review(&settings)?;
                serde_json::from_value(
                    report["charts"][level.to_string()]["practice_range_ms"].take(),
                )?
            };
            let plan = Practice {
                level,
                a,
                b,
                speed,
                repeats,
                gap_ms,
            }
            .prepare(&doc, &doc.project.settings, stop)?;
            if let Some((file, mode)) = destination {
                plan.write(&file, mode, stop)?
            } else {
                plan.summary
            }
        }
        Action::Vary {
            input,
            output,
            level,
            range,
            density,
            style,
            features,
            ..
        } => {
            let target = if let Some(points) = range {
                let (a, b) = region_points(&points)?;
                Target::Region { a, b }
            } else {
                Target::Level
            };
            let choice = Choice {
                level,
                target,
                density,
                style,
                features: features.map(selected_features),
            };
            review_edit(&input, output, cli.overwrite, level, stop, |doc| {
                choice.preview(doc, stop)
            })?
        }
        Action::Align {
            input,
            output,
            level,
            range,
            snap,
            strength,
            tolerance_ms,
            shift_ms,
            anchor_ms,
            ..
        } => {
            let (a, b) = region_points(&range)?;
            let edit = studio::alignment::Alignment {
                level,
                a,
                b,
                snap,
                strength,
                tolerance_ms,
                shift_ms,
                anchor_ms,
            };
            review_edit(&input, output, cli.overwrite, level, stop, |doc| {
                edit.preview(doc, &doc.project.settings, stop)
            })?
        }
        Action::Protect {
            input,
            output,
            level,
            range,
            remove,
        } => {
            ensure!(
                extension(&input) == "mdc" && extension(&output) == "mdc",
                "保护区需读写 MDC 工程"
            );
            let mode = archive::Publish::plan(&output, cli.overwrite)?;
            let mut doc = Document::open(Some(&input), None, &Default::default(), stop)?;
            let edit = if let Some(index) = remove {
                Edit::Unprotect {
                    level,
                    index: usize::from(index - 1),
                }
            } else {
                let points = range.context("请指定 --range 开始 结束")?;
                let (a, b) = region_points(&points)?;
                Edit::Protect { level, a, b }
            };
            History::default().apply(&mut doc, edit, stop)?;
            let mut report = doc.write(&output, mode, stop)?;
            report["protected_ranges"] = serde_json::to_value(doc.project.visible_protections())?;
            report
        }
        Action::Check { input, deep } => match extension(&input).as_str() {
            "mdp" | "mdm" => studio::verification::inspect(&input, deep, stop)?,
            "mdc" => check_project(&input, stop)?,
            _ => anyhow::bail!("请选择 MDC、MDM 或 MDP"),
        },
        Action::Guide {
            input,
            output,
            level,
            member,
        } => {
            let mode = archive::Publish::plan(&output, cli.overwrite)?;
            let doc = Document::for_playback(&input, member.as_deref(), level, stop)?;
            doc.guide(&output, &doc.project.settings, level, mode, stop)?
        }
        Action::Probe { input } => {
            if extension(&input) == "mdp" {
                archive::pack_index(&mut archive::open(&input, true)?)?
            } else {
                serde_json::to_value(media::probe(&input, stop)?)?
            }
        }
        Action::Pack {
            inputs,
            output,
            title,
            color,
        } => {
            let mode = archive::Publish::plan(&output, cli.overwrite)?;
            archive::pack(&inputs, &output, &title, &color, mode, stop)?
        }
        Action::Demo { output } => {
            let mode = archive::Publish::plan(&output, cli.overwrite)?;
            let doc = Document::open(None, None, &Default::default(), stop)?;
            doc.write(&output, mode, stop)?
        }
        Action::Generate {
            input,
            member,
            output,
            options,
        } => {
            let target = if output.is_dir() || output.extension().is_none() {
                output
                    .join(input.file_name().context("无效输入文件名")?)
                    .with_extension("mdm")
            } else {
                output
            };
            options.generate(&input, member.as_deref(), &target, cli.overwrite, stop)?
        }
        Action::Batch {
            inputs,
            output,
            options,
            numbered,
        } => {
            let report = studio::batch::process_named(
                &inputs,
                &output,
                numbered,
                stop,
                |_, input, target| options.generate(input, None, target, cli.overwrite, stop),
            )?;
            if report["ok"] != true {
                failure = Some("部分曲目未生成，详见结果");
            }
            report
        }
    };
    println!(
        "{}",
        if cli.json {
            result.to_string()
        } else {
            serde_json::to_string_pretty(&result)?
        }
    );
    if let Some(reason) = failure {
        anyhow::bail!(reason);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn tempo_map_uses_whole_bars_and_the_supported_channel_range() {
        assert_eq!(tempo_step(" 9 = 152 ").unwrap(), (9, 152));
        for bad in [
            "", "1=90", "1000=120", "20=39", "7=256", "4.5=120", "4:90", "2=80=80",
        ] {
            assert!(tempo_step(bad).is_err(), "{bad}");
        }
    }
    #[test]
    fn legacy_options_and_clock() {
        use clap::CommandFactory;
        Cli::command().debug_assert();
        let cli = Cli::try_parse_from([
            "mdc",
            "generate",
            "song.mp4",
            "--extract",
            "1:01.25",
            "20",
            "--stars",
            "2",
            "6",
            "10",
            "--difficulty",
            "3",
            "--features",
            "all",
            "--force",
            "--dry-run",
        ])
        .unwrap();
        let Action::Generate { options, .. } = cli.action else {
            panic!()
        };
        assert!(cli.overwrite && options.dry_run);
        assert_eq!(options.extract.unwrap(), vec![61.25, 20.]);
        for value in ["1:61", "-0.1", "NaN", "", "1.2:0"] {
            assert!(seconds(value).is_err());
        }
    }
}
