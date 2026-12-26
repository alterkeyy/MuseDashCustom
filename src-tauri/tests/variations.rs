//! The user reviews a non-destructive trial and may apply it once.
use anyhow::Result;
use serde_json::{json, Value};
use std::sync::atomic::AtomicBool;
use studio::session::Session;

fn send(s: &mut Session, v: Value) -> Result<Value> {
    s.run(serde_json::from_value(v)?, &AtomicBool::new(false))
}
fn preview(settings: &Value) -> Value {
    json!({"type":"previewChart","settings":settings,
        "choice":{"level":3,"target":{"kind":"region","a":3000,"b":10000},
        "density":60,"style":"alternate","features":[]}})
}
fn apply(s: &mut Session, ticket: &Value) -> Result<Value> {
    send(s, json!({"type":"acceptChart","ticket":ticket}))
}
fn edit(s: &mut Session, event: Value) -> Result<Value> {
    send(s, json!({"type":"edit","edit":event}))
}
fn unchanged(values: &Value) -> Vec<Value> {
    values
        .as_array()
        .unwrap()
        .iter()
        .filter(|n| {
            let head = n[0].as_f64().unwrap();
            !(3.0..10.0).contains(&head) || (4.0..5.4).contains(&head)
        })
        .cloned()
        .collect()
}

#[test]
fn partial_trial_preserves_everything_outside_and_protected_then_undoes_in_one_step() -> Result<()>
{
    let mut s = Session::default();
    let source = send(&mut s, json!({"type":"open","path":null}))?;
    edit(&mut s, json!({"op":"protect","level":3,"a":4200,"b":4500}))?;
    let settings = &source["settings"];
    let trial = send(&mut s, preview(settings))?;
    assert!(trial["ticket"].is_number());
    assert_eq!(trial["level"], 3);
    assert_eq!(trial["area"], json!([3.0, 10.0]));
    assert_eq!(trial["before"]["holds"], 1);
    assert_eq!(trial["after"]["holds"], 1);
    assert_ne!(trial["sample"]["before"], trial["sample"]["after"]);
    let diff = &trial["delta"];
    let added = diff["added"].as_u64().unwrap();
    let removed = diff["removed"].as_u64().unwrap();
    assert!(added + removed + diff["modified"].as_u64().unwrap() > 0);
    assert_eq!(
        trial["before"]["groups"].as_u64().unwrap() + added,
        trial["after"]["groups"].as_u64().unwrap() + removed
    );
    // A read-only background measurement must not consume the preview.
    s.timing(&serde_json::from_value(settings.clone())?, 3)?;
    let result = apply(&mut s, &trial["ticket"])?;
    assert_eq!(result["charts"].as_object().unwrap().len(), 1);
    assert!(result.get("settings").is_none());
    let old = &source["charts"]["3"];
    let new = &result["charts"]["3"];
    assert_ne!(new, old);
    assert_eq!(unchanged(old), unchanged(new));
    assert!(apply(&mut s, &trial["ticket"]).is_err());
    let undo = edit(&mut s, json!({"op":"undo"}))?;
    assert_eq!(undo["charts"]["3"], *old);
    let redo = edit(&mut s, json!({"op":"redo"}))?;
    assert_eq!(redo["charts"]["3"], *new);
    let directory = tempfile::tempdir()?;
    let path = directory.path().join("selected.mdc");
    send(
        &mut s,
        json!({"type":"write","path":path,"settings":settings,"markers":{},"overwrite":false}),
    )?;
    let reopened = send(&mut s, json!({"type":"open","path":path}))?;
    assert_eq!(reopened["settings"], *settings);
    assert_eq!(reopened["charts"]["3"], *new);
    for level in ["1", "2"] {
        assert_eq!(reopened["charts"][level], source["charts"][level]);
    }
    assert_eq!(reopened["protected_ranges"]["3"], json!([[4200, 4500]]));
    Ok(())
}

#[test]
fn stale_previews_and_failed_choices_never_replace_the_current_editor_state() -> Result<()> {
    let mut s = Session::default();
    let source = send(&mut s, json!({"type":"open","path":null}))?;
    let request = preview(&source["settings"]);
    let trial = send(&mut s, request.clone())?;
    let mut level = request.clone();
    level["choice"]["target"] = json!({"kind":"level"});
    let latest = send(&mut s, level)?;
    assert_ne!(trial["ticket"], latest["ticket"]);
    assert!(apply(&mut s, &trial["ticket"]).is_err());
    let result = apply(&mut s, &latest["ticket"])?;
    assert_ne!(result["charts"]["3"], source["charts"]["3"]);
    edit(&mut s, json!({"op":"undo"}))?;
    let pending = send(&mut s, request.clone())?;
    edit(&mut s, json!({"op":"note","level":2,"index":1}))?;
    assert!(apply(&mut s, &pending["ticket"]).is_err());
    edit(&mut s, json!({"op":"undo"}))?;
    let mut invalid = request.clone();
    invalid["choice"]["target"] = json!({"kind":"region","a":6000,"b":6100});
    assert!(send(&mut s, invalid).is_err());
    let mut invalid = request.clone();
    invalid["settings"]["unapplied"] = true.into();
    assert!(send(&mut s, invalid).is_err());
    let trial = send(&mut s, request.clone())?;
    let again = send(&mut s, json!({"type":"open","path":null}))?;
    assert_eq!(again["charts"], source["charts"]);
    assert!(apply(&mut s, &trial["ticket"]).is_err());
    let identical = send(
        &mut s,
        json!({"type":"previewChart","settings":source["settings"],"choice":{"level":2,"target":{"kind":"level"}}}),
    )?;
    assert!(identical["ticket"].is_null());
    assert!(edit(&mut s, json!({"op":"undo"})).is_err());
    edit(&mut s, json!({"op":"protect","level":3,"a":3000,"b":10000}))?;
    assert!(send(&mut s, request).is_err());
    Ok(())
}

