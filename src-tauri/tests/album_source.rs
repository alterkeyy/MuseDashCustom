//! A single-level album should never silently become a different chart when
//! the user only asks to hear its guide or export a practice passage.
use anyhow::Result;
use serde_json::{json, Value};
use std::{fs, path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{archive, document::Document, model::Grid, session::Session};

fn single(dir: &Path) -> Result<()> {
    let stop = &AtomicBool::new(false);
    let mut demo = Document::open(None, None, &Default::default(), stop)?;
    demo.project.settings.levels = vec![3];
    demo.project.settings.variable = true;
    demo.project.grids.insert(
        3,
        Grid {
            origin: 0.,
            bpm: 120.,
            changes: vec![(4, 132), (7, 103)],
        },
    );
    let song = dir.join("only.mdm");
    demo.write(&song, false, stop)?;
    archive::pack(
        &[song],
        &dir.join("set.mdp"),
        "Test",
        "#abcdef",
        false,
        stop,
    )?;
    demo.write(&dir.join("all.mdc"), false, stop)?;
    Ok(())
}

#[test]
fn playback_rejects_a_missing_original_difficulty_without_touching_the_destination() -> Result<()> {
    let dir = tempfile::tempdir()?;
    single(dir.path())?;
    for args in [
        &["practice", "only.mdm", "--range", "1", "8", "--level", "1"][..],
        &["guide", "only.mdm", "--level", "1"],
        &["guide", "set.mdp", "--member", "only.mdm", "--level", "2"],
    ] {
        let name = if args[0] == "guide" {
            "target.ogg"
        } else {
            "target.mdm"
        };
        let target = dir.path().join(name);
        fs::write(&target, b"keep")?;
        let out = Command::new(env!("CARGO_BIN_EXE_mdc"))
            .current_dir(dir.path())
            .args(args)
            .args(["-o", name, "--overwrite"])
            .output()?;
        assert!(!out.status.success(), "{args:?}");
        let error = String::from_utf8_lossy(&out.stderr);
        assert!(error.contains("原谱") && error.contains("3"), "{error}");
        assert_eq!(fs::read(target)?, b"keep");
    }
    // An MDC stores all three editable charts even if only one is selected for export.
    let ok = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .current_dir(dir.path())
        .args([
            "practice",
            "all.mdc",
            "--level",
            "1",
            "--range",
            "1",
            "8",
            "--dry-run",
            "--json",
        ])
        .output()?;
    assert!(
        ok.status.success(),
        "{}",
        String::from_utf8_lossy(&ok.stderr)
    );
    assert_eq!(serde_json::from_slice::<Value>(&ok.stdout)?["level"], 1);
    Ok(())
}

#[test]
fn editing_keeps_the_other_levels_but_reports_their_origin() -> Result<()> {
    let dir = tempfile::tempdir()?;
    single(dir.path())?;
    let mut session = Session::default();
    for (file, member) in [
        ("only.mdm", None),
        ("set.mdp", Some("only.mdm")),
        ("all.mdc", None),
    ] {
        let msg = json!({"type":"open","path":dir.path().join(file),"member":member});
        let view = session.run(serde_json::from_value(msg)?, &AtomicBool::new(false))?;
        assert_eq!(view["settings"]["levels"], json!([3]));
        assert!(!view["charts"]["1"].as_array().unwrap().is_empty());
        if file.ends_with(".mdc") {
            assert!(view["album_levels"].is_null());
        } else {
            assert_eq!(view["album_levels"], json!([3]));
        }
    }
    Ok(())
}

#[test]
fn single_and_packed_playback_match_the_editors_existing_tempos_and_holds() -> Result<()> {
    let dir = tempfile::tempdir()?;
    single(dir.path())?;
    let stop = &AtomicBool::new(false);
    let file = dir.path().join("only.mdm");
    let original = Document::open(Some(&file), None, &Default::default(), stop)?;
    let (settings, expected, _) = original.compile(&original.project.settings)?;
    assert!(settings["difficulty3"] != "0");
    for (path, member) in [
        (&file, None),
        (&dir.path().join("set.mdp"), Some("only.mdm")),
    ] {
        let playback = Document::for_playback(path, member, 3, stop)?;
        assert_eq!(playback.project.charts[&3], original.project.charts[&3]);
        assert!(playback.project.charts[&1].is_empty());
        assert!(playback.project.charts[&2].is_empty());
        assert_eq!(playback.compile(&playback.project.settings)?.1, expected);
    }
    let out = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .current_dir(dir.path())
        .args([
            "practice", "set.mdp", "--member", "only.mdm", "--range", "1", "8", "--level", "3",
            "-o", "pass.mdm", "--json",
        ])
        .output()?;
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let result = serde_json::from_slice::<Value>(&out.stdout)?;
    let check = studio::document::check_album(&dir.path().join("pass.mdm"), true, stop)?;
    assert_eq!(check["charts"]["3"]["objects"], result["groups"]);
    assert!(check["charts"]["1"].is_null());
    Ok(())
}
