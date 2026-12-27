use super::*;
use crate::model::Grid;

fn options() -> Alignment {
    Alignment {
        level: 3,
        a: 1000,
        b: 6000,
        snap: 4,
        strength: 100,
        tolerance_ms: 40,
        shift_ms: 0,
        anchor_ms: None,
    }
}
fn align(
    edit: &Alignment,
    chart: &[Note],
    locks: &[Window],
    trim: (f64, f64),
) -> Result<(Chart, Summary)> {
    edit.apply(
        chart,
        &Snap::new(0., &Grid::fixed(120.), edit.snap),
        Bounds {
            selection: edit.validate(9., 0)?,
            offset: 0,
            locked: locks,
            duration: 9.,
            trim,
        },
        &AtomicBool::new(false),
    )
}
fn tap(t: f64) -> Note {
    Note::new(t, 11, "01")
}

#[test]
fn grid_tolerance_and_strength_preserve_off_grid_accents() -> Result<()> {
    let mut edit = options();
    let notes = [tap(1.052), tap(1.27), tap(1.48), tap(1.75)];
    edit.strength = 50;
    let (out, s) = align(&edit, &notes, &[], (0., 9.))?;
    assert_eq!((s.selected, s.moved, s.unchanged), (4, 2, 2));
    for (actual, want) in out.iter().zip([1.052, 1.26, 1.49, 1.75]) {
        assert!((actual.0 - want).abs() < 1e-8);
    }
    edit.snap = 0;
    edit.shift_ms = -50;
    let (out, s) = align(&edit, &notes, &[], (0., 9.))?;
    assert_eq!(s.moved, 4);
    for (old, new) in notes.iter().zip(out) {
        assert!((old.0 - new.0 - 0.05).abs() < 1e-9);
    }
    Ok(())
}

#[test]
fn holds_cross_taps_mashes_and_doubles_move_as_complete_gestures() -> Result<()> {
    let edit = options();
    let notes = vec![
        Note::new(1.018, 12, "0F"),
        tap(1.291),
        Note::new(1.913, 12, "0F"),
        Note::new(2.229, 11, "0E"),
        Note::new(2.229, 12, "0E"),
        Note::new(3.012, 11, "0G"),
        Note::new(3.681, 11, "0G"),
        tap(6.011),
    ];
    let (out, s) = align(&edit, &notes, &[], (0., 9.))?;
    assert_eq!((s.moved, s.unchanged), (3, 1));
    assert_eq!(groups(&out)?, groups(&notes)?);
    assert_eq!(out[0].0, 1.);
    assert_eq!(out[3].0, 2.25);
    assert_eq!(out[4].0, 2.25);
    for (a, b) in groups(&notes)? {
        assert!(((out[a].0 - out[b].0) - (notes[a].0 - notes[b].0)).abs() < 1e-9);
        for index in [a, b] {
            assert_eq!(
                (out[index].1, &out[index].2),
                (notes[index].1, &notes[index].2)
            );
        }
    }
    assert_eq!(out.last(), notes.last());
    Ok(())
}

#[test]
fn protected_and_crossing_holds_also_keep_the_taps_they_enclose() -> Result<()> {
    let mut edit = options();
    edit.snap = 0;
    edit.shift_ms = 75;
    let chart = vec![
        Note::new(0.8, 12, "0F"),
        tap(1.1),
        Note::new(1.6, 12, "0F"),
        Note::new(2.0, 12, "0F"),
        tap(2.5),
        Note::new(3.0, 12, "0F"),
        tap(3.97),
        tap(4.55),
        tap(5.96),
    ];
    let (out, s) = align(
        &edit,
        &chart,
        &[Window(2250, 2500), Window(4000, 4300)],
        (0., 9.),
    )?;
    assert_eq!((s.selected, s.protected, s.boundary, s.moved), (6, 3, 2, 1));
    for (i, (a, b)) in chart.iter().zip(out).enumerate() {
        assert_eq!(a == &b, i != 7);
    }
    Ok(())
}

#[test]
fn edits_cannot_cross_export_edges_or_shorten_an_imported_close_gap() -> Result<()> {
    let mut edit = options();
    edit.shift_ms = 40;
    edit.snap = 0;
    let notes = [tap(1.98), tap(2.9), tap(2.93), tap(3.98), tap(4.01)];
    let (out, s) = align(&edit, &notes, &[], (2., 4.))?;
    assert_eq!(s.boundary, 2);
    assert_eq!(out[0], notes[0]);
    assert_eq!(out[3], notes[3]);
    assert!((out[2].0 - out[1].0 - 0.03).abs() < 1e-9);
    let mut moves = [0.015, 0.];
    assert_eq!(
        resolve(
            &notes[1..3],
            &[(0, 0), (1, 1)],
            &mut moves,
            &AtomicBool::new(false)
        )?,
        1
    );
    assert_eq!(moves, [0., 0.]);
    Ok(())
}

#[test]
fn conflicts_revert_both_endpoints_and_propagate_backwards_once() -> Result<()> {
    let notes = [
        Note::new(1., 12, "0F"),
        tap(1.23),
        Note::new(1.5, 12, "0F"),
        tap(1.57),
    ];
    let mut shifts = [0.03, 0.01, 0.];
    let stop = &AtomicBool::new(false);
    assert_eq!(resolve(&notes, &groups(&notes)?, &mut shifts, stop)?, 1);
    assert_eq!(shifts, [0., 0.01, 0.]);
    let notes = (0..10_000)
        .map(|i| tap(f64::from(i) * 0.1))
        .collect::<Vec<_>>();
    let mut shifts = vec![0.07; notes.len()];
    *shifts.last_mut().unwrap() = 0.;
    assert_eq!(resolve(&notes, &groups(&notes)?, &mut shifts, stop)?, 9999);
    assert!(shifts.iter().all(|d| *d == 0.));
    assert!(resolve(
        &notes,
        &groups(&notes)?,
        &mut shifts,
        &AtomicBool::new(true)
    )
    .is_err());
    Ok(())
}

#[test]
fn custom_anchor_cannot_escape_selection_or_survive_disabled_snap() {
    let mut edit = options();
    edit.anchor_ms = Some(edit.b);
    assert!(edit.validate(9., 0).is_err());
    edit.anchor_ms = Some(edit.a);
    assert!(edit.validate(9., 0).is_ok());
    edit.snap = 0;
    assert!(edit.validate(9., 0).is_err());
}
