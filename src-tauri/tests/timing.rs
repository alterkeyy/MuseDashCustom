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
        for key in [
            "objects",
            "events",
            "types",
            "peak_groups",
            "peak_at",
            "gap_seconds",
            "gap_at",
        ] {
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
        doc.regenerate(&cfg)?;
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
