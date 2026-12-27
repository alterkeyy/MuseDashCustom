//! Only JSON metadata and grouped notes cross the IPC boundary. Neither playback
//! nor timeline repaints round-trip through the engine.
use crate::{
    archive,
    capacity::{Capacity, Overflow},
    document::{extension, practice::Practice, Document},
    editor::{gestures, Edit, History, Impact},
    media,
    model::*,
};
use anyhow::{ensure, Context, Result};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
};

#[derive(Deserialize)]
#[serde(tag = "type", rename_all = "camelCase")]
pub enum Request {
    Practice {
        settings: Box<Settings>,
        spec: Practice,
        path: Option<PathBuf>,
        #[serde(default)]
        overwrite: bool,
    },
    PreviewAlignment {
        edit: crate::alignment::Alignment,
        settings: Box<Settings>,
    },
    PreviewRecording {
        take: crate::recording::Take,
        settings: Box<Settings>,
    },
    PreviewChart {
        choice: crate::variation::Choice,
        settings: Box<Settings>,
    },
    AcceptChart {
        ticket: u64,
    },
    Doctor,
    Loudness {
        settings: Box<Settings>,
    },
    ForgetRecovery,
    Open {
        path: Option<PathBuf>,
        member: Option<String>,
        #[serde(default)]
        options: media::Import,
    },
    Probe {
        path: PathBuf,
    },
    Check {
        path: PathBuf,
    },
    Pack {
        files: Vec<PathBuf>,
        path: PathBuf,
        title: String,
        color: String,
        overwrite: bool,
    },
    Copy {
        level: u8,
        a: u32,
        b: u32,
    },
    Tap {
        taps: Vec<f64>,
    },
    Edit {
        #[serde(default)]
        guard: bool,
        edit: Edit,
    },
    Cover {
        path: Option<PathBuf>,
        #[serde(default)]
        embedded: bool,
    },
    Guide {
        path: PathBuf,
        settings: Box<Settings>,
        level: u8,
        overwrite: bool,
    },

    Inspect {
        settings: Box<Settings>,
    },
    Write {
        path: PathBuf,
        settings: Box<Settings>,
        markers: Markers,
        overwrite: bool,
        #[serde(default)]
        recovery: bool,
    },
}

#[derive(Serialize)]
pub struct Timing {
    pub capacity: Capacity,
    pub grid: Option<Grid>,
}

/// A prompt can authorize one attempt on a single target in this session.
/// Neither a stale UI flag nor a confirmation for another path is sufficient.
#[derive(Default)]
struct OutputPrompt(Option<(PathBuf, archive::Stamp)>);

impl OutputPrompt {
    fn write(
        &mut self,
        path: &Path,
        confirmed: bool,
        save: impl FnOnce(archive::Publish) -> Result<Value>,
    ) -> Result<Value> {
        let pending = self.0.take();
        let mode = if confirmed {
            let (_, expected) = pending
                .filter(|(old, _)| old == path)
                .context("覆盖确认已失效，请重新选择文件")?;
            archive::Publish::Revision(expected)
        } else if let Some(revision) = archive::stamp(path)? {
            self.0 = Some((path.to_owned(), revision));
            return Ok(json!({"confirm_overwrite":true}));
        } else {
            archive::Publish::New
        };
        save(mode)
    }
}

struct StagedChart {
    ticket: u64,
    level: u8,
    chart: Chart,
    excerpt: (f64, f64),
}

#[derive(Default)]
pub struct Session {
    batch: crate::batch::Queue,
    // Only the latest proposal is retained. Never reuse its id after switching songs.
    sequence: u64,
    staged: Option<StagedChart>,
    prompt: OutputPrompt,
    document: Option<Document>,
    history: History,
    recovery: Option<(PathBuf, archive::Stamp)>,
}

fn png(bytes: &[u8]) -> Value {
    Value::String(format!("data:image/png;base64,{}", STANDARD.encode(bytes)))
}

