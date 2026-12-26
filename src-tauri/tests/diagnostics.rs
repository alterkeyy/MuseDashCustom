//! Check the real probing flow and its degradation without the media tools.
use anyhow::Result;
use serde_json::Value;
use std::process::Command;
use std::sync::atomic::AtomicBool;
use studio::session::{Request, Session};

#[test]
fn desktop_and_cli_can_check_the_installation_before_opening_a_track() -> Result<()> {
    let result = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .args(["doctor", "--json"])
        .output()?;
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    let cli: Value = serde_json::from_slice(&result.stdout)?;
    assert_eq!(cli["ok"], true);
    let rows = cli["checks"].as_array().unwrap();
    assert!(rows
        .iter()
        .any(|v| v["name"] == "OGG Vorbis" && v["ok"] == true));
    assert!(rows
        .iter()
        .any(|v| v["name"] == "ffprobe" && v["required"] == false));
    let ui = Session::default().run(
        serde_json::from_value::<Request>(serde_json::json!({"type":"doctor"}))?,
        &AtomicBool::new(false),
    )?;
    assert_eq!(cli, ui);
    Ok(())
}

#[cfg(unix)]
#[test]
fn an_empty_path_is_reported_without_leaking_local_paths() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let binary = tmp.path().join("mdc");
    std::fs::copy(env!("CARGO_BIN_EXE_mdc"), &binary)?;
    let result = Command::new(binary)
        .current_dir(tmp.path())
        .env("PATH", tmp.path())
        .args(["doctor", "--json"])
        .output()?;
    assert!(!result.status.success());
    let report: Value = serde_json::from_slice(&result.stdout)?;
    assert_eq!(report["ok"], false);
    let checks = report["checks"].as_array().unwrap();
    assert!(checks
        .iter()
        .any(|row| row["name"] == "ffmpeg" && row["ok"] == false));
    assert!(checks
        .iter()
        .any(|row| row["name"] == "ffprobe" && row["ok"] == false));
    assert!(!String::from_utf8_lossy(&result.stdout).contains(&*tmp.path().to_string_lossy()));
    Ok(())
}
