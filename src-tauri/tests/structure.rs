use anyhow::Result;
use std::{process::Command, sync::atomic::AtomicBool};
use studio::document::Document;

#[test]
fn structure_is_opt_in_deterministic_and_survives_saved_chart_export() -> Result<()> {
    let tmp = tempfile::tempdir()?;
    let stop = &AtomicBool::new(false);
    let source = tmp.path().join("Orbit.mdc");
    let mut initial = Document::open(None, None, &Default::default(), stop)?;
    initial.write(&source, false, stop)?;
    let before = initial.project.charts.clone();
    let settings = initial.project.settings.clone();
    let mut style = settings.clone();
    style.style = "structure".into();
    initial.regenerate(&style, stop)?;
    assert_ne!(before[&3], initial.project.charts[&3]);
    assert_eq!(initial.compile(&style)?.1.len(), 3);
    let expected = initial.project.charts.clone();
    initial.regenerate(&style, stop)?;
    assert_eq!(initial.project.charts, expected);
    initial.regenerate(&settings, stop)?;
    assert_eq!(initial.project.charts, before);
    let dest = tmp.path().join("sections.mdc");
    let result = Command::new(env!("CARGO_BIN_EXE_mdc"))
        .arg("generate")
        .arg(&source)
        .args(["--style", "structure", "-o"])
        .arg(&dest)
        .output()?;
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    let restored = Document::open(Some(&dest), None, &Default::default(), stop)?;
    assert_eq!(restored.project.charts, expected);
    assert_eq!(restored.project.settings.style, "structure");
    let path = tmp.path().join("response.mdm");
    restored.write(&path, false, stop)?;
    studio::verification::inspect(&path, true, stop)?;
    Ok(())
}
