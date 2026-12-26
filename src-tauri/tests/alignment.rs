use anyhow::Result;
use serde_json::{json, Value};
use std::{fs, path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{
    archive,
    document::{check_album, Document},
    session::Session,
};

fn send(s: &mut Session, request: Value) -> Result<Value> {
    s.run(serde_json::from_value(request)?, &AtomicBool::new(false))
}

fn edit(s: &mut Session, op: Value) -> Result<Value> {
    send(s, json!({"type":"edit","edit":op}))
}

fn alignment(settings: &Value) -> Value {
    json!({"type":"previewAlignment","settings":settings,
 "edit":{"a":3100,"b":7900,"level":3,"snap":0,"strength":100,"toleranceMs":45,"shiftMs":35}})
}

#[test]
fn staged_alignment_follows_calibration_and_preserves_protected_gestures_and_other_levels(
) -> Result<()> {
    let mut s = Session::default();
    let base = send(&mut s, json!({"type":"open","path":null}))?;
    edit(&mut s, json!({"op":"protect","a":4200,"b":4500,"level":3}))?;
    let original = edit(&mut s, json!({"op":"shift","offset":73}))?;
    let before = &original["charts"]["3"];
    let mut settings = base["settings"].clone();
    settings["offset"] = 73.into();
    let request = alignment(&settings);
    let preview = send(&mut s, request.clone())?;
    assert!(preview["ticket"].is_number());
    assert_eq!(preview["before"], preview["after"]);
    assert_eq!(preview["alignment"]["protected"], 3);
    assert_eq!(preview["alignment"]["max_ms"], 35.);
    let ticket = preview["ticket"].as_u64().unwrap();
    let stop = &AtomicBool::new(false);
    let cue = s.trial_audio(ticket, true, stop)?;
    assert!(cue.starts_with(b"OggS"));
    let apply = json!({"type":"acceptChart","ticket":ticket});
    let next = send(&mut s, apply.clone())?;
    assert!(send(&mut s, apply).is_err());
    let after = &next["charts"]["3"];
    let rows = before.as_array().unwrap();
    assert_eq!(after.as_array().unwrap().len(), rows.len());
    let mut moved = 0;
    for (i, note) in rows.iter().enumerate() {
        let t = note[0].as_f64().unwrap();
        let value = &after[i];
        assert_eq!(note[1], value[1]);
        assert_eq!(note[2], value[2]);
        if !(3.1..7.9).contains(&t) || (4.0..5.5).contains(&t) {
            assert_eq!(note, value);
        } else {
            moved += 1;
            for j in [0, 3] {
                assert!(
                    (value[j].as_f64().unwrap() - note[j].as_f64().unwrap() - 0.035).abs() < 1e-8
                );
            }
        }
    }
    assert_eq!(preview["alignment"]["moved"], moved);
    assert_eq!(edit(&mut s, json!({"op":"undo"}))?["charts"]["3"], *before);
    assert_eq!(edit(&mut s, json!({"op":"redo"}))?["charts"]["3"], *after);
    let tmp = tempfile::tempdir()?;
    let path = tmp.path().join("aligned.mdc");
    let mdm = tmp.path().join("aligned.mdm");
    for f in [&path, &mdm] {
        send(
            &mut s,
            json!({"type":"write","settings":settings,"markers":{},"path":f,"overwrite":false}),
        )?;
    }
    let saved = send(&mut s, json!({"type":"open","path":path}))?;
    assert_eq!(saved["protected_ranges"]["3"], json!([[4273, 4573]]));
    assert_eq!(saved["charts"]["3"], *after);
    for k in ["1", "2"] {
        assert_eq!(saved["charts"][k], original["charts"][k]);
    }
    assert_eq!(saved["settings"], settings);
    assert_eq!(check_album(&mdm, true, stop)?["ok"], true);
    Ok(())
}

#[test]
fn invalid_and_no_op_alignments_never_modify_history_or_authorize_a_stale_take() -> Result<()> {
    let mut s = Session::default();
    let base = send(&mut s, json!({"type":"open","path":null}))?;
    let args = alignment(&base["settings"]);
    let preview = send(&mut s, args.clone())?;
    let mut noop = args.clone();
    noop["edit"]["shiftMs"] = 0.into();
    let idle = send(&mut s, noop)?;
    assert_eq!(idle["alignment"]["moved"], 0);
    assert!(idle["ticket"].is_null());
    assert!(send(
        &mut s,
        json!({"type":"acceptChart","ticket":preview["ticket"]})
    )
    .is_err());
    for (k, v) in [
        ("shiftMs", -251),
        ("strength", 101),
        ("snap", 5),
        ("level", 4),
        ("a", 7850),
        ("b", 50000),
        ("toleranceMs", 0),
    ] {
        let mut invalid = args.clone();
        invalid["edit"][k] = v.into();
        assert!(send(&mut s, invalid).is_err(), "{k}");
    }
    let mut stale = args.clone();
    stale["settings"]["unapplied"] = true.into();
    assert!(send(&mut s, stale).is_err());
    assert!(edit(&mut s, json!({"op":"undo"})).is_err());
    assert!(s
        .run(serde_json::from_value(args)?, &AtomicBool::new(true))
        .is_err());
    Ok(())
}

fn project(path: &Path) -> Result<Value> {
    let mut zip = archive::open(path, false)?;
    Ok(serde_json::from_slice(&archive::bytes(
        &mut zip,
        "project.json",
    )?)?)
}

#[test]
fn cli_alignment_uses_the_manual_grid_and_writes_exactly_what_was_reviewed() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let src = dir.path().join("original.mdc");
    let dest = dir.path().join("new.mdc");
    let stop = &AtomicBool::new(false);
    let mut doc = Document::open(None, None, &Default::default(), stop)?;
    doc.project.settings.variable = true;
    doc.project.grids.insert(
        1,
        studio::model::Grid {
            bpm: 120.,
            origin: 0.,
            changes: vec![(2, 150), (6, 105)],
        },
    );
    doc.write(&src, false, stop)?;
    let untouched = fs::read(&src)?;
    let run = |dry: bool| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_mdc"));
        cmd.arg("align").arg(&src).args([
            "--json",
            "--level",
            "1",
            "--range",
            "0:03",
            "0:12",
            "--snap",
            "2",
            "--strength",
            "100",
            "--tolerance-ms",
            "110",
        ]);
        if dry {
            cmd.arg("--dry-run");
        } else {
            cmd.arg("-o").arg(&dest);
        }
        cmd.output()
    };
    let dry = run(true)?;
    assert!(
        dry.status.success(),
        "{}",
        String::from_utf8_lossy(&dry.stderr)
    );
    assert!(!dest.exists());
    let mut preview: Value = serde_json::from_slice(&dry.stdout)?;
    assert!(preview["alignment"]["moved"].as_u64().unwrap() > 0);
    assert_eq!(preview["saved"], false);
    let result = run(false)?;
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    preview["saved"] = true.into();
    assert_eq!(serde_json::from_slice::<Value>(&result.stdout)?, preview);
    let previous = project(&src)?;
    let next = project(&dest)?;
    for key in ["settings", "grids", "events", "markers"] {
        assert_eq!(previous[key], next[key]);
    }
    assert_ne!(previous["charts"]["1"], next["charts"]["1"]);
    let first = &next["charts"]["1"];
    assert!(first
        .as_array()
        .unwrap()
        .iter()
        .any(|n| (n[0].as_f64().unwrap() - 5.6).abs() < 1e-7));
    let file = fs::read(&dest)?;
    assert!(!run(false)?.status.success());
    assert_eq!(fs::read(&src)?, untouched);
    assert_eq!(fs::read(&dest)?, file);
    Ok(())
}
