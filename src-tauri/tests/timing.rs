//! User-facing statistics must describe what a player actually receives.
use anyhow::Result;
use std::sync::atomic::AtomicBool;
use studio::{
    bms,
    document::{profile, Document},
    model::{Grid, Note, Settings},
};

fn compare_sheets(doc: &Document, cfg: &Settings) -> Result<()> {
    let (_, sheets, report) = doc.compile(cfg)?;
    assert_eq!(sheets.len(), cfg.levels.len());
    for ((_, data), &level) in sheets.iter().zip(&cfg.levels) {
        let (decoded, _) = bms::decode(data.as_bytes(), cfg, level)?;
        let preview = &report["charts"][level.to_string()];
        let delivered = profile(&decoded)?;
        for key in delivered.as_object().unwrap().keys() {
            assert_eq!(
                preview[key], delivered[key],
                "density={} level={level} key={key}",
                cfg.density
            );
        }
    }
    Ok(())
}

#[test]
fn orbit_preview_matches_all_exported_gestures() -> Result<()> {
    let mut doc = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    let mut cfg = doc.project.settings.clone();
    for density in (60..=180).step_by(20) {
        cfg.density = density;
        doc.regenerate(&cfg, &AtomicBool::new(false))?;
        compare_sheets(&doc, &cfg)?;
    }
    Ok(())
}

#[test]
fn cropped_tempo_changes_and_window_boundaries_use_the_encoded_clock() -> Result<()> {
    let mut doc = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    let cfg = Settings {
        start: 1.5,
        end: 18.5,
        variable: true,
        levels: vec![3],
        ..doc.project.settings.clone()
    };
    doc.project.grids.insert(
        3,
        Grid {
            bpm: cfg.bpm,
            origin: cfg.start,
            changes: vec![(4, 150), (6, 90)],
        },
    );
    let chart = vec![
        Note::new(1., 11, "0F"),
        Note::new(1.5001, 12, "01"),
        Note::new(1.8, 11, "0F"),
        Note::new(3.4999, 12, "01"),
        Note::new(7.498, 11, "0E"),
        Note::new(7.498, 12, "0E"),
        Note::new(9.117, 11, "0G"),
        Note::new(10.111, 11, "0G"),
        Note::new(16.001, 12, "0F"),
        Note::new(18.501, 12, "0F"),
    ];
    doc.project.charts.insert(3, chart.clone());
    compare_sheets(&doc, &cfg)?;
    let (_, _, report) = doc.compile(&cfg)?;
    let stats = &report["charts"]["3"];
    assert_eq!(stats["trimmed"], 4);
    assert_eq!(stats["objects"], 4);
    assert_eq!(
        doc.project.charts[&3], chart,
        "preview mutated the original"
    );
    Ok(())
}

