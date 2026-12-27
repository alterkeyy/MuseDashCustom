//! Time a loaded session without WebView, process startup or audio decoding.
//! Run the same input against two release builds, never a debug/release mix.
use anyhow::{ensure, Context, Result};
use clap::{Parser, ValueEnum};
use serde_json::{json, Value};
use std::{path::PathBuf, sync::atomic::AtomicBool, time::Instant};
use studio::{
    editor::Edit,
    model::Settings,
    session::{Request, Session},
};

#[derive(Parser)]
struct Args {
    project: PathBuf,
    #[arg(value_enum)]
    operation: Operation,
    #[arg(long, default_value_t = 100, value_parser=clap::value_parser!(u32).range(5..=2000))]
    rounds: u32,
}

#[derive(Clone, Copy, ValueEnum)]
enum Operation {
    /// Inspect all three charts using automatic tempo changes.
    Inspect,
    /// Delete the last gesture of chart 3, then undo. Both requests are timed.
    Edit,
}

fn sample<F>(rounds: u32, mut action: F) -> Result<Value>
where
    F: FnMut() -> Result<usize>,
{
    let expected = action()?;
    let mut times = Vec::new();
    for _ in 0..rounds {
        let t = Instant::now();
        let bytes = action()?;
        times.push(t.elapsed().as_secs_f64() * 1000.);
        ensure!(
            bytes == expected,
            "response length changed between repetitions"
        );
    }
    times.sort_by(f64::total_cmp);
    let n = times.len();
    Ok(json!({
        "rounds":n, "bytes_per_round":expected,
        "median_ms":(times[n/2]+times[(n-1)/2])/2.,
        "p95_ms":times[(n*95).div_ceil(100)-1]
    }))
}

fn main() -> Result<()> {
    let args = Args::parse();
    let stop = &AtomicBool::new(false);
    let mut session = Session::default();
    let loaded = session.run(
        Request::Open {
            path: Some(args.project),
            member: None,
            options: Default::default(),
        },
        stop,
    )?;
    let mut cfg: Settings = serde_json::from_value(loaded["settings"].clone())?;
    let count = loaded["charts"]["3"]
        .as_array()
        .context("missing chart")?
        .len();
    let mut send =
        |request| -> Result<usize> { Ok(serde_json::to_vec(&session.run(request, stop)?)?.len()) };
    let result = match args.operation {
        Operation::Inspect => {
            cfg.levels = vec![1, 2, 3];
            cfg.variable = true;
            cfg.pulse = 0;
            ensure!(
                loaded["grids"].as_object().is_some_and(|v| v.is_empty()),
                "use an MDC without saved tempo grids"
            );
            sample(args.rounds, || {
                send(Request::Inspect {
                    settings: Box::new(cfg.clone()),
                })
            })?
        }
        Operation::Edit => {
            let index = count.checked_sub(1).context("empty chart")?;
            sample(args.rounds, || {
                let deletion = send(Request::Edit {
                    guard: true,
                    edit: Edit::Note {
                        level: 3,
                        index: Some(index),
                        value: None,
                    },
                })?;
                Ok(deletion
                    + send(Request::Edit {
                        guard: true,
                        edit: Edit::Undo,
                    })?)
            })?
        }
    };
    println!(
        "{}",
        json!({"seconds":loaded["duration"],"chart_3_gestures":count,"measurements":result})
    );
    Ok(())
}