/// The editor is single-writer. A note reply removes a logical index first
/// and then inserts the validated gesture at its final sorted index.
fn snapshot(doc: &Document, history: &History, impact: Impact) -> Result<Value> {
    let mut result = json!({"history":history.available(),"offset":doc.project.settings.offset});
    if matches!(
        impact,
        Impact::Protections
            | Impact::Rebuilt
            | Impact::AllCharts
            | Impact::Note { .. }
            | Impact::Level(_)
    ) {
        result["protected_ranges"] = serde_json::to_value(doc.project.visible_protections())?;
    }
    match impact {
        Impact::Protections => {}
        Impact::Note {
            level,
            remove,
            insert,
        } => {
            result["note"] = json!({"level":level,"remove":remove,"insert":insert});
        }
        Impact::Level(level) => {
            let chart = doc.project.charts.get(&level).context("无效难度")?;
            result["charts"][level.to_string()] = serde_json::to_value(gestures(chart)?)?;
        }
        Impact::Grids => result["grids"] = serde_json::to_value(&doc.project.grids)?,
        Impact::Draft => result["settings"] = serde_json::to_value(&doc.project.settings)?,
        Impact::AllCharts | Impact::Rebuilt => {
            result["sections"] = serde_json::to_value(crate::structure::analyze(
                &doc.project.events,
                &doc.project.settings,
                doc.duration,
            ))?;
            for (level, chart) in &doc.project.charts {
                result["charts"][level.to_string()] = serde_json::to_value(gestures(chart)?)?;
            }
            if matches!(impact, Impact::Rebuilt) {
                result["settings"] = serde_json::to_value(&doc.project.settings)?;
                result["grids"] = serde_json::to_value(&doc.project.grids)?;
            }
        }
    }
    Ok(result)
}

// Do not rely on an "applied" checkbox from a stale window. The document
// owns the committed generation and calibrated offset between requests.
fn verify_recipe(doc: &Document, settings: &Settings, allow_draft: bool) -> Result<()> {
    let original = &doc.project.settings;
    ensure!(original.offset == settings.offset, "校准值已更新，请重试");
    if allow_draft && settings.unapplied {
        return Ok(());
    }
    ensure!(
        !settings.unapplied
            && !original.unapplied
            && original.generation() == settings.generation(),
        "制谱设置有变动，请先在制谱页处理待应用的参数"
    );
    Ok(())
}

impl Session {
    pub fn convert_batch(
        &mut self,
        request: crate::batch::Action,
        stop: &AtomicBool,
        finish_current: &AtomicBool,
        progress: impl Fn(crate::batch::Progress),
    ) -> Result<Value> {
        self.staged = None;
        self.prompt = OutputPrompt::default();
        self.batch.execute(request, stop, finish_current, progress)
    }

    /// Read-only, draft-aware query. A failed query must never dirty the document.
    pub fn timing(&self, settings: &Settings, level: u8) -> Result<Timing> {
        ensure!((1..=3).contains(&level), "无效难度");
        let doc = self.document.as_ref().context("请先打开歌曲")?;
        let capacity = doc.capacity(settings)?;
        let end = if settings.end == 0. {
            doc.duration
        } else {
            settings.end
        };
        let grid =
            (settings.variable && settings.pulse == 0).then(|| doc.grid(settings, level, end));
        Ok(Timing { capacity, grid })
    }

    pub fn audio(&self, preview: Option<Settings>, stop: &AtomicBool) -> Result<Vec<u8>> {
        let doc = self.document.as_ref().context("请先打开歌曲")?;
        if let Some(cfg) = preview {
            let dir = tempfile::tempdir_in(doc.temp.path())?;
            let path = dir.path().join("preview.ogg");
            media::render(
                doc.temp.path(),
                &path,
                &cfg,
                doc.duration,
                media::Render::Preview,
                stop,
            )?;
            return Ok(fs::read(path)?);
        }
        Ok(fs::read(doc.music())?)
    }

    pub fn practice_audio(
        &self,
        spec: Practice,
        settings: &Settings,
        stop: &AtomicBool,
    ) -> Result<Vec<u8>> {
        let doc = self.document.as_ref().context("请先打开歌曲")?;
        verify_recipe(doc, settings, false)?;
        spec.prepare(doc, settings, stop)?.audition(stop)
    }

    pub fn trial_audio(&self, ticket: u64, alternate: bool, stop: &AtomicBool) -> Result<Vec<u8>> {
        let plan = self
            .staged
            .as_ref()
            .filter(|s| s.ticket == ticket)
            .context("试编已过期，请重新预览")?;
        let doc = self.document.as_ref().context("请先打开歌曲")?;
        let chart = if alternate {
            &plan.chart
        } else {
            doc.project.charts.get(&plan.level).context("难度不存在")?
        };
        doc.audition(chart, plan.excerpt, stop)
    }