#[test]
fn capacity_respects_crop_pairs_and_the_earliest_affected_difficulty() -> Result<()> {
    // Use a short media fixture with an in-memory long chart. No 17-minute
    // transcode required in CI, and no generated media gets checked in.
    let mut doc = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    doc.duration = 1020.;
    let mut cfg = Settings {
        bpm: 240.,
        start: 1.,
        variable: true,
        ..doc.project.settings.clone()
    };
    doc.project.grids.clear();
    for level in 1..=3 {
        doc.project.grids.insert(
            level,
            Grid {
                bpm: cfg.bpm,
                origin: cfg.start,
                changes: if level == 2 { vec![(2, 250)] } else { vec![] },
            },
        );
        doc.project
            .charts
            .insert(level, vec![Note::new(2., 12, "04")]);
    }
    // A tail beyond the selected end drops the whole hold. Its enclosed
    // opposite-lane tap remains independently eligible.
    doc.project.charts.get_mut(&2).unwrap().extend([
        Note::new(955., 11, "0F"),
        Note::new(961., 12, "01"),
        Note::new(1002., 11, "0F"),
    ]);
    doc.project
        .charts
        .get_mut(&1)
        .unwrap()
        .push(Note::new(1000., 11, "04"));
    let before = doc.project.charts.clone();
    let warning = doc.capacity(&cfg)?;
    assert_eq!(warning.levels[&2].first_overflow, Some(961.));
    assert_eq!(warning.levels[&1].first_overflow, Some(1000.));
    assert_eq!(warning.levels[&3].last_bar, Some(2));
    let error = doc.compile(&cfg).unwrap_err().to_string();
    assert!(
        error.contains("961.000") && error.contains("999"),
        "{error}"
    );
    let end = warning.suggested_end.expect("safe trim point");
    assert!((959.9..960.2).contains(&end), "{end}");
    cfg.end = end;
    let trimmed = doc.capacity(&cfg)?;
    assert!(!trimmed.overflowed());
    let (_, _, stats) = doc.compile(&cfg)?;
    assert_eq!(stats["charts"]["2"]["objects"], 1);
    assert_eq!(stats["charts"]["2"]["trimmed"], 3);
    assert_eq!(doc.project.charts, before);
    cfg.end = 0.;
    cfg.levels = vec![3];
    assert!(!doc.capacity(&cfg)?.overflowed());
    cfg.levels = vec![2];
    cfg.end = 960.5;
    assert!(!doc.capacity(&cfg)?.overflowed());
    cfg.end = 999.;
    assert!(doc.capacity(&cfg)?.overflowed());
    cfg.variable = false;
    assert!(!doc.capacity(&cfg)?.overflowed());
    cfg.end = 0.;
    cfg.levels = vec![1, 2, 3];
    doc.project
        .charts
        .insert(1, vec![Note::new(1000., 11, "01")]);
    let cannot_trim = doc.capacity(&cfg)?;
    assert!(cannot_trim.overflowed());
    assert!(
        cannot_trim.suggested_end.is_none(),
        "trimming would empty a selected chart"
    );
    cfg.levels = vec![3];
    let sparse = doc.capacity(&cfg)?;
    assert_eq!(sparse.levels[&3].last_bar, Some(2));
    assert!(
        !sparse.overflowed(),
        "a long silent outro needs no BMS events"
    );
    Ok(())
}

#[test]
fn cli_tempo_map_obeys_trim_export_levels_and_manual_edit_history() -> Result<()> {
    use std::process::Command;
    let dir = tempfile::tempdir()?;
    let stop = &AtomicBool::new(false);
    let mut doc = Document::open(None, None, &Default::default(), stop)?;
    doc.project.grids.insert(
        1,
        Grid {
            bpm: 120.,
            origin: 0.,
            changes: vec![(3, 110)],
        },
    );
    let input = dir.path().join("original.mdc");
    let output = dir.path().join("adjusted.mdc");
    doc.write(&input, false, stop)?;
    let cli = |changes: &str, flags: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg("generate")
            .arg(&input)
            .args([
                "--difficulty",
                "3",
                "--start",
                "1.5",
                "--end",
                "19.5",
                "--tempo-map",
                changes,
            ])
            .arg("-o")
            .arg(&output)
            .args(flags)
            .arg("--json")
            .output()
    };
    for changes in ["4=152,3=144", "9=152,9=140", "10=128", "2=140,99=120"] {
        assert!(!cli(changes, &[])?.status.success(), "{changes}");
        assert!(!output.exists());
    }
    assert!(!cli("4=152", &["--pulse", "1"])?.status.success());
    let plan = cli("4=152,7=128", &["--dry-run"])?;
    assert!(
        plan.status.success(),
        "{}",
        String::from_utf8_lossy(&plan.stderr)
    );
    assert_eq!(
        serde_json::from_slice::<serde_json::Value>(&plan.stdout)?["charts"]["3"]["tempo_changes"],
        2
    );
    assert!(!output.exists());
    let saved = cli("4=152,7=128", &[])?;
    assert!(
        saved.status.success(),
        "{}",
        String::from_utf8_lossy(&saved.stderr)
    );
    let restored = Document::open(Some(&output), None, &Default::default(), stop)?;
    assert_eq!(restored.project.charts, doc.project.charts);
    assert_eq!(restored.project.grids[&1].changes, vec![(3, 110)]);
    assert!(!restored.project.grids.contains_key(&2));
    assert_eq!(restored.project.grids[&3].origin, 1.5);
    assert!(restored.project.settings.variable);
    let album = dir.path().join("converted.mdm");
    restored.write(&album, false, stop)?;
    let read = Document::for_playback(&album, None, 3, stop)?;
    assert_eq!(read.project.grids[&3].changes, vec![(4, 152), (7, 128)]);
    Ok(())
}
