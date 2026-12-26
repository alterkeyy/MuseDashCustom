//! A new practice album must stay in sync after rate conversion and repetition.
use anyhow::{Context, Result};
use serde_json::{json, Value};
use std::{fs, path::Path, process::Command, sync::atomic::AtomicBool};
use studio::{
    archive, bms,
    document::{check_album, practice::Practice, Document},
    dsp::RATE,
    media,
    model::{groups, Note},
    session::Session,
};

fn clicks(dir: &Path) -> Result<Document> {
    const FREQ: usize = 44100;
    let input = dir.join("clicks.wav");
    let mut out = hound::WavWriter::create(
        &input,
        hound::WavSpec {
            channels: 1,
            sample_rate: FREQ as u32,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        },
    )?;
    let mut samples = vec![0i16; FREQ * 8];
    for at_ms in [200, 1853, 2731, 4563, 6201, 7000] {
        let pos = (at_ms * FREQ + 500) / 1000;
        samples[pos..pos + 115].fill(19000);
    }
    for s in samples {
        out.write_sample(s)?;
    }
    out.finalize()?;
    let mut doc = Document::open(
        Some(&input),
        None,
        &media::Import {
            manual_bpm: 120.,
            ..Default::default()
        },
        &AtomicBool::new(false),
    )?;
    doc.project.charts.insert(
        3,
        vec![
            Note::new(1.853, 11, "0E"),
            Note::new(1.853, 12, "0E"),
            Note::new(2.731, 11, "0F"),
            Note::new(4.563, 12, "01"),
            Note::new(6.201, 11, "0F"),
        ],
    );
    Ok(doc)
}

#[test]
fn encoded_audio_and_chart_follow_the_same_sample_clock_across_repeats() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let doc = clicks(dir.path())?;
    let stop = &AtomicBool::new(false);
    let original = fs::read(doc.music())?;
    let mut max_error = 0.0_f64;
    for (speed, repeats) in [(50, 3), (83, 5), (100, 1), (125, 8)] {
        let spec = Practice {
            a: 1453,
            b: 6731,
            speed,
            repeats,
            gap_ms: 547,
            level: 3,
        };
        let plan = spec.prepare(&doc, &doc.project.settings, stop)?;
        let out = dir.path().join(format!("run-{speed}.mdm"));
        let result = plan
            .write(&out, archive::Publish::New, stop)
            .with_context(|| format!("render {speed}% x{repeats}"))?;
        let checked = check_album(&out, true, stop)?;
        assert_eq!(checked["charts"]["3"]["objects"], 3 * u32::from(repeats));
        assert_eq!(checked["charts"].as_object().unwrap().len(), 1);
        assert_eq!(result["groups"], checked["charts"]["3"]["objects"]);
        let mut zip = archive::open(&out, false)?;
        let path = dir.path().join("render.ogg");
        fs::write(&path, archive::bytes(&mut zip, "music.ogg")?)?;
        let samples = media::samples(&path, stop)?;
        let mut cfg = doc.project.settings.clone();
        cfg.title = result["title"].as_str().unwrap().into();
        cfg.bpm = result["bpm"].as_f64().unwrap();
        let (notes, _) = bms::decode(&archive::bytes(&mut zip, "map3.bms")?, &cfg, 3)?;
        let period =
            result["clip_seconds"].as_f64().unwrap() + result["rest_seconds"].as_f64().unwrap();
        let expected = 2. + period * f64::from(repeats);
        assert!((samples.len() as f64 / RATE as f64 - expected).abs() < 0.01);
        assert!(samples[..RATE * 2].iter().all(|s| s.abs() < 0.001));
        for (pass, row) in notes.chunks_exact(5).enumerate() {
            let start = 2. + pass as f64 * period;
            assert_eq!(groups(row)?.len(), 3);
            assert_eq!(row[0].0, row[1].0);
            assert_eq!(row[2].2, "0F");
            assert_eq!(row[4].2, "0F");
            for (index, ms) in [(0, 1853), (2, 2731), (3, 4563), (4, 6201)] {
                let t = start + f64::from(ms - 1453) / (10. * f64::from(speed));
                let lo = ((t - 0.03) * RATE as f64).round() as usize;
                let hi = ((t + 0.03) * RATE as f64).round() as usize;
                let first = samples[lo..hi]
                    .iter()
                    .position(|v| v.abs() > 0.1)
                    .with_context(|| format!("no click speed={speed} pass={pass} expected={t}"))?;
                let at = (lo + first) as f64 / RATE as f64;
                max_error = max_error.max((at - t).abs());
                assert!((at - t).abs() < 0.003, "{speed} {pass} {t} {at}");
                assert!(
                    (row[index].0 - t).abs() <= 60. / cfg.bpm / 96. + 0.0002,
                    "quantized {t} vs {}",
                    row[index].0
                );
            }
            let rest = ((start + period - 0.37) * RATE as f64) as usize;
            assert!(samples[rest..rest + RATE / 5]
                .iter()
                .all(|s| s.abs() < 0.001));
        }
    }
    eprintln!(
        "68 source attacks, maximum decoded time error {:.3} ms",
        max_error * 1000.
    );
    assert_eq!(fs::read(doc.music())?, original);
    Ok(())
}