    fn stage(&mut self, level: u8, plan: crate::variation::Plan) -> Result<Value> {
        let mut report = plan.report;
        report["ticket"] = Value::Null;
        if plan.changed {
            let ticket = self
                .sequence
                .checked_add(1)
                .context("预览已过期，请重新打开工作室")?;
            self.sequence = ticket;
            self.staged = Some(StagedChart {
                ticket,
                level,
                chart: plan.chart,
                excerpt: plan.excerpt,
            });
            report["ticket"] = ticket.into();
        }
        Ok(report)
    }

    pub fn run(&mut self, request: Request, stop: &AtomicBool) -> Result<Value> {
        media::checkpoint(stop)?;
        if !matches!(&request, Request::AcceptChart { .. }) {
            self.staged = None;
        }
        // A new request invalidates an abandoned prompt. Read-only background
        // timing queries use timing() directly and do not consume consent.
        if !matches!(
            &request,
            Request::Write {
                overwrite: true,
                recovery: false,
                ..
            } | Request::Practice {
                path: Some(_),
                overwrite: true,
                ..
            } | Request::Guide {
                overwrite: true,
                ..
            } | Request::Pack {
                overwrite: true,
                ..
            }
        ) {
            self.prompt = OutputPrompt::default();
        }
        let active = self.document.as_mut().context("请先打开歌曲");
        match request {
            Request::Practice {
                spec,
                settings,
                path,
                overwrite,
            } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                let plan = spec.prepare(doc, &settings, stop)?;
                if let Some(file) = path {
                    ensure!(extension(&file) == "mdm", "练习谱请导出为 MDM");
                    self.prompt
                        .write(&file, overwrite, |mode| plan.write(&file, mode, stop))
                } else {
                    ensure!(!overwrite, "预览不支持覆盖");
                    Ok(plan.summary)
                }
            }
            Request::PreviewAlignment { edit, settings } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                let plan = edit.preview(doc, &settings, stop)?;
                self.stage(edit.level, plan)
            }
            Request::PreviewRecording { take, settings } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                let level = take.level;
                let plan = take.preview(doc, &settings, stop)?;
                self.stage(level, plan)
            }
            Request::PreviewChart { choice, settings } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                let plan = choice.preview(doc, stop)?;
                self.stage(choice.level, plan)
            }
            Request::AcceptChart { ticket } => {
                let doc = active?;
                ensure!(
                    self.staged.as_ref().is_some_and(|s| s.ticket == ticket),
                    "试编结果已过期，请重新预览"
                );
                media::checkpoint(stop)?;
                let plan = self.staged.take().context("没有待应用的试编")?;
                let impact = self.history.accept_chart(doc, plan.level, plan.chart)?;
                snapshot(doc, &self.history, impact)
            }
            Request::ForgetRecovery => {
                self.recovery = None;
                Ok(Value::Null)
            }
            Request::Loudness { settings } => {
                use media::loudness::{measure, CEILING, TARGETS};
                let doc = active?;
                let input = measure(&doc.music(), &settings, doc.duration, stop)?;
                let choices = TARGETS
                    .into_iter()
                    .map(|target| input.suggest(target.into()))
                    .collect::<Result<Vec<_>>>()?;
                Ok(json!({"input":input,"choices":choices,"ceiling":CEILING}))
            }
            Request::Doctor => Ok(serde_json::to_value(crate::diagnostics::diagnose(stop)?)?),
            Request::Open {
                path,
                member,
                options,
            } => {
                let mut doc = Document::open(path.as_deref(), member.as_deref(), &options, stop)?;
                let history = History::default();
                let mut view = snapshot(&doc, &history, Impact::Rebuilt)?;
                if path
                    .as_deref()
                    .is_some_and(|p| matches!(extension(p).as_str(), "mdm" | "mdp"))
                {
                    view["album_levels"] = json!(doc.project.settings.levels);
                }
                // Present the saved draft, but make undo and future saves start
                // from the exact recipe that was active when it was written.
                if doc.project.applied_generation.is_some() {
                    doc.project.restore_generation()?;
                    view["applied"] = serde_json::to_value(&doc.project.settings)?;
                }
                view["source"] = json!(doc
                    .source
                    .as_deref()
                    .and_then(|p| p.file_name())
                    .map(|s| s.to_string_lossy()));
                view["markers"] = json!(doc.project.markers);
                view["duration"] = json!(doc.duration);
                view["wave"] = json!(doc.waveform);
                view["cover"] = png(&doc.cover);
                view["attached"] = json!(doc.tags.cover.is_some());
                view["events"] = json!(doc.project.events.len());
                media::checkpoint(stop)?;
                self.document = Some(doc);
                self.history = history;
                self.recovery = None;
                Ok(view)
            }
            Request::Probe { path } => match extension(&path).as_str() {
                "mdp" => archive::pack_index(&mut archive::open(&path, true)?),
                "mdm" | "mdc" => Ok(json!({})),
                _ => Ok(serde_json::to_value(media::probe(&path, stop)?)?),
            },
            Request::Check { path } => crate::verification::inspect(&path, true, stop),
            Request::Pack {
                files,
                path,
                title,
                color,
                overwrite,
            } => self.prompt.write(&path, overwrite, |mode| {
                archive::pack(&files, &path, &title, &color, mode, stop)
            }),
            Request::Copy { level, a, b } => {
                self.history.copy(active?, level, a, b)?;
                Ok(Value::Null)
            }
            Request::Tap { taps } => Ok(json!(crate::phrase::tap_tempo(&taps)?)),
            Request::Edit { edit, guard } => {
                let doc = active?;
                let impact = self.history.apply_mode(doc, edit, stop, guard)?;
                snapshot(doc, &self.history, impact)
            }
            Request::Cover { path, embedded } => {
                let doc = active?;
                let cover = if let Some(path) = path {
                    media::picture(&path)?
                } else if embedded {
                    let src = doc.source.as_deref().context("当前曲目没有原始媒体")?;
                    media::extract_cover(
                        src,
                        doc.tags.cover.context("未找到内嵌封面")?,
                        doc.temp.path(),
                        stop,
                    )?
                } else {
                    media::art(&doc.waveform)?
                };
                doc.cover = cover;
                Ok(png(&doc.cover))
            }
            Request::Guide {
                path,
                settings,
                level,
                overwrite,
            } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                self.prompt.write(&path, overwrite, |mode| {
                    doc.guide(&path, &settings, level, mode, stop)
                })
            }
            Request::Inspect { settings } => {
                let doc = active?;
                verify_recipe(doc, &settings, false)?;
                match doc.review(&settings) {
                    Ok(report) => Ok(report),
                    Err(error) => match error.downcast::<Overflow>() {
                        Ok(overflow) => Ok(json!({"overflow":overflow.capacity})),
                        Err(error) => Err(error),
                    },
                }
            }
            Request::Write {
                path,
                settings,
                markers,
                overwrite,
                recovery,
            } => {
                let doc = active?;
                verify_recipe(doc, &settings, extension(&path) == "mdc")?;
                let save = |mode| {
                    // Keep the applied controls as the undo baseline even if the
                    // user saves a draft with unapplied generation settings.
                    let original = std::mem::replace(&mut doc.project.settings, *settings);
                    doc.project.applied_generation = (doc.project.settings.unapplied
                        && !original.unapplied)
                        .then(|| original.generation());
                    let annotations = std::mem::replace(&mut doc.project.markers, markers);
                    let result = doc.write(&path, mode, stop);
                    doc.project.settings = original;
                    doc.project.applied_generation = None;
                    doc.project.markers = annotations;
                    result
                };
                if !recovery {
                    if let Some((managed, _)) = &self.recovery {
                        let same = managed == &path
                            || matches!(
                                (fs::canonicalize(managed),fs::canonicalize(&path)),
                                (Ok(a),Ok(b)) if a==b
                            );
                        ensure!(!same, "请另选文件，避免覆盖当前恢复副本");
                    }
                    return self.prompt.write(&path, overwrite, save);
                }
                ensure!(extension(&path) == "mdc", "恢复副本必须是工程文件");
                let mode = if overwrite {
                    let (_, last) = self
                        .recovery
                        .as_ref()
                        .filter(|(old, _)| old == &path)
                        .context("恢复文件与当前工程不匹配")?;
                    archive::Publish::Revision(last.clone())
                } else {
                    archive::Publish::New
                };
                let result = save(mode)?;
                let revision = archive::stamp(&path)?.context("恢复文件已被移除")?;
                self.recovery = Some((path, revision));
                Ok(result)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn desktop_overwrite_requires_the_same_target_and_revision() -> Result<()> {
        let mut session = Session::default();
        let stop = &AtomicBool::new(false);
        let opened = session.run(
            Request::Open {
                path: None,
                member: None,
                options: Default::default(),
            },
            stop,
        )?;
        let temp = tempfile::tempdir()?;
        let file = temp.path().join("chosen.mdc");
        let other = temp.path().join("other.mdc");
        fs::write(&file, b"original")?;
        fs::write(&other, b"unrelated")?;
        let save = |s: &mut Session, path: &PathBuf, overwrite: bool| {
            let request = json!({"type":"write","path":path,"overwrite":overwrite,
                "settings":opened["settings"],"markers":opened["markers"]});
            s.run(serde_json::from_value(request).unwrap(), stop)
        };
        let _ = save(&mut session, &file, false);
        fs::write(&file, b"external edit while dialog open")?;
        assert!(save(&mut session, &file, true).is_err());
        assert_eq!(fs::read(&file)?, b"external edit while dialog open");
        assert_eq!(save(&mut session, &file, false)?["confirm_overwrite"], true);
        assert!(save(&mut session, &other, true).is_err());
        assert_eq!(fs::read(&other)?, b"unrelated");
        assert!(save(&mut session, &file, true).is_err());
        assert_eq!(save(&mut session, &file, false)?["confirm_overwrite"], true);
        session.run(Request::Tap { taps: vec![0.] }, stop)?;
        assert!(save(&mut session, &file, true).is_err());
        assert_eq!(save(&mut session, &file, false)?["confirm_overwrite"], true);
        assert_eq!(save(&mut session, &file, true)?["ok"], true);
        assert!(save(&mut session, &file, true).is_err());
        Ok(())
    }
    #[test]
    fn inspection_reports_overflow_without_a_prior_background_query() -> Result<()> {
        let stop = &AtomicBool::new(false);
        let mut session = Session::default();
        session.run(
            Request::Open {
                path: None,
                member: None,
                options: Default::default(),
            },
            stop,
        )?;
        let doc = session.document.as_mut().unwrap();
        doc.duration = 1020.;
        doc.project.settings.bpm = 240.;
        let settings = Box::new(doc.project.settings.clone());
        doc.project
            .charts
            .get_mut(&3)
            .unwrap()
            .push(Note::new(999., 11, "01"));
        let report = session.run(Request::Inspect { settings }, stop)?;
        assert_eq!(report["overflow"]["suggested_end"], 998.997);
        assert_eq!(report["overflow"]["levels"]["3"]["first_overflow"], 999.);
        assert_eq!(session.document.as_ref().unwrap().project.settings.end, 0.);
        Ok(())
    }

    #[test]
    fn disabling_recovery_revokes_writes_and_reserved_paths() -> Result<()> {
        let mut session = Session::default();
        let stop = &AtomicBool::new(false);
        let mut run = |value| session.run(serde_json::from_value(value)?, stop);
        let doc = run(json!({"type":"open","path":null}))?;
        let dir = tempfile::tempdir()?;
        let file = dir.path().join("private.mdc");
        let mut write = json!({"type":"write","recovery":true,"overwrite":false,"path":file,
             "settings":doc["settings"],"markers":doc["markers"]});
        run(write.clone())?;
        let original = fs::read(&file)?;
        let mut manual = write.clone();
        manual["recovery"] = false.into();
        assert!(run(manual.clone()).is_err());
        let child = dir.path().join("sub");
        fs::create_dir(&child)?;
        manual["path"] = json!(child.join("../private.mdc"));
        assert!(run(manual.clone()).is_err());
        run(json!({"type":"forgetRecovery"}))?;
        write["overwrite"] = true.into();
        write["settings"]["title"] = "unexpected".into();
        assert!(run(write).is_err());
        assert_eq!(run(manual)?["confirm_overwrite"], true);
        assert_eq!(fs::read(&file)?, original);
        Ok(())
    }

    #[test]
    fn failed_open_or_change_preserves_current_document_and_history() -> Result<()> {
        let mut session = Session::default();
        let stop = &AtomicBool::new(false);
        let req = |s: &mut Session, v: Value| s.run(serde_json::from_value(v).unwrap(), stop);
        let opened = req(&mut session, json!({"type":"open","path":null}))?;
        let tmp = tempfile::tempdir()?;
        let recovery = tmp.path().join("recovery.mdc");
        let mut save = json!({"type":"write","recovery":true,"overwrite":true,"path":recovery,"settings":opened["settings"],"markers":opened["markers"]});
        assert!(req(&mut session, save.clone()).is_err());
        save["overwrite"] = false.into();
        req(&mut session, save.clone())?;
        save["settings"]["title"] = "新版".into();
        save["overwrite"] = true.into();
        req(&mut session, save.clone())?;
        fs::write(&recovery, b"external")?;
        assert!(req(&mut session, save).is_err());
        assert_eq!(fs::read(&recovery)?, b"external");
        let mut draft: Settings = serde_json::from_value(opened["settings"].clone())?;
        draft.variable = true;
        draft.start = 1.;
        draft.levels = vec![2];
        let timing = session.timing(&draft, 2)?;
        assert_eq!(timing.grid.unwrap().origin, 1.);
        assert_eq!(timing.capacity.levels.len(), 1);
        assert!(timing.capacity.levels[&2].last_bar.unwrap() > 1);
        assert!(!timing.capacity.overflowed());
        assert!(session.timing(&draft, 4).is_err());
        assert_eq!(session.history.available(), [false, false]);
        assert_eq!(
            session.document.as_ref().unwrap().project.settings.start,
            0.
        );
        let original = &opened["charts"]["3"];
        let count = original.as_array().unwrap().len();
        let edited = req(
            &mut session,
            json!({"type":"edit","edit":{"op":"note","level":3,"index":0}}),
        )?;
        assert!(edited.get("charts").is_none());
        assert_eq!(edited["note"], json!({"level":3,"remove":0,"insert":null}));
        assert!(edited.to_string().len() < 128);
        assert!(req(&mut session, json!({"type":"open","path":"missing.mdc"})).is_err());
        assert!(req(
            &mut session,
            json!({"type":"edit","edit":{"op":"note","level":3,"index":99999}})
        )
        .is_err());
        let undo = req(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
        assert!(undo.get("charts").is_none());
        assert_eq!(
            undo["note"],
            json!({"level":3,"remove":null,"insert":{"index":0,"value":original[0]}})
        );
        assert_eq!(
            serde_json::to_value(gestures(
                &session.document.as_ref().unwrap().project.charts[&3]
            )?)?,
            *original
        );
        let redo = req(&mut session, json!({"type":"edit","edit":{"op":"redo"}}))?;
        assert_eq!(redo["note"], edited["note"]);
        let shifted = req(
            &mut session,
            json!({"type":"edit","edit":{"op":"shift","offset":30}}),
        )?;
        assert_eq!(shifted["offset"], 30);
        let start = original[1][0].as_f64().unwrap();
        assert_eq!(shifted["charts"].as_object().unwrap().len(), 3);
        assert_eq!(shifted["charts"]["3"][0][0], start + 0.03);
        assert_eq!(shifted["charts"]["3"].as_array().unwrap().len(), count - 1);
        let restored = req(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
        assert_eq!(restored["offset"], 0);
        assert!((restored["charts"]["3"][0][0].as_f64().unwrap() - start).abs() < 1e-9);
        let mut settings = opened["settings"].clone();
        settings["density"] = json!(50);
        let rebuilt = req(
            &mut session,
            json!({"type":"edit","edit":{"op":"regenerate","settings":settings}}),
        )?;
        assert_ne!(rebuilt["charts"], restored["charts"]);
        assert_eq!(rebuilt["charts"].as_object().unwrap().len(), 3);
        let undo = req(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
        assert_eq!(undo["settings"]["density"], 100);
        assert_eq!(undo["charts"], restored["charts"]);
        let grid = req(
            &mut session,
            json!({"type":"edit","edit":{"op":"grid","level":1,"grid":{"bpm":120,"origin":0,"changes":[[3,111]]}}}),
        )?;
        assert!(grid.get("charts").is_none());
        assert_eq!(grid["grids"]["1"]["changes"][0][1], 111);
        let undone = req(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
        assert_eq!(undone["grids"], json!({}));
        let span = req(
            &mut session,
            json!({"type":"edit","edit":{"op":"region","level":2,"a":0,"b":2000,"mirror":true}}),
        )?;
        assert_eq!(span["charts"].as_object().unwrap().len(), 1);
        assert!(span["charts"]["2"].is_array());
        assert_eq!(&session.audio(None, stop)?[0..4], b"OggS");
        Ok(())
    }
}
