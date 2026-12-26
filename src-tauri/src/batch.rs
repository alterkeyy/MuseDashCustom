//! A serial queue owned by the current Studio process. A retry can never
//! replace or re-run a previously completed row, even after changing folders.
use crate::{
    archive,
    document::{extension, Document},
    media,
    model::Settings,
};
use anyhow::{ensure, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "camelCase", deny_unknown_fields)]
pub enum Action {
    Start {
        files: Vec<PathBuf>,
        directory: PathBuf,
        numbered: bool,
        preset: Option<Box<Settings>>,
        #[serde(rename = "targetLufs")]
        target_lufs: Option<f64>,
    },
    Retry {
        id: u64,
        index: Option<usize>,
        directory: Option<PathBuf>,
        numbered: Option<bool>,
        options: Option<media::Import>,
    },
    Forget {
        id: u64,
    },
}
#[derive(Serialize)]
pub struct Progress {
    pub position: usize,
    pub total: usize,
    pub name: String,
}

#[derive(Default, PartialEq, Eq, Clone, Copy)]
enum Collision {
    // The CLI converter handles its own explicit overwrite and dry-run rules.
    #[default]
    Cli,
    Keep,
    Number,
}
impl From<bool> for Collision {
    fn from(number: bool) -> Self {
        if number {
            Self::Number
        } else {
            Self::Keep
        }
    }
}

#[derive(Default)]
struct Completion {
    // Full reports are moved out once by CLI/legacy callers. Gain summaries
    // must survive every retry, but never retain the analysis envelope.
    details: Option<Value>,
    gain: Option<media::loudness::Adjustment>,
}

enum Status {
    Pending,
    Failed(String),
    Completed { path: PathBuf, report: Completion },
}
struct Job {
    input: PathBuf,
    options: Option<media::Import>,
    status: Status,
}

#[derive(Default)]
pub struct Queue {
    id: u64,
    jobs: Vec<Job>,
    directory: PathBuf,
    mode: Collision,
    preset: Option<Settings>,
    target_lufs: Option<f64>,
}

fn name_key(path: &Path) -> String {
    path.file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .to_lowercase()
}

fn plan(
    input: &Path,
    directory: &Path,
    used: &mut HashSet<String>,
    collision: Collision,
    stop: &AtomicBool,
) -> Result<PathBuf> {
    let target = directory
        .join(input.file_name().context("文件名无效")?)
        .with_extension("mdm");
    if collision != Collision::Number {
        ensure!(used.insert(name_key(&target)), "批次中有同名输出");
        if collision == Collision::Keep {
            ensure!(archive::stamp(&target)?.is_none(), "同名文件已存在，未覆盖");
        }
        return Ok(target);
    }
    let stem = target.file_stem().context("无效的输出名称")?;
    for n in 1usize.. {
        media::checkpoint(stop)?;
        let path = if n == 1 {
            target.clone()
        } else {
            let mut name = stem.to_os_string();
            name.push(format!(" ({n}).mdm"));
            directory.join(name)
        };
        let key = name_key(&path);
        if used.contains(&key) {
            continue;
        }
        match std::fs::symlink_metadata(&path) {
            Ok(_) => continue,
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {
                used.insert(key);
                return Ok(path);
            }
            Err(e) => return Err(e.into()),
        }
    }
    anyhow::bail!("无法分配唯一的输出文件名")
}

// The template must not copy a song's title, BPM, calibration or clip bounds.
fn preset(source: Settings) -> Result<Settings> {
    ensure!(!source.unapplied, "请先应用或还原制谱参数");
    let cfg = Settings {
        style: source.style,
        density: source.density,
        level_density: source.level_density,
        designer: source.designer,
        scene: source.scene,
        stars: source.stars,
        levels: source.levels,
        features: source.features,
        special: source.special,
        variable: source.variable,
        ..Default::default()
    };
    cfg.check()?;
    ensure!(!cfg.levels.is_empty(), "模板至少要选择一个导出难度");
    Ok(cfg)
}

fn convert(
    job: &Job,
    target: &Path,
    template: Option<&Settings>,
    target_lufs: Option<f64>,
    stop: &AtomicBool,
) -> Result<Completion> {
    let kind = extension(&job.input);
    ensure!(kind != "mdp", "多曲包请单独打开，选择一首后再导出");
    let options = job.options.clone().unwrap_or_default();
    let mut doc = Document::open(Some(&job.input), None, &options, stop)?;
    if let Some(cfg) = template.filter(|_| !matches!(kind.as_str(), "mdm" | "mdc")) {
        let original = &doc.project.settings;
        let cfg = Settings {
            title: original.title.clone(),
            author: original.author.clone(),
            bpm: original.bpm,
            pulse: original.pulse,
            first: original.first,
            ..cfg.clone()
        };
        doc.regenerate(&cfg, stop)?;
    }
    let gain = if let Some(goal) = target_lufs {
        let reading =
            media::loudness::measure(&doc.music(), &doc.project.settings, doc.duration, stop)?;
        let suggestion = reading.suggest(goal)?;
        doc.project.settings.gain = suggestion.gain_db;
        Some(suggestion)
    } else {
        None
    };
    let details = Some(doc.write(target, archive::Publish::New, stop)?);
    Ok(Completion { details, gain })
}

