//! Structural suggestions should refer to the same events as the active chart.
use anyhow::Result;
use studio::{
    arrange::compose,
    model::{Markers, Project, Settings},
    structure::{analyze, sections_for_project},
};

fn fixture() -> Project {
    Project {
        version: 1,
        settings: Settings::default(),
        applied_generation: None,
        charts: Default::default(),
        events: vec![(1., 1., 11), (1.5, 1., 12), (2., 1., 11), (4.5, 1e-9, 12)],
        markers: Markers::default(),
        grids: Default::default(),
        protected_ranges: Default::default(),
    }
}

#[test]
fn manual_and_pending_controls_use_only_the_applied_pulse_clock() -> Result<()> {
    let mut doc = fixture();
    doc.settings.pulse = 1;
    doc.settings.first = 0.25;
    doc.settings.offset = 75;
    let active = sections_for_project(&doc, 32.)?;
    assert_eq!(active.len(), 8);
    assert_eq!(active[0].anchor, Some(325));
    assert_eq!(active[1].anchor, Some(4325));
    doc.applied_generation = Some(doc.settings.generation());
    doc.settings.unapplied = true;
    doc.settings.bpm = 240.;
    doc.settings.first = 0.9;
    let pending = sections_for_project(&doc, 32.)?;
    assert_eq!(pending.len(), active.len());
    assert_eq!(pending[0].anchor, active[0].anchor);
    doc.applied_generation = None;
    assert_eq!(sections_for_project(&doc, 32.)?[0].anchor, Some(1075));
    doc.settings.unapplied = false;
    for first in [31.92, 32., 33.] {
        doc.settings.first = first;
        assert_eq!(sections_for_project(&doc, 32.)?[0].anchor, Some(1075));
    }
    Ok(())
}

#[test]
fn only_empty_sections_may_be_labelled_rest() {
    let doc = fixture();
    let rows = analyze(&doc.events, &doc.settings, 12.);
    assert_eq!(rows[1].anchor, Some(4500));
    assert_ne!(rows[1].role, "rest");
    assert!(rows[1].energy > 0);
    assert_eq!(rows[2].role, "rest");
}

#[test]
fn recognized_rhythm_keeps_its_main_lanes_when_the_second_phrase_is_quieter() -> Result<()> {
    let cfg = Settings {
        style: "structure".into(),
        ..Settings::default()
    };
    let events: Vec<_> = (0..16)
        .map(|i| (i as f64 / 2., if i < 8 { 1. } else { 0.41 }, 11))
        .collect();
    let rows = analyze(&events, &cfg, 8.);
    assert_eq!(rows[0].motif, rows[1].motif);
    assert_ne!(rows[0].role, rows[1].role);
    let chart = compose(&events, &[], 8., &cfg, 3)?;
    assert_eq!(chart.len(), events.len());
    for (left, right) in chart[..6].iter().zip(&chart[8..14]) {
        assert_eq!(left.1, right.1);
    }
    assert_ne!(chart[7].1, chart[15].1);
    Ok(())
}

#[test]
fn fractional_sections_always_tile_the_input_and_have_valid_anchor_bounds() {
    for bpm in [40., 53.7, 99.999, 120., 299.5, 300.] {
        let cfg = Settings {
            bpm,
            offset: -20,
            ..Settings::default()
        };
        for duration in [3., 4.249, 4.25, 7.9998, 1200.] {
            let events = [(0., 1., 11), (0.021, 0.6, 12), (duration - 0.0001, 1., 11)];
            let rows = analyze(&events, &cfg, duration);
            assert_eq!(rows[0].a, 0);
            assert_eq!(rows.last().unwrap().b, (duration * 1000.).round() as u32);
            assert!(rows
                .iter()
                .all(|s| s.b - s.a >= 250 && s.anchor.is_none_or(|ms| (s.a..s.b).contains(&ms))));
            assert!(rows.windows(2).all(|pair| pair[0].b == pair[1].a));
        }
    }
}
