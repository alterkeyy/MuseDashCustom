use anyhow::Result;
use std::sync::atomic::AtomicBool;
#[path = "fixtures/multitrack.rs"]
mod multitrack;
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
    let path = multitrack::create(temp.path())?;
    let stop = &AtomicBool::new(false);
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

#[test]
fn delayed_video_track_uses_requested_audio_length_and_file_seek_time() -> Result<()> {
    // Video covers [0, 12], the second audio track only [2.5, 7.5].
    // Requesting the first three seconds of actual sound should not cut the
    // selection to the 500ms left before the video's three-second mark.
    let dir = tempfile::tempdir()?;
    let video = dir.path().join("延迟第二轨 影音.mov");
    let status = std::process::Command::new("ffmpeg")
        .args([
            "-v",
            "error",
            "-nostdin",
            "-f",
            "lavfi",
            "-i",
            "color=black:s=64x64:r=5:d=12",
            "-f",
            "lavfi",
            "-i",
            "anullsrc=r=44100:cl=stereo:d=12",
            "-itsoffset",
            "2.5",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=5:sample_rate=44100",
            "-map",
            "0:v",
            "-map",
            "1:a",
            "-map",
            "2:a",
            "-c:v",
            "mpeg4",
            "-c:a",
            "pcm_s16le",
            "-metadata:s:a:1",
            "language=zho",
        ])
        .arg(&video)
        .status()?;
    assert!(status.success());
    let stop = &AtomicBool::new(false);
    let scan = std::process::Command::new(env!("CARGO_BIN_EXE_mdc"))
        .arg("probe")
        .arg(&video)
        .arg("--json")
        .output()?;
    assert!(scan.status.success());
    let info = serde_json::from_slice::<serde_json::Value>(&scan.stdout)?;
    assert_eq!(info["tracks"].as_array().unwrap().len(), 2);
    assert_eq!(info["duration"], 12.);
    assert_eq!(info["track_info"][1]["start"], 2.5);
    assert_eq!(info["track_info"][1]["duration"], 5.);
    for (start, length, expected) in [(0., 3., 3.), (1., 3., 3.), (0., 0., 5.), (4., 0., 3.5)] {
        let temp = tempfile::tempdir()?;
        let options = Import {
            track: 2,
            start,
            length,
            ..Default::default()
        };
        media::convert(&video, temp.path(), &options, stop)?;
        let seconds = media::decode_duration(&temp.path().join("music.ogg"), stop)?;
        assert!(
            (seconds - expected).abs() < 0.02,
            "file seek {start}, length {length}, decoded {seconds}"
        );
    }
    Ok(())
}

#[test]
fn audition_is_bounded_cancellable_and_does_not_write_into_the_media_folder() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let movie = multitrack::create(dir.path())?;
    let before = std::fs::read(&movie)?;
    let entries = || std::fs::read_dir(dir.path()).unwrap().count();
    let count = entries();
    let stop = &AtomicBool::new(false);
    let out = tempfile::tempdir()?;
    for (track, start, length, want) in [
        (1, 0., 0., 8.),
        (2, 2., 0., 8.),
        (2, 1., 3., 3.),
        (2, 8., 8., 4.),
    ] {
        let clip = media::preview_input(&movie, track, start, length, stop)?;
        assert!(clip.starts_with(b"OggS"));
        let target = out.path().join("preview.ogg");
        std::fs::write(&target, clip)?;
        let measured = media::decode_duration(&target, stop)?;
        assert!(
            (measured - want).abs() < 0.05,
            "{track} {start} {length} {measured}"
        );
    }
    for (track, start, length) in [
        (0, 0., 0.),
        (3, 0., 0.),
        (2, 30., 0.),
        (2, -1., 0.),
        (2, 0., 2.),
    ] {
        assert!(media::preview_input(&movie, track, start, length, stop).is_err());
    }
    assert!(
        media::preview_input(&movie, 2, 0., 0., &AtomicBool::new(true))
            .unwrap_err()
            .to_string()
            .contains("取消")
    );
    assert_eq!(std::fs::read(movie)?, before);
    assert_eq!(entries(), count);
    Ok(())
}
