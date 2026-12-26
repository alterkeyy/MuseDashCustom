//! Draft parameters are not the generation baseline of a hand-edited chart.
use anyhow::Result;
use serde_json::{json, Value};
use std::{path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{document::Document, session::Session};

fn send(session: &mut Session, request: Value) -> Result<Value> {
    session.run(serde_json::from_value(request)?, &AtomicBool::new(false))
}

fn open(session: &mut Session, path: Option<&Path>) -> Result<Value> {
    send(session, json!({"type":"open","path":path}))
}

#[test]
fn saved_drafts_retain_the_committed_recipe_and_manual_changes() -> Result<()> {
    let mut session = Session::default();
    let mut recipe = open(&mut session, None)?["settings"].clone();
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("草稿.mdc");
    let recovery = directory.path().join("副本.mdc");
    send(
        &mut session,
        json!({"type":"edit","edit":{"op":"note","index":3,"level":3}}),
    )?;
    let moved = send(
        &mut session,
        json!({"type":"edit","edit":{"op":"shift","offset":33}}),
    )?;
    recipe["density"] = 65.into();
    recipe["style"] = "bass".into();
    recipe["bpm"] = 150.into();
    recipe["features"] = json!(["gears"]);
    recipe["title"] = "改过标题".into();
    recipe["start"] = 0.5.into();
    recipe["offset"] = 33.into();
    recipe["unapplied"] = true.into();
    let save = |s: &mut Session, file: &Path, backup: bool| {
        send(
            s,
            json!({"type":"write","path":file,"settings":recipe,"markers":{},
            "recovery":backup,"overwrite":false}),
        )
    };
    save(&mut session, &path, false)?;
    let view = open(&mut session, Some(&path))?;
    assert_eq!(view["settings"]["unapplied"], true);
    assert_eq!(view["settings"]["density"], 65);
    assert_eq!(view["charts"], moved["charts"]);
    let baseline = &view["applied"];
    assert_eq!(baseline["density"], 100);
    assert_eq!(baseline["bpm"], 120.);
    assert_eq!(baseline["style"], "phrases");
    assert_eq!(baseline["offset"], 33);
    assert_eq!(baseline["title"], "改过标题");
    assert_eq!(baseline["start"], 0.5);
    assert_eq!(baseline["unapplied"], false);
    assert!(send(&mut session, json!({"type":"inspect","settings":recipe})).is_err());
    let mut stale = recipe.clone();
    stale["unapplied"] = false.into();
    assert!(send(&mut session, json!({"type":"inspect","settings":stale})).is_err());
    let mut invalid = Document::open(
        Some(&path),
        None,
        &Default::default(),
        &AtomicBool::new(false),
    )?;
    let bad = directory.path().join("invalid.mdc");
    invalid.project.settings.unapplied = false;
    assert!(invalid.write(&bad, false, &AtomicBool::new(false)).is_err());
    invalid.project.settings.unapplied = true;
    let mut cfg = invalid.project.settings.clone();
    cfg.density = 181;
    invalid.project.applied_generation = Some(cfg.generation());
    assert!(invalid.write(&bad, false, &AtomicBool::new(false)).is_err());
    assert!(invalid.project.restore_generation().is_err());
    assert_eq!(invalid.project.settings.density, 65);
    assert!(!bad.exists());
    assert!(send(&mut session, json!({"type":"inspect","settings":baseline})).is_ok());
    save(&mut session, &recovery, true)?;
    let second = open(&mut session, Some(&recovery))?;
    assert_eq!(&second["applied"], baseline);
    let rebuilt = send(
        &mut session,
        json!({"type":"edit","edit":{"op":"regenerate","settings":recipe}}),
    )?;
    assert_eq!(rebuilt["settings"]["density"], 65);
    assert_ne!(rebuilt["charts"], moved["charts"]);
    let undo = send(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
    assert_eq!(undo["charts"], moved["charts"]);
    assert_eq!(&undo["settings"], baseline);
    let redo = send(&mut session, json!({"type":"edit","edit":{"op":"redo"}}))?;
    assert_eq!(redo["charts"], rebuilt["charts"]);
    Ok(())
}

#[test]
fn legacy_draft_requires_a_choice_and_cannot_invent_a_baseline() -> Result<()> {
    let directory = tempfile::tempdir()?;
    let file = directory.path().join("old.mdc");
    let stop = &AtomicBool::new(false);
    let mut old = Document::open(None, None, &Default::default(), stop)?;
    old.project.settings.unapplied = true;
    old.project.settings.density = 48;
    old.write(&file, false, stop)?;
    let mut session = Session::default();
    let view = open(&mut session, Some(&file))?;
    assert!(view["applied"].is_null());
    let mut settings = view["settings"].clone();
    settings["unapplied"] = false.into();
    assert!(send(&mut session, json!({"type":"inspect","settings":settings})).is_err());
    let kept = send(
        &mut session,
        json!({"type":"edit","edit":{"op":"keepChart"}}),
    )?;
    assert_eq!(kept["settings"]["unapplied"], false);
    assert_eq!(kept["settings"]["density"], 48);
    assert!(send(
        &mut session,
        json!({"type":"edit","edit":{"op":"keepChart"}})
    )
    .is_err());
    let undo = send(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
    assert_eq!(undo["settings"]["unapplied"], true);
    let redo = send(&mut session, json!({"type":"edit","edit":{"op":"redo"}}))?;
    assert_eq!(redo["settings"]["unapplied"], false);
    assert!(send(&mut session, json!({"type":"inspect","settings":settings})).is_ok());
    let generate = |mode: &str| {
        Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg("generate")
            .arg(&file)
            .args(["--draft", mode, "--dry-run", "--json"])
            .output()
    };
    assert!(!generate("restore")?.status.success());
    let kept = generate("keep")?;
    let applied = generate("apply")?;
    assert!(kept.status.success() && applied.status.success());
    let count = |output: &[u8]| -> Result<Value> {
        Ok(serde_json::from_slice::<Value>(output)?["charts"]["3"]["objects"].clone())
    };
    assert_eq!(
        count(&kept.stdout)?,
        view["charts"]["3"].as_array().unwrap().len()
    );
    assert_ne!(count(&kept.stdout)?, count(&applied.stdout)?);
    Ok(())
}