impl Queue {
    fn new(
        files: Vec<PathBuf>,
        directory: PathBuf,
        mode: Collision,
        preset: Option<Settings>,
    ) -> Result<Self> {
        ensure!(!files.is_empty(), "请先选择输入文件");
        Ok(Self {
            jobs: files
                .into_iter()
                .map(|input| Job {
                    input,
                    options: None,
                    status: Status::Pending,
                })
                .collect(),
            directory,
            mode,
            preset,
            target_lufs: None,
            id: 0,
        })
    }
    fn ensure_current(&self, id: u64) -> Result<()> {
        ensure!(
            id == self.id && !self.jobs.is_empty(),
            "批次已经更新，请查看最新结果"
        );
        Ok(())
    }
    pub fn execute(
        &mut self,
        action: Action,
        stop: &AtomicBool,
        finish_current: &AtomicBool,
        progress: impl Fn(Progress),
    ) -> Result<Value> {
        let revision = self.id.checked_add(1).context("批次序号已用完")?;
        let single = match action {
            Action::Start {
                files,
                directory,
                numbered,
                preset: settings,
                target_lufs,
            } => {
                if let Some(goal) = target_lufs {
                    media::loudness::check_target(goal)?;
                }
                ensure!(directory.is_dir(), "请重新选择有效的输出目录");
                let recipe = settings.map(|s| preset(*s)).transpose()?;
                *self = Self::new(files, directory, numbered.into(), recipe)?;
                self.target_lufs = target_lufs;
                None
            }
            Action::Retry {
                id,
                index,
                directory,
                numbered,
                options,
            } => {
                self.ensure_current(id)?;
                if let Some(i) = index {
                    let item = self.jobs.get(i).context("找不到本曲目")?;
                    ensure!(
                        !matches!(item.status, Status::Completed { .. }),
                        "已完成曲目不会重复生成"
                    );
                } else {
                    ensure!(
                        self.jobs
                            .iter()
                            .any(|job| !matches!(job.status, Status::Completed { .. })),
                        "批次已全部完成"
                    );
                }
                let dest = directory.as_ref().unwrap_or(&self.directory);
                ensure!(dest.is_dir(), "请重新选择有效的输出目录");
                if let Some(adjusted) = options {
                    let i = index.context("一次只能调整一首曲目的导入选项")?;
                    let job = &mut self.jobs[i];
                    ensure!(
                        !matches!(extension(&job.input).as_str(), "mdc" | "mdm" | "mdp"),
                        "仅音视频可调整导入选项"
                    );
                    adjusted.check()?;
                    ensure!(
                        adjusted.stem == "mix",
                        "批量制谱仅使用原曲，请在高级导入中单独分轨"
                    );
                    job.options = Some(adjusted);
                }
                if let Some(dir) = directory {
                    self.directory = dir;
                }
                if let Some(number) = numbered {
                    self.mode = number.into();
                }
                index
            }
            Action::Forget { id } => {
                self.ensure_current(id)?;
                *self = Queue {
                    id: revision,
                    ..Default::default()
                };
                return Ok(json!({"cleared":true}));
            }
        };
        self.id = revision;
        let goal = self.target_lufs;
        self.run(
            single,
            stop,
            finish_current,
            progress,
            |_, job, target, preset| {
                let mut result = convert(job, target, preset, goal, stop)?;
                result.details = None;
                Ok(result)
            },
        )
    }

    fn run(
        &mut self,
        single: Option<usize>,
        stop: &AtomicBool,
        finish: &AtomicBool,
        progress: impl Fn(Progress),
        mut convert: impl FnMut(usize, &Job, &Path, Option<&Settings>) -> Result<Completion>,
    ) -> Result<Value> {
        let mut used = HashSet::new();
        let mut jobs = vec![];
        for (i, item) in self.jobs.iter().enumerate() {
            if let Status::Completed { path, .. } = &item.status {
                used.insert(name_key(path));
            } else if single.is_none_or(|row| row == i) {
                jobs.push(i);
            }
        }
        let total = jobs.len();
        for (position, index) in jobs.into_iter().enumerate() {
            if stop.load(Ordering::Relaxed) || finish.load(Ordering::Relaxed) {
                break;
            }
            let job = &mut self.jobs[index];
            let input = &job.input;
            job.status = Status::Pending;
            progress(Progress {
                position: position + 1,
                total,
                name: input
                    .file_name()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .into_owned(),
            });
            let result = (|| {
                media::checkpoint(stop)?;
                let path = plan(input, &self.directory, &mut used, self.mode, stop)?;
                let report = convert(index, job, &path, self.preset.as_ref())?;
                Ok::<_, anyhow::Error>(Status::Completed { path, report })
            })();
            job.status = match result {
                Ok(success) => success,
                Err(_) if stop.load(Ordering::Relaxed) => break,
                Err(error) => Status::Failed(format!("{error:#}")),
            };
        }
        Ok(self.report())
    }

