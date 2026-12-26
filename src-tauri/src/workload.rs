//! Describe the encoded gestures, not the unquantized candidates. Counts and
//! intervals are editing aids, not a prediction of player skill or judgments.
use crate::{
    bms::MAX_BARS,
    model::{groups, Note},
};
use anyhow::{ensure, Result};
use serde::Serialize;
use serde_json::{json, Value};
use std::collections::BTreeMap;

const EPS: f64 = 1e-10;
const WINDOW: f64 = 2.;
const DENSE_STEP: f64 = 0.25;

#[derive(Serialize)]
struct LaneGap {
    lane: u8,
    at: f64,
    next: f64,
    seconds: f64,
}

#[derive(Serialize)]
struct Run {
    at: f64,
    groups: usize,
    seconds: f64,
}

#[derive(Default)]
struct Tracks {
    counts: [usize; 2],
    released: [Option<f64>; 2],
    closest: Option<LaneGap>,
}

impl Tracks {
    fn observe(&mut self, lane: u8, start: f64, end: f64) {
        let index = (lane - 11) as usize;
        self.counts[index] += 1;
        if let Some(previous) = self.released[index] {
            let seconds = start - previous;
            if self
                .closest
                .as_ref()
                .is_none_or(|gap| seconds + EPS < gap.seconds)
            {
                self.closest = Some(LaneGap {
                    lane,
                    at: previous,
                    next: start,
                    seconds,
                });
            }
        }
        self.released[index] = Some(end);
    }
}

pub fn profile(chart: &[Note]) -> Result<Value> {
    let logical = groups(chart)?;
    let mut count = BTreeMap::new();
    let (mut first, mut peak, mut peak_at, mut gap, mut gap_at) = (0, 0, 0., 0., 0.);
    let mut last = None::<f64>;
    let mut tracks = Tracks::default();
    let mut dense: Option<Run> = None;
    let mut streak = 0;
    let mut bins: Vec<u16> = vec![];
    let mut hold_until = f64::NEG_INFINITY;
    let (mut hold, mut mash, mut cross) = (0., 0., 0usize);
    for (i, &(a, b)) in logical.iter().enumerate() {
        let Note(t, lane, ref code) = chart[a];
        let end = chart[b].0;
        *count.entry(code).or_insert(0) += 1;
        // Absolute bins support the overview. The sliding maximum below can
        // straddle two bins and must not be replaced by their maximum.
        let bin = (t / WINDOW).floor() as usize;
        // At the minimum supported 40 BPM a 4/4 bar spans six seconds.
        // Reject hostile timestamps before using them to grow the vector.
        ensure!(bin <= MAX_BARS * 3, "谱面时长超出可分析范围");
        if bins.len() <= bin {
            bins.resize(bin + 1, 0);
        }
        bins[bin] += 1;
        while first < i && chart[logical[first].0].0 <= t - WINDOW + EPS {
            first += 1;
        }
        if i + 1 - first > peak {
            peak = i + 1 - first;
            peak_at = chart[logical[first].0].0;
        }
        if let Some(prev) = last {
            if t - prev > gap {
                gap = t - prev;
                gap_at = prev;
            }
        }
        last = Some(last.unwrap_or(0.).max(end));

        tracks.observe(lane, t, end);
        match code.as_str() {
            "0E" => tracks.observe(12, t, t),
            "0F" => {
                hold += end - t;
                hold_until = end;
            }
            "0G" => mash += end - t,
            _ if t < hold_until => cross += 1,
            _ => {}
        }
        if i > 0 && t - chart[logical[i - 1].0].0 > DENSE_STEP + EPS {
            streak = i;
        }
        let length = i + 1 - streak;
        if length >= 4 {
            let at = chart[logical[streak].0].0;
            let seconds = t - at;
            if dense.as_ref().is_none_or(|run| {
                seconds > run.seconds + EPS
                    || ((seconds - run.seconds).abs() <= EPS && length > run.groups)
            }) {
                dense = Some(Run {
                    at,
                    groups: length,
                    seconds,
                });
            }
        }
    }
    Ok(json!({
        "events":chart.len(), "objects":logical.len(),"types":count,
        "peak_groups":peak, "peak_at":peak_at,"gap_seconds":gap,"gap_at":gap_at,
        "buckets":bins,"bucket_seconds":WINDOW,
        "air_groups":tracks.counts[0],"ground_groups":tracks.counts[1],
        "min_lane_gap":tracks.closest,"dense":dense,
        "hold_seconds":hold,"mash_seconds":mash,"cross_taps":cross
    }))
}
