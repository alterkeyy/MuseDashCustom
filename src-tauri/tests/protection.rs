//! Rebuilding one chart must preserve authored material and spaces left empty.
use anyhow::Result;
use serde_json::{json, Value};
use std::sync::atomic::AtomicBool;
use studio::session::Session;

fn send(session: &mut Session, payload: Value) -> Result<Value> {
    session.run(serde_json::from_value(payload)?, &AtomicBool::new(false))
}

fn edit(session: &mut Session, edit: Value) -> Result<Value> {
    send(session, json!({"type":"edit","edit":edit}))
}

#[test]
fn protection_survives_undo_shift_rebuild_and_reopen() -> Result<()> {
    let mut s = Session::default();
    let first = send(&mut s, json!({"type":"open","path":null}))?;
    let lock = |a, b| json!({"op":"protect","level":3,"a":a,"b":b});
    assert!(edit(&mut s, lock(4200, 4350)).is_err());
    assert!(edit(&mut s, lock(31000, 33000)).is_err());
    let first_lock = edit(&mut s, lock(4200, 4500))?;
    assert_eq!(first_lock["protected_ranges"]["3"], json!([[4200, 4500]]));
    assert!(first_lock.get("charts").is_none());
    assert!(edit(&mut s, lock(4200, 4500)).is_err());
    let extended = edit(&mut s, lock(4500, 4800))?;
    assert_eq!(extended["protected_ranges"]["3"], json!([[4200, 4800]]));
    assert_eq!(
        edit(&mut s, json!({"op":"undo"}))?["protected_ranges"],
        first_lock["protected_ranges"]
    );
    assert_eq!(
        edit(&mut s, json!({"op":"redo"}))?["protected_ranges"],
        extended["protected_ranges"]
    );
    let shifted = edit(&mut s, json!({"op":"shift","offset":120}))?;
    assert_eq!(shifted["protected_ranges"]["3"], json!([[4320, 4920]]));
    let back = edit(&mut s, json!({"op":"undo"}))?;
    assert_eq!(back["protected_ranges"], extended["protected_ranges"]);
    let mut cfg = first["settings"].clone();
    cfg["features"] = json!([]);
    cfg["density"] = 60.into();
    cfg["style"] = "alternate".into();
    let rebuild = json!({"op":"regenerate","settings":cfg});
    let next = edit(&mut s, rebuild.clone())?;
    // Both ends of the first long hold and the cross-lane taps inside it
    // survive even though the lock only covers the middle of the hold.
    let old = back["charts"]["3"].as_array().unwrap();
    let kept = next["charts"]["3"].as_array().unwrap();
    let held: Vec<_> = old
        .iter()
        .filter(|g| (4.0..5.35).contains(&g[0].as_f64().unwrap()))
        .collect();
    assert!(held.len() >= 3);
    assert_eq!(held[0][2], "0F");
    for original in held {
        assert!(kept.contains(original));
    }
    assert_ne!(next["charts"]["1"], first["charts"]["1"]);
    assert_ne!(next["charts"]["3"], first["charts"]["3"]);
    assert_eq!(
        edit(&mut s, json!({"op":"undo"}))?["charts"],
        back["charts"]
    );
    assert_eq!(
        edit(&mut s, json!({"op":"redo"}))?["charts"],
        next["charts"]
    );

    let tmp = tempfile::tempdir()?;
    let path = tmp.path().join("保护区.mdc");
    send(
        &mut s,
        json!({"type":"write","path":path,"settings":next["settings"],"markers":{},"overwrite":false}),
    )?;
    let again = send(&mut s, json!({"type":"open","path":path}))?;
    assert_eq!(again["charts"], next["charts"]);
    assert_eq!(again["protected_ranges"], extended["protected_ranges"]);
    assert!(edit(&mut s, json!({"op":"unprotect","level":3,"index":4})).is_err());
    let unprotected = edit(&mut s, json!({"op":"unprotect","level":3,"index":0}))?;
    assert_eq!(unprotected["protected_ranges"], json!({}));
    let rebuilt = edit(&mut s, rebuild)?;
    assert!(!rebuilt["charts"]["3"]
        .as_array()
        .unwrap()
        .iter()
        .any(|n| n[2] == "0F"));
    Ok(())
}

