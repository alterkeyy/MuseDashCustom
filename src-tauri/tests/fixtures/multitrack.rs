//! Generated independently per test. Nothing is read from a user's library.
use anyhow::Result;
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};
use studio::media;

pub fn create(dir: &Path) -> Result<PathBuf> {
    let path = dir.join("二轨 第一轨静音.mkv");
    let wav = dir.join("source.wav");
    let empty = dir.join("empty.pcm");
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
    Ok(path)
}