fn send(s: &mut Session, v: Value) -> Result<Value> {
    s.run(serde_json::from_value(v)?, &AtomicBool::new(false))
}

#[test]
fn preview_confirm_cancel_and_export_keep_the_editor_intact() -> Result<()> {
    let mut s = Session::default();
    let base = send(&mut s, json!({"type":"open","path":null}))?;
    let stop = &AtomicBool::new(false);
    let temp = tempfile::tempdir()?;
    let out = temp.path().join("练习.mdm");
    let settings = &base["settings"];
    let spec = json!({"level":3,"a":4270,"b":9000,"speed":90,"gapMs":700,"repeats":3});
    let mut action = json!({"type":"practice","settings":settings,"spec":spec});
    let preview = send(&mut s, action.clone())?;
    assert_eq!(preview["omitted_ranges"], 1);
    let clip = s.practice_audio(
        serde_json::from_value(spec)?,
        &serde_json::from_value(settings.clone())?,
        stop,
    )?;
    let path = temp.path().join("audition.ogg");
    fs::write(&path, clip)?;
    assert!((media::decode_duration(&path, stop)? - 8.).abs() < 0.05);
    action["path"] = json!(out);
    fs::write(&out, "prior")?;
    assert_eq!(send(&mut s, action.clone())?["confirm_overwrite"], true);
    fs::write(&out, "external change")?;
    action["overwrite"] = true.into();
    assert!(send(&mut s, action.clone()).is_err());
    assert_eq!(fs::read(&out)?, b"external change");
    action["overwrite"] = false.into();
    let second = temp.path().join("independent.mdm");
    action["path"] = json!(second);
    assert!(s
        .run(
            serde_json::from_value(action.clone())?,
            &AtomicBool::new(true)
        )
        .is_err());
    assert!(!second.exists());
    let written = send(&mut s, action)?;
    assert_eq!(written, preview);
    assert_eq!(
        check_album(&second, true, stop)?["charts"]["3"]["objects"],
        written["groups"]
    );
    let status = send(&mut s, json!({"type":"inspect","settings":settings}))?;
    assert_eq!(status["title"], "Orbit");
    assert_eq!(
        status["charts"]["3"]["objects"],
        base["charts"]["3"].as_array().unwrap().len()
    );
    assert!(send(&mut s, json!({"type":"edit","edit":{"op":"undo"}})).is_err());
    Ok(())
}

