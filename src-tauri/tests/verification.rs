use anyhow::Result;
use serde_json::{json, Value};
use std::{fs, process::Command, sync::atomic::AtomicBool};
use studio::{
    archive,
    document::Document,
    session::Session,
    verification::{inspect, preview},
};

#[test]
fn cli_editor_and_pack_agree_on_audio_and_file_identity() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let stop = &AtomicBool::new(false);
    let a = dir.path().join("第一.mdm");
    let b = dir.path().join("第二.mdm");
    let pack = dir.path().join("two.mdp");
    let mut doc = Document::open(None, None, &Default::default(), stop)?;
    doc.write(&a, false, stop)?;
    doc.project.settings.title = "Second".into();
    doc.project.settings.preview = 6.;
    doc.project.settings.length = 4.;
    doc.project.settings.levels = vec![1];
    doc.write(&b, false, stop)?;
    archive::pack(
        &[a.clone(), b.clone()],
        &pack,
        "Test",
        "#112233",
        false,
        stop,
    )?;
    let small = inspect(&a, false, stop)?;
    assert!(small["sha256"].is_null() && small["demo_sha256"].is_null());
    let reference = inspect(&a, true, stop)?;
    let expected = reference["demo_sha256"].as_str().unwrap();
    let audio = preview(&a, None, expected, stop)?;
    assert!(audio.starts_with(b"OggS"));
    let version = fs::metadata(&pack)?.modified()?;
    let request = serde_json::from_value(json!({"type":"check","path":pack}))?;
    let report = Session::default().run(request, stop)?;
    let out = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .arg("check")
        .arg(&pack)
        .args(["--deep", "--json"])
        .output()?;
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert_eq!(serde_json::from_slice::<Value>(&out.stdout)?, report);
    assert_eq!(report["file_bytes"], fs::metadata(&pack)?.len());
    assert_eq!(report["sha256"].as_str().unwrap().len(), 64);
    assert_ne!(report["sha256"], reference["sha256"]);
    assert_eq!(report["members"], json!(["第一.mdm", "第二.mdm"]));
    assert_eq!(report["albums"][0]["demo_sha256"], expected);
    assert_eq!(audio, preview(&pack, Some("第一.mdm"), expected, stop)?);
    let alternate = report["albums"][1]["demo_sha256"].as_str().unwrap();
    assert_ne!(expected, alternate);
    assert_ne!(audio, preview(&pack, Some("第二.mdm"), alternate, stop)?);
    assert!(preview(&pack, Some("../第一.mdm"), expected, stop).is_err());
    assert!(preview(&pack, None, expected, stop).is_err());
    assert!(preview(&a, Some("第一.mdm"), expected, stop).is_err());
    assert!(preview(&a, None, "wrong", stop).is_err());
    assert_eq!(fs::metadata(&pack)?.modified()?, version);
    fs::copy(&b, &a)?;
    assert!(preview(&a, None, expected, stop)
        .unwrap_err()
        .to_string()
        .contains("重新校验"));
    assert_ne!(inspect(&a, true, stop)?["sha256"], reference["sha256"]);
    Ok(())
}

#[test]
fn inspection_never_waits_for_special_files_and_respects_cancellation() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let file = dir.path().join("folder.mdm");
    fs::create_dir(&file)?;
    let stop = &AtomicBool::new(false);
    assert!(inspect(&file, true, stop)
        .unwrap_err()
        .to_string()
        .contains("普通文件"));
    assert!(archive::open(&file, false)
        .err()
        .unwrap()
        .to_string()
        .contains("普通"));
    let cancelled = &AtomicBool::new(true);
    assert!(inspect(&file, true, cancelled)
        .unwrap_err()
        .to_string()
        .contains("取消"));
    assert!(preview(&file, None, "", cancelled)
        .unwrap_err()
        .to_string()
        .contains("取消"));
    assert!(inspect(&dir.path().join("missing.mdp"), true, stop).is_err());
    Ok(())
}
