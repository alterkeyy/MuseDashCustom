use anyhow::Result;
use std::{fs, process::Command, sync::atomic::AtomicBool};
use studio::{
    document::Document,
    media::{self, Import},
};

#[test]
fn reject_invalid_import_options_before_probing_or_decoding() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let missing = temp.path().join("missing.wav");
    for (key, value, message) in [
        ("track", "0", "音轨"),
        ("length", "2.9", "片段"),
        ("length", "1200.1", "片段"),
        ("start", "-1", "片段"),
        ("manual_bpm", "37", "速度"),
        ("manual_bpm", "300.1", "速度"),
        ("stem", r#""unknown""#, "分轨"),
        ("device", r#""invalid""#, "设备"),
    ] {
        let mut options = serde_json::json!({});
        options[key] = serde_json::from_str(value)?;
        let error = media::convert(
            &missing,
            temp.path(),
            &serde_json::from_value(options)?,
            &AtomicBool::new(false),
        )
        .unwrap_err();
        assert!(
            error.to_string().contains(message),
            "{key} {value}: {error}"
        );
    }
    let opt = Import {
        stem: "bass".into(),
        manual_bpm: 120.,
        ..Import::default()
    };
    assert!(
        media::convert(&missing, temp.path(), &opt, &AtomicBool::new(false))
            .unwrap_err()
            .to_string()
            .contains("关闭手动")
    );
    assert!(!temp.path().join("music.ogg").exists());
    Ok(())
}

#[test]
fn silent_first_track_can_be_replaced_and_clipped_using_the_second_track() -> Result<()> {
    let temp = tempfile::tempdir()?;
    let path = temp.path().join("二轨 第一轨静音.mkv");
    let wav = temp.path().join("source.wav");
    let empty = temp.path().join("empty.pcm");
    let stop = &AtomicBool::new(false);
    media::demo(&wav)?;
    fs::File::create(&empty)?.set_len(44100 * 2 * 12)?;
    let status = Command::new("ffmpeg")
        .args([
            "-v", "error", "-nostdin", "-f", "s16le", "-ar", "44100", "-ac", "1", "-i",
        ])
        .arg(empty)
        .arg("-i")
        .arg(wav)
        .args([
            "-map",
            "0:a",
            "-map",
            "1:a",
            "-c:a",
            "flac",
            "-metadata",
            "artist=Studio",
            "-metadata:s:a:0",
            "title=Silent",
            "-metadata:s:a:1",
            "title=Orbit Two",
            "-t",
            "12",
        ])
        .arg(&path)
        .status()?;
    assert!(status.success());
    let info = media::probe(&path, stop)?;
    assert_eq!(info.tracks.len(), 2);
    assert!(info.tracks[1].contains("Orbit Two"));
    assert!(info.duration.is_some_and(|v| (v - 12.).abs() < 0.1));
    assert!(Document::open(Some(&path), None, &Import::default(), stop)
        .err()
        .expect("silent track")
        .to_string()
        .contains("静音"));
    let options = Import {
        track: 2,
        manual_bpm: 125.,
        start: 2.,
        length: 6.,
        ..Default::default()
    };
    let doc = Document::open(Some(&path), None, &options, stop)?;
    assert_eq!(doc.project.settings.title, "Orbit Two");
    assert_eq!(doc.project.settings.author, "Studio");
    assert_eq!(doc.project.settings.bpm, 125.);
    assert!((doc.duration - 6.).abs() < 0.05);
    assert_eq!(doc.project.settings.pulse, 1);
    assert!(doc.project.charts.values().all(|n| !n.is_empty()));
    Ok(())
}
