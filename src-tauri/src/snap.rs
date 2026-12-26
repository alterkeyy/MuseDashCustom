//! The editor grid shared by keyboard recording and non-destructive alignment.
use crate::model::Grid;

// Match the editor grid, including the crop origin and manual tempo changes.
// For an early stroke, a negative half step ties towards the later beat.
#[derive(Default)]
pub(crate) struct Snap(Vec<(f64, f64)>);
impl Snap {
    pub(crate) fn valid(divisions: u8) -> bool {
        matches!(divisions, 0 | 1 | 2 | 3 | 4 | 8)
    }

    pub(crate) fn new(origin: f64, grid: &Grid, divisions: u8) -> Self {
        if divisions == 0 {
            return Self(vec![]);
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
        Self(segments)
    }
    pub(crate) fn nearest(&self, t: f64) -> f64 {
        if self.0.is_empty() {
            return t;
        }
        let index = self.0.partition_point(|&(at, _)| at <= t).saturating_sub(1);
        let (origin, step) = self.0[index];
        origin + ((t - origin) / step + 0.5).floor() * step
    }
}

#[cfg(test)]
mod tests {
    use super::*;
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