#[test]
fn cli_preview_is_read_only_and_matches_the_applied_project() -> Result<()> {
    use std::{fs, process::Command};
    use studio::document::Document;
    let stop = &AtomicBool::new(false);
    let directory = tempfile::tempdir()?;
    let src = directory.path().join("source.mdc");
    let out = directory.path().join("variation.mdc");
    let original = Document::open(None, None, &Default::default(), stop)?;
    original.write(&src, false, stop)?;
    let bytes = fs::read(&src)?;
    let task = || {
        let mut command = Command::new(env!("CARGO_BIN_EXE_mdc"));
        command.arg("vary").arg(&src).args([
            "--level",
            "3",
            "--range",
            "0:03",
            "0:10",
            "--density",
            "60",
            "--style",
            "alternate",
            "--features",
            "none",
            "--json",
        ]);
        command
    };
    let trial = task().arg("--dry-run").output()?;
    assert!(
        trial.status.success(),
        "{}",
        String::from_utf8_lossy(&trial.stderr)
    );
    assert_eq!(fs::read_dir(directory.path())?.count(), 1);
    let preview: Value = serde_json::from_slice(&trial.stdout)?;
    assert_eq!(preview["changed"], true);
    assert_eq!(preview["saved"], false);
    let result = task().arg("-o").arg(&out).output()?;
    assert!(result.status.success());
    let report: Value = serde_json::from_slice(&result.stdout)?;
    assert_eq!(report["saved"], true);
    for k in ["sample", "before", "after", "delta", "area"] {
        assert_eq!(report[k], preview[k]);
    }
    let changed = Document::open(Some(&out), None, &Default::default(), stop)?;
    assert_eq!(changed.project.settings, original.project.settings);
    for level in [1, 2] {
        assert_eq!(
            changed.project.charts[&level],
            original.project.charts[&level]
        );
    }
    assert_ne!(changed.project.charts[&3], original.project.charts[&3]);
    assert!(!task().arg("-o").arg(&out).output()?.status.success());
    assert_eq!(fs::read(src)?, bytes);
    Ok(())
}

#[test]
fn comparison_audio_uses_one_review_window_and_does_not_consume_acceptance() -> Result<()> {
    let stop = &AtomicBool::new(false);
    let mut session = Session::default();
    let view = send(&mut session, json!({"type":"open","path":null}))?;
    let mut request = preview(&view["settings"]);
    request["choice"]["target"] = json!({"kind":"region","a":8000,"b":20000});
    let plan = send(&mut session, request)?;
    let ticket = plan["ticket"].as_u64().unwrap();
    let duration =
        plan["sample"]["end"].as_f64().unwrap() - plan["sample"]["start"].as_f64().unwrap();
    assert!((duration - 8.).abs() < 1e-6);
    assert!(session.trial_audio(ticket + 1, false, stop).is_err());
    assert!(session
        .trial_audio(ticket, false, &AtomicBool::new(true))
        .is_err());
    let tmp = tempfile::tempdir()?;
    let get = |alternate| -> Result<Vec<f32>> {
        let data = session.trial_audio(ticket, alternate, stop)?;
        assert!(data.starts_with(b"OggS"));
        let path = tmp
            .path()
            .join(if alternate { "after.ogg" } else { "before.ogg" });
        std::fs::write(&path, data)?;
        let actual = studio::media::decode_duration(&path, stop)?;
        assert!((actual - duration).abs() < 0.05, "{actual} vs {duration}");
        studio::media::samples(&path, stop)
    };
    let old = get(false)?;
    let new = get(true)?;
    assert_eq!(old.len(), new.len());
    assert!(
        old.iter()
            .zip(&new)
            .filter(|(x, y)| (*x - *y).abs() > 0.01)
            .count()
            > 200
    );
    apply(&mut session, &plan["ticket"])?;
    assert!(session.trial_audio(ticket, true, stop).is_err());
    let old_again = edit(&mut session, json!({"op":"undo"}))?;
    assert_eq!(old_again["charts"]["3"], view["charts"]["3"]);
    Ok(())
}
