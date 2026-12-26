//! Workload counts logical gestures. They are not scores or hit judgments.
use anyhow::Result;
use serde_json::json;
use studio::{document::profile, model::Note};

#[test]
fn holds_release_a_lane_while_doubles_count_against_both() -> Result<()> {
    let chart = [
        Note::new(0., 11, "0F"),
        Note::new(0.25, 12, "01"),
        Note::new(0.5, 12, "04"),
        Note::new(0.75, 12, "01"),
        Note::new(1., 11, "0F"),
        Note::new(1.125, 11, "0E"),
        Note::new(1.125, 12, "0E"),
        Note::new(1.5, 12, "0G"),
        Note::new(1.875, 12, "0G"),
        Note::new(2., 11, "01"),
        Note::new(5., 12, "04"),
    ];
    let stats = profile(&chart)?;
    assert_eq!(stats["objects"], 8);
    assert_eq!(stats["peak_groups"], 6);
    assert_eq!(stats["gap_seconds"], 3.);
    assert_eq!(stats["gap_at"], 2.);
    assert_eq!(stats["buckets"], json!([6, 1, 1]));
    assert_eq!(stats["air_groups"], 3);
    assert_eq!(stats["ground_groups"], 6);
    assert_eq!(stats["hold_seconds"], 1.);
    assert_eq!(stats["mash_seconds"], 0.375);
    assert_eq!(stats["cross_taps"], 3);
    assert_eq!(
        stats["min_lane_gap"],
        json!({"lane":11,"at":1.0,"next":1.125,"seconds":0.125})
    );
    assert_eq!(stats["dense"], json!({"at":0.0,"seconds":0.75,"groups":4}));
    Ok(())
}

#[test]
fn sparse_charts_keep_empty_bins_and_report_missing_metrics_honestly() -> Result<()> {
    let stats = profile(&[Note::new(0.1, 11, "01"), Note::new(6.5, 12, "01")])?;
    assert_eq!(stats["buckets"], json!([1, 0, 0, 1]));
    assert_eq!(stats["dense"], json!(null));
    assert_eq!(stats["min_lane_gap"], json!(null));
    assert_eq!(stats["cross_taps"], 0);
    assert_eq!(profile(&[])?["buckets"], json!([]));
    Ok(())
}

#[test]
fn sliding_peak_can_cross_absolute_bin_boundaries() -> Result<()> {
    let stats = profile(&[
        Note::new(1.7, 11, "01"),
        Note::new(1.9, 12, "01"),
        Note::new(2.1, 11, "01"),
        Note::new(2.3, 12, "01"),
        Note::new(3.7, 11, "01"),
    ])?;
    assert_eq!(stats["buckets"], json!([2, 3]));
    assert_eq!(stats["peak_groups"], 4);
    assert_eq!(stats["peak_at"], 1.7);
    assert_eq!(stats["dense"]["groups"], 4);
    assert_eq!(stats["min_lane_gap"]["lane"], 11);
    Ok(())
}

#[test]
fn very_large_times_do_not_allocate_unbounded_overviews() {
    assert!(profile(&[Note::new(1e40, 11, "01")]).is_err());
}
