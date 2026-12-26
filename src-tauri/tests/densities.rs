//! Independent density is optional. Legacy readers must still find only
//! familiar keys under project.json.settings and read all three charts.
use anyhow::Result;
use serde_json::{json, Value};
use std::{path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{archive, session::Session};

fn send(session: &mut Session, payload: Value) -> Result<Value> {
    session.run(serde_json::from_value(payload)?, &AtomicBool::new(false))
}

fn read(path: &Path) -> Result<Value> {
    let mut file = archive::open(path, false)?;
    Ok(serde_json::from_slice(&archive::bytes(
        &mut file,
        "project.json",
    )?)?)
}

#[test]
fn independent_controls_only_affect_their_own_level_and_survive_undo_and_drafts() -> Result<()> {
    let mut session = Session::default();
    let view = send(&mut session, json!({"type":"open","path":null}))?;
    let mut cfg = view["settings"].clone();
    let rebuild = |s: &mut Session, recipe: &Value| {
        send(
            s,
            json!({"type":"edit","edit":{"op":"regenerate","settings":recipe}}),
        )
    };
    cfg["level_density"] = json!([60, 100, 160]);
    let edited = rebuild(&mut session, &cfg)?;
    assert_eq!(edited["settings"]["level_density"], cfg["level_density"]);
    assert_ne!(edited["charts"]["1"], view["charts"]["1"]);
    assert_eq!(edited["charts"]["2"], view["charts"]["2"]);
    assert_ne!(edited["charts"]["3"], view["charts"]["3"]);
    for values in [
        json!([20, 40, 150]),
        json!([40, 100, 181]),
        json!([55, 100]),
        json!([80, -1, 90]),
    ] {
        let mut invalid = cfg.clone();
        invalid["level_density"] = values;
        assert!(rebuild(&mut session, &invalid).is_err());
    }
    let undo = send(&mut session, json!({"type":"edit","edit":{"op":"undo"}}))?;
    assert!(undo["settings"].get("level_density").is_none());
    assert_eq!(undo["charts"], view["charts"]);
    let redo = send(&mut session, json!({"type":"edit","edit":{"op":"redo"}}))?;
    assert_eq!(redo["settings"], edited["settings"]);
    assert_eq!(redo["charts"], edited["charts"]);
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("mix.mdc");
    cfg["unapplied"] = true.into();
    cfg["level_density"] = json!([90, 120, 140]);
    send(
        &mut session,
        json!({"type":"write","path":path,"settings":cfg,"markers":{},"overwrite":false}),
    )?;
    let project = read(&path)?;
    assert_eq!(project["level_density"], cfg["level_density"]);
    assert!(project["settings"].get("level_density").is_none());
    assert_eq!(
        project["applied_generation"]["level_density"],
        json!([60, 100, 160])
    );
    let reopened = send(&mut session, json!({"type":"open","path":path}))?;
    assert_eq!(reopened["settings"], cfg);
    assert_eq!(reopened["applied"], edited["settings"]);
    assert_eq!(reopened["charts"], edited["charts"]);
    Ok(())
}

#[test]
fn cli_respects_per_level_choices_and_can_return_to_uniform_density() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let cli = env!("CARGO_BIN_EXE_mdc");
    let source = dir.path().join("initial.mdc");
    let levels = dir.path().join("custom.mdc");
    let uniform = dir.path().join("all.mdc");
    let demo = Command::new(cli)
        .args(["demo", "-o"])
        .arg(&source)
        .output()?;
    assert!(demo.status.success());
    let run = |src: &Path, dst: &Path, options: &[&str]| {
        Command::new(cli)
            .arg("generate")
            .arg(src)
            .args(options)
            .arg("-o")
            .arg(dst)
            .output()
    };
    let output = run(&source, &levels, &["--level-density", "60", "100", "160"])?;
    assert!(
        output.status.success(),
        "{}",
        String::from_utf8_lossy(&output.stderr)
    );
    let custom = read(&levels)?;
    assert_eq!(custom["level_density"], json!([60, 100, 160]));
    let old = read(&source)?;
    assert_eq!(custom["settings"], old["settings"]);
    assert_eq!(custom["charts"]["2"], old["charts"]["2"]);
    assert_ne!(custom["charts"]["3"], old["charts"]["3"]);
    assert!(!run(
        &levels,
        &uniform,
        &["--density", "80", "--level-density", "40", "90", "150"]
    )?
    .status
    .success());
    assert!(!uniform.exists());
    assert!(run(&levels, &uniform, &["--density", "100"])?
        .status
        .success());
    assert_eq!(read(&uniform)?, old);
    Ok(())
}