    fn report(&mut self) -> Value {
        let (mut completed, mut failed) = (0usize, 0usize);
        let results = self
            .jobs
            .iter_mut()
            .enumerate()
            .map(|(index, job)| {
                let mut row = json!({"index":index,"input":job.input.to_string_lossy()});
                if let Some(options) = &job.options {
                    row["options"] = json!(options);
                }
                match &mut job.status {
                    Status::Pending => row["status"] = "pending".into(),
                    Status::Completed { path, report } => {
                        completed += 1;
                        row["status"] = "done".into();
                        row["path"] = json!(path.to_string_lossy());
                        // Only one-shot callers request full per-song reports.
                        // Move large density arrays instead of cloning the tree.
                        if let Some(details) = report.details.take() {
                            row["report"] = details;
                        }
                        if let Some(gain) = &report.gain {
                            row["gain"] = json!(gain);
                        }
                    }
                    Status::Failed(error) => {
                        failed += 1;
                        row["status"] = "failed".into();
                        row["error"] = json!(error);
                    }
                }
                row
            })
            .collect::<Vec<_>>();
        let skipped = self.jobs.len() - completed - failed;
        let mut report = json!({
            "id":self.id,"ok":completed==self.jobs.len(),
            "completed":completed,"failed":failed,"skipped":skipped,
            "directory":self.directory.to_string_lossy(),
            "numbered":self.mode==Collision::Number, "preset":self.preset.is_some()
        });
        if let Some(goal) = self.target_lufs {
            report["target_lufs"] = goal.into();
        }
        report["results"] = Value::Array(results);
        report
    }
}

/// One-shot entry point for callers using the original desktop API.
/// New sessions retain their Queue to resume work from the same snapshot.
pub fn desktop(
    inputs: &[PathBuf],
    directory: &Path,
    stop: &AtomicBool,
    progress: impl Fn(usize),
) -> Result<Value> {
    let mut queue = Queue::new(inputs.to_vec(), directory.to_owned(), Collision::Keep, None)?;
    queue.run(
        None,
        stop,
        &AtomicBool::new(false),
        |p| progress(p.position),
        |_, job, target, preset| convert(job, target, preset, None, stop),
    )
}

pub fn process(
    inputs: &[PathBuf],
    directory: &Path,
    stop: &AtomicBool,
    convert: impl FnMut(usize, &Path, &Path) -> Result<Value>,
) -> Result<Value> {
    process_named(inputs, directory, false, stop, convert)
}

pub fn process_named(
    inputs: &[PathBuf],
    directory: &Path,
    numbered: bool,
    stop: &AtomicBool,
    mut convert: impl FnMut(usize, &Path, &Path) -> Result<Value>,
) -> Result<Value> {
    let mode = if numbered {
        Collision::Number
    } else {
        Collision::Cli
    };
    let mut q = Queue::new(inputs.to_vec(), directory.to_owned(), mode, None)?;
    q.run(
        None,
        stop,
        &AtomicBool::new(false),
        |_| {},
        |index, job, path, _| {
            Ok(Completion {
                details: Some(convert(index, &job.input, path)?),
                ..Default::default()
            })
        },
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn failures_duplicates_and_cancellation_are_counted() -> Result<()> {
        let items = ["a/one.wav", "b/ONE.mp3", "err", "two.wav", "three.wav"].map(PathBuf::from);
        let stop = &AtomicBool::new(false);
        let report = process(&items, Path::new("output"), stop, |i, _, p| {
            if i == 2 {
                anyhow::bail!("bad format");
            }
            if i == 3 {
                stop.store(true, Ordering::Relaxed);
            }
            assert_eq!(p.extension().unwrap(), "mdm");
            Ok(Value::Null)
        })?;
        assert_eq!(report["completed"], 2);
        assert_eq!(report["failed"], 2);
        assert_eq!(report["skipped"], 1);
        assert_eq!(report["results"][4]["status"], "pending");
        assert_eq!(report["results"][4]["input"], "three.wav");
        assert_eq!(report["ok"], false);
        Ok(())
    }
}
