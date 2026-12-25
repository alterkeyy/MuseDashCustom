//! Headless entrypoint. Buildable without Tauri, WebKit or a display.
use anyhow::{ensure, Context, Result};
use clap::{Args, Parser, Subcommand};
use serde_json::{json, Value};
use std::{
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
};
use studio::{
    archive,
    document::{check_album, extension, Document},
    media,
};

#[derive(Parser)]
#[command(version, about = "MuseDashCustom · 离线生成 CustomAlbums 谱包")]
struct Cli {
    #[command(subcommand)]
    action: Action,
    #[arg(long, global = true, help = "明确允许替换目标文件")]
    overwrite: bool,
    #[arg(long, global = true, help = "输出紧凑 JSON")]
    json: bool,
}

#[derive(Subcommand)]
enum Action {
    /// 将音视频、MDC 或 MDM 输出为 .mdm 或 .mdc
    Generate {
        input: PathBuf,
        #[arg(short, long)]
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
    /// 列出媒体音轨或曲包成员
    Probe { input: PathBuf },
}

#[derive(Args, Default)]
struct Options {
    #[arg(long)]
    title: Option<String>,
    #[arg(long)]
    author: Option<String>,
    #[arg(long)]
    designer: Option<String>,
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
    #[arg(long)]
    style: Option<String>,
    #[arg(long, value_delimiter = ',')]
    features: Option<Vec<String>>,
    #[arg(long, value_delimiter = ',')]
    levels: Option<Vec<u8>>,
    #[arg(long)]
    variable: bool,
    #[arg(long)]
    start: Option<f64>,
    #[arg(long)]
    end: Option<f64>,
    #[arg(long, allow_negative_numbers = true)]
    gain: Option<f64>,
    #[arg(long)]
    fade: Option<f64>,
    #[arg(long)]
    preview: Option<f64>,
    #[arg(long)]
    length: Option<f64>,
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
        let saved = matches!(extension(input).as_str(), "mdc" | "mdm" | "mdp");
        ensure!(
            !saved
                || (self.track == 1
                    && self.stem == "mix"
                    && self.extract_start == 0.
                    && self.extract_length == 0.),
            "音轨、分轨与截取只适用于原媒体"
        );
        let manual = self.pulse.is_some_and(|v| v != 0) && !saved;
        ensure!(!manual || self.stem == "mix", "人工铺拍无需分轨");
        let import = media::Import {
            track: self.track,
            start: self.extract_start,
            length: self.extract_length,
            manual_bpm: if manual {
                self.bpm.context("人工铺拍请指定 --bpm")?
            } else {
                0.
            },
            stem: self.stem.clone(),
            ..Default::default()
        };
        let mut doc = Document::open(Some(input), member, &import, stop)?;
        let mut cfg = doc.project.settings.clone();
        if let Some(path) = &self.cover {
            doc.cover = media::picture(path)?;
        }
        let regenerate = self.density.is_some()
            || self.pulse.is_some()
            || self.first.is_some()
            || self.offset.is_some()
            || self.style.is_some()
            || self.features.is_some()
            || (self.bpm.is_some() && (!saved || cfg.pulse != 0));
        macro_rules! override_fields {
            ($($field:ident),*) => {$(if let Some(value) = &self.$field { cfg.$field = value.clone(); })*}
        }
        override_fields!(
            title, author, designer, keywords, scene, bpm, pulse, first, offset, density, style,
            features, levels, start, end, gain, fade, preview, length
        );
        cfg.variable |= self.variable;
        if self.features.is_some() {
            cfg.special = false;
        }
        if regenerate {
            doc.regenerate(&cfg)?;
        } else {
            doc.project.settings = cfg;
        }
        doc.write(output, overwrite, stop)
    }
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    let stop = &AtomicBool::new(false);
    let mut failed = false;
    let result = match cli.action {
        Action::Check { input, deep } => match extension(&input).as_str() {
            "mdp" => archive::check_pack(&input, deep, stop)?,
            "mdc" => {
                let doc = Document::open(Some(&input), None, &Default::default(), stop)?;
                json!({"ok":true, "title":doc.project.settings.title,"duration_seconds":doc.duration,"events":doc.project.events.len()})
            }
            "mdm" => check_album(&input, deep, stop)?,
            _ => anyhow::bail!("请选择 MDC、MDM 或 MDP"),
        },
        Action::Guide {
            input,
            output,
            level,
            member,
        } => {
            let doc = Document::open(Some(&input), member.as_deref(), &Default::default(), stop)?;
            doc.guide(&output, &doc.project.settings, level, cli.overwrite, stop)?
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
        } => archive::pack(&inputs, &output, &title, &color, cli.overwrite, stop)?,
        Action::Demo { output } => Document::open(None, None, &Default::default(), stop)?.write(
            &output,
            cli.overwrite,
            stop,
        )?,
        Action::Generate {
            input,
            member,
            output,
            options,
        } => options.generate(&input, member.as_deref(), &output, cli.overwrite, stop)?,
        Action::Batch {
            inputs,
            output,
            options,
        } => {
            let mut seen = std::collections::HashSet::new();
            let mut results = vec![];
            for input in inputs {
                let target = output
                    .join(input.file_name().context("文件名无效")?)
                    .with_extension("mdm");
                let unique = seen.insert(target.to_string_lossy().to_lowercase());
                let result = if unique {
                    options.generate(&input, None, &target, cli.overwrite, stop)
                } else {
                    Err(anyhow::anyhow!("批次中有同名输出"))
                };
                match result {
                    Ok(v) => results.push(json!({"path":target,"report":v})),
                    Err(e) => {
                        failed = true;
                        results.push(json!({"input":input,"error":format!("{e:#}")}));
                    }
                }
            }
            json!({"ok":!failed,"results":results})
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
    ensure!(!failed, "部分曲目未生成，详见结果");
    Ok(())
}
