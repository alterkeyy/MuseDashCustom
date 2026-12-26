use anyhow::{Context, Result};
use serde_json::{json, Value};
use std::{fs, io::Read, path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{
    archive,
    document::{check_album, Document},
    media::loudness,
    session::Session,
};

fn send(session: &mut Session, input: Value) -> Result<Value> {
    session.run(serde_json::from_value(input)?, &AtomicBool::new(false))
}

#[test]
fn scan_is_read_only_uses_the_selected_envelope_and_compares_against_zero_gain() -> Result<()> {
    let mut session = Session::default();
    let source = send(&mut session, json!({"type":"open","path":null}))?;
    let mut cfg = source["settings"].clone();
    cfg["start"] = json!(1.);
    cfg["end"] = json!(6.5);
    cfg["fade"] = json!(0.35);
    let scan =
        |s: &mut Session, settings: &Value| send(s, json!({"type":"loudness","settings":settings}));
    let report = scan(&mut session, &cfg)?;
    let input = &report["input"];
    assert_eq!(input["duration"], 5.5);
    assert_eq!(input["peaks"].as_array().unwrap().len(), 6);
    assert!((1.0..6.5).contains(&input["peak_at"].as_f64().unwrap()));
    assert!(input["range_lu"].is_null());
    assert!(input["integrated_lufs"].as_f64().unwrap() < -10.);
    assert_eq!(report["choices"].as_array().unwrap().len(), 5);
    for choice in report["choices"].as_array().unwrap() {
        assert!(choice["estimated_peak_dbtp"].as_f64().unwrap() <= loudness::CEILING + 1e-8);
    }
    cfg["gain"] = json!(9.);
    assert_eq!(scan(&mut session, &cfg)?, report);
    cfg["fade"] = json!(0.);
    assert_ne!(
        scan(&mut session, &cfg)?["input"]["integrated_lufs"],
        input["integrated_lufs"]
    );
    cfg["end"] = json!(2.);
    assert!(scan(&mut session, &cfg).is_err());
    assert!(send(&mut session, json!({"type":"edit","edit":{"op":"undo"}})).is_err());
    Ok(())
}

fn project(p: &Path) -> Result<Value> {
    let mut file = archive::open(p, false)?;
    Ok(serde_json::from_slice(&archive::bytes(
        &mut file,
        "project.json",
    )?)?)
}

#[test]
fn cli_gain_plan_matches_dry_run_keeps_archive_portable_and_is_audible_in_export() -> Result<()> {
    let stop = &AtomicBool::new(false);
    let dir = tempfile::tempdir()?;
    let base = dir.path().join("orbit.mdc");
    let adjusted = dir.path().join("gain.mdc");
    let album = dir.path().join("clip.mdm");
    let doc = Document::open(None, None, &Default::default(), stop)?;
    doc.write(&base, false, stop)?;
    let source = fs::read(&base)?;
    let invoke = |options: &[&str], target: &Path| {
        Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg("generate")
            .arg(&base)
            .args(["--start", "1", "--end", "6.5", "--fade", "0.5", "--json"])
            .args(options)
            .arg("-o")
            .arg(target)
            .output()
    };
    for options in [
        &["--target-lufs", "-9"][..],
        &["--target-lufs", "-16", "--gain", "1"][..],
    ] {
        assert!(!invoke(options, &adjusted)?.status.success());
        assert!(!adjusted.exists());
    }
    let dry = invoke(&["--target-lufs", "-22", "--dry-run"], &adjusted)?;
    assert!(
        dry.status.success(),
        "{}",
        String::from_utf8_lossy(&dry.stderr)
    );
    assert!(!adjusted.exists());
    let report = serde_json::from_slice::<Value>(&dry.stdout)?;
    let out = invoke(&["--target-lufs", "-22"], &adjusted)?;
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let recorded = serde_json::from_slice::<Value>(&out.stdout)?;
    assert_eq!(recorded["loudness"], report["loudness"]);
    assert!(recorded["loudness"]["input"].get("peaks").is_none());
    let saved = project(&adjusted)?;
    let old = project(&base)?;
    let gain = report["loudness"]["plan"]["gain_db"]
        .as_f64()
        .context("missing fixed gain")?;
    assert!(gain.abs() > 1.);
    assert_eq!(saved["settings"]["gain"], gain);
    assert_eq!(saved["charts"], old["charts"]);
    assert_eq!(
        saved["settings"]
            .as_object()
            .unwrap()
            .keys()
            .collect::<Vec<_>>(),
        old["settings"]
            .as_object()
            .unwrap()
            .keys()
            .collect::<Vec<_>>()
    );
    assert!(saved.get("loudness").is_none());
    let plain = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .arg("generate")
        .arg(&adjusted)
        .arg("-o")
        .arg(&album)
        .arg("--json")
        .output()?;
    assert!(
        plain.status.success(),
        "{}",
        String::from_utf8_lossy(&plain.stderr)
    );
    assert!(serde_json::from_slice::<Value>(&plain.stdout)?
        .get("loudness")
        .is_none());
    let check = check_album(&album, true, stop)?;
    assert!((check["duration_seconds"].as_f64().unwrap() - 5.5).abs() < 0.05);
    let mut ogg = vec![];
    archive::open(&album, false)?
        .by_name("music.ogg")?
        .read_to_end(&mut ogg)?;
    let output = dir.path().join("actual.ogg");
    fs::write(&output, ogg)?;
    let measured = loudness::measure(&output, &Default::default(), 5.5, stop)?;
    assert!(
        (measured.integrated_lufs + 22.).abs() < 0.45,
        "{} LUFS",
        measured.integrated_lufs
    );
    assert_eq!(fs::read(base)?, source);
    Ok(())
}
