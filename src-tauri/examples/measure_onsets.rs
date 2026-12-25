//! Test-only bridge to scripts/measure_onsets.py. Input is little-endian mono f32.
use anyhow::{ensure, Result};
use std::{
    io::{self, Read},
    sync::atomic::AtomicBool,
};
use studio::dsp;

fn main() -> Result<()> {
    let limit = (dsp::RATE * 1200 * 4) as u64;
    let mut raw = vec![];
    io::stdin().take(limit + 1).read_to_end(&mut raw)?;
    ensure!(
        raw.len() as u64 <= limit && raw.len().is_multiple_of(4),
        "PCM length"
    );
    let samples: Vec<_> = raw
        .chunks_exact(4)
        .map(|v| f32::from_le_bytes(v.try_into().unwrap()))
        .collect();
    drop(raw);
    let data = dsp::analyze(&samples, &AtomicBool::new(false))?;
    println!("{}", serde_json::to_string(&data)?);
    Ok(())
}