#[test]
fn headless_practice_dry_run_matches_written_package_and_never_overwrites_input() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let doc = clicks(dir.path())?;
    let project = dir.path().join("edit.mdc");
    let target = dir.path().join("practice.mdm");
    let stop = &AtomicBool::new(false);
    doc.write(&project, false, stop)?;
    let run = |dry: bool| {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_mdc"));
        cmd.arg("practice").arg(&project).args([
            "--range",
            "0:01.453",
            "0:06.731",
            "--speed",
            "83",
            "--repeats",
            "3",
            "--level",
            "3",
            "--gap-ms",
            "420",
            "--json",
        ]);
        if dry {
            cmd.arg("--dry-run");
        } else {
            cmd.arg("-o").arg(&target);
        }
        cmd.output()
    };
    let prior = fs::read(&project)?;
    let dry = run(true)?;
    assert!(
        dry.status.success(),
        "{}",
        String::from_utf8_lossy(&dry.stderr)
    );
    assert!(!target.exists());
    let result = run(false)?;
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    assert_eq!(
        serde_json::from_slice::<Value>(&dry.stdout)?,
        serde_json::from_slice::<Value>(&result.stdout)?
    );
    assert!(!run(false)?.status.success());
    assert_eq!(fs::read(&project)?, prior);
    Ok(())
}

#[test]
fn capacity_is_checked_before_rendering_and_a_draft_must_be_resolved() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let mut doc = clicks(dir.path())?;
    let stop = &AtomicBool::new(false);
    // In-memory capacity fixture only. No audio is rendered by prepare().
    doc.duration = 180.;
    doc.project.settings.bpm = 240.;
    doc.project
        .charts
        .get_mut(&3)
        .unwrap()
        .push(Note::new(179.2, 12, "01"));
    let spec = Practice {
        a: 0,
        b: 180000,
        repeats: 6,
        speed: 100,
        gap_ms: 1000,
        level: 3,
    };
    let error = spec
        .prepare(&doc, &doc.project.settings, stop)
        .err()
        .context("expected 999-bar guard")?;
    assert!(error.to_string().contains("999"), "{error}");
    let short = Practice { repeats: 2, ..spec };
    let plan = short.prepare(&doc, &doc.project.settings, stop)?;
    assert!(plan.summary["title"].as_str().unwrap().contains("大师练习"));
    let mut draft = doc.project.settings.clone();
    draft.unapplied = true;
    assert!(short.prepare(&doc, &draft, stop).is_err());
    assert!(short
        .prepare(&doc, &doc.project.settings, &AtomicBool::new(true))
        .is_err());
    Ok(())
}

#[test]
fn peak_shortcut_matches_desktop_review_and_an_explicit_practice_range() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let input = dir.path().join("peak.mdc");
    let mut doc = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    doc.project.settings.start = 2.5;
    doc.project.settings.end = 19.25;
    doc.project.settings.variable = true;
    doc.project.grids.insert(
        3,
        studio::model::Grid {
            bpm: 120.,
            origin: 2.5,
            changes: vec![(4, 132)],
        },
    );
    doc.write(&input, false, &AtomicBool::new(false))?;
    let mut session = Session::default();
    let current = send(&mut session, json!({"type":"open","path":input}))?;
    let stats = send(
        &mut session,
        json!({"type":"inspect","settings":current["settings"]}),
    )?;
    let row = &stats["charts"]["3"];
    let (a, b): (u32, u32) = serde_json::from_value(row["practice_range_ms"].clone())?;
    let peak = 2.5 + row["peak_at"].as_f64().unwrap();
    assert!(a >= 2500 && b <= 19250 && b - a >= 6000);
    assert!(f64::from(a) / 1000. <= peak && f64::from(b) / 1000. > peak);
    let run = |args: &[&str]| {
        Command::new(env!("CARGO_BIN_EXE_mdc"))
            .arg("practice")
            .arg(&input)
            .args(["--level", "3", "--dry-run", "--json"])
            .args(args)
            .output()
    };
    let auto = run(&["--peak"])?;
    assert!(
        auto.status.success(),
        "{}",
        String::from_utf8_lossy(&auto.stderr)
    );
    let manual = run(&[
        "--range",
        &(f64::from(a) / 1000.).to_string(),
        &(f64::from(b) / 1000.).to_string(),
    ])?;
    assert!(manual.status.success());
    assert_eq!(auto.stdout, manual.stdout);
    let plan: Value = serde_json::from_slice(&auto.stdout)?;
    assert_eq!(plan["start_ms"], a);
    assert_eq!(plan["end_ms"], b);
    assert!(!run(&[])?.status.success());
    assert!(!run(&["--peak", "--range", "2", "5"])?.status.success());
    Ok(())
}