#[test]
fn explicit_manual_changes_are_allowed_in_a_protected_lane_and_not_recreated() -> Result<()> {
    let mut s = Session::default();
    let initial = send(&mut s, json!({"type":"open","path":null}))?;
    edit(&mut s, json!({"op":"protect","level":1,"a":0,"b":32000}))?;
    edit(&mut s, json!({"op":"note","level":1,"index":0}))?;
    let mut expected = initial["charts"]["1"].clone();
    expected.as_array_mut().unwrap().remove(0);
    let mut cfg = initial["settings"].clone();
    cfg["density"] = 150.into();
    let changed = edit(&mut s, json!({"op":"regenerate","settings":cfg}))?;
    assert_eq!(changed["charts"]["1"], expected);
    assert_ne!(changed["charts"]["2"], initial["charts"]["2"]);
    Ok(())
}

#[test]
fn cli_protection_applies_during_rebuild_and_follows_offset() -> Result<()> {
    use std::process::Command;
    use studio::{document::Document, editor::gestures};
    let stop = &AtomicBool::new(false);
    let base = Document::open(None, None, &Default::default(), stop)?;
    let tmp = tempfile::tempdir()?;
    let at = |name: &str| tmp.path().join(name);
    let first = at("a.mdc");
    let protected = at("b.mdc");
    let rebuilt = at("c.mdc");
    let released = at("d.mdc");
    base.write(&first, false, stop)?;
    let call = |op: &str, src: &std::path::Path, dest: &std::path::Path, options: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg(op)
            .arg(src)
            .args(options)
            .arg("-o")
            .arg(dest)
            .arg("--json")
            .output()
    };
    let add = call(
        "protect",
        &first,
        &protected,
        &["--level", "3", "--range", "0:03.9", "5.5"],
    )?;
    assert!(
        add.status.success(),
        "{}",
        String::from_utf8_lossy(&add.stderr)
    );
    assert_eq!(
        serde_json::from_slice::<Value>(&add.stdout)?["protected_ranges"]["3"],
        json!([[3900, 5500]])
    );
    assert!(call(
        "generate",
        &protected,
        &rebuilt,
        &[
            "--offset",
            "120",
            "--features",
            "doubles",
            "--density",
            "70"
        ]
    )?
    .status
    .success());
    let doc = Document::open(Some(&rebuilt), None, &Default::default(), stop)?;
    let visible = serde_json::to_value(doc.project.visible_protections())?;
    assert_eq!(visible["3"], json!([[4020, 5620]]));
    let old = gestures(&base.project.charts[&3])?;
    let new = gestures(&doc.project.charts[&3])?;
    let held = old.iter().find(|n| n.2 == "0F").unwrap();
    assert!(new.iter().any(|n| n.2 == "0F"
        && (n.0 - held.0 - 0.12).abs() < 1e-8
        && (n.3 - held.3 - 0.12).abs() < 1e-8));
    let clear = call(
        "protect",
        &rebuilt,
        &released,
        &["--level", "3", "--remove", "1"],
    )?;
    assert!(clear.status.success());
    assert_eq!(
        serde_json::from_slice::<Value>(&clear.stdout)?["protected_ranges"],
        json!({})
    );
    assert!(!call(
        "protect",
        &first,
        &at("no.mdc"),
        &["--level", "3", "--remove", "0"]
    )?
    .status
    .success());
    assert!(!at("no.mdc").exists());
    Ok(())
}

#[test]
fn manual_move_and_guard_are_one_history_unit() -> anyhow::Result<()> {
    let mut s = Session::default();
    let opened = send(&mut s, json!({"type":"open","path":null}))?;
    let old = opened["charts"]["3"][0].clone();
    let mut value = old.clone();
    value[0] = json!(0.30);
    value[3] = json!(0.30);
    value[2] = json!("01");
    let result = send(
        &mut s,
        json!({"type":"edit","guard":true,"edit":{"op":"note","level":3,"index":0,"value":value}}),
    )?;
    assert_eq!(result["protected_ranges"]["3"], json!([[0, 425]]));
    let undo = edit(&mut s, json!({"op":"undo"}))?;
    assert_eq!(undo["protected_ranges"], json!({}));
    assert_eq!(undo["note"]["insert"]["value"], old);
    let redo = edit(&mut s, json!({"op":"redo"}))?;
    assert_eq!(redo["protected_ranges"], result["protected_ranges"]);
    let settings = opened["settings"].clone();
    let next = edit(&mut s, json!({"op":"regenerate","settings":settings}))?;
    assert_eq!(next["charts"]["3"][0], value);
    Ok(())
}
