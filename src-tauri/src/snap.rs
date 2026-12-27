//! The editor grid shared by keyboard recording and non-destructive alignment.
use crate::model::Grid;

// Match the editor grid, including the crop origin and manual tempo changes.
// For an early stroke, a negative half step ties towards the later beat.
#[derive(Default)]
pub(crate) struct Snap(Vec<(f64, f64)>, Option<(usize, f64)>);
impl Snap {
    pub(crate) fn valid(divisions: u8) -> bool {
        matches!(divisions, 0 | 1 | 2 | 3 | 4 | 8)
    }

    pub(crate) fn new(origin: f64, grid: &Grid, divisions: u8) -> Self {
        if divisions == 0 {
            return Self::default();
        }
        let step = |tempo: f64| 60. / (tempo * f64::from(divisions));
        let (mut time, mut bar, mut bpm) = (origin, 1, grid.bpm);
        let mut segments = vec![(time, step(bpm))];
        for &(at, next) in &grid.changes {
            time += f64::from(at - bar) * 240. / bpm;
            bar = at;
            bpm = f64::from(next);
            segments.push((time, step(bpm)));
        }
        Self(segments, None)
    }
    pub(crate) fn anchored(mut self, at: Option<u32>) -> Self {
        if let Some(ms) = at {
            let time = f64::from(ms) / 1000.;
            // Change the phase of only the tempo segment containing the anchor.
            self.1 = Some((
                self.0
                    .partition_point(|&(t, _)| t <= time)
                    .saturating_sub(1),
                time,
            ));
        }
        self
    }
    pub(crate) fn nearest(&self, t: f64) -> f64 {
        if self.0.is_empty() {
            return t;
        }
        let index = self.0.partition_point(|&(at, _)| at <= t).saturating_sub(1);
        let (base, step) = self.0[index];
        let origin = self
            .1
            .filter(|(segment, _)| *segment == index)
            .map_or(base, |(_, t)| t);
        origin + ((t - origin) / step + 0.5).floor() * step
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn anchor_is_local_on_both_sides_of_the_reference() {
        let map = Snap::new(
            1.,
            &Grid {
                origin: 1.,
                bpm: 120.,
                changes: vec![(2, 150), (3, 120)],
            },
            1,
        )
        .anchored(Some(3470));
        for (time, expected) in [
            (2.52, 2.5),
            (3.05, 3.07),
            (3.49, 3.47),
            (4.29, 4.27),
            (4.68, 4.6),
        ] {
            assert!((map.nearest(time) - expected).abs() < 1e-8);
        }
    }
    #[test]
    fn snap_follows_crop_and_tempo_changes() {
        let map = Snap::new(
            0.125,
            &Grid {
                origin: 0.125,
                bpm: 120.,
                changes: vec![(2, 150), (3, 60)],
            },
            2,
        );
        for (raw, want) in [
            (0., 0.125),
            (0.353, 0.375),
            (2.121, 2.125),
            (2.301, 2.325),
            (3.715, 3.725),
            (4.15, 4.225),
        ] {
            assert!((map.nearest(raw) - want).abs() < 1e-8, "{raw}");
        }
    }
}
