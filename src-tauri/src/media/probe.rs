//! Metadata is advisory. Decoded samples determine all edit and export times.
use super::{program, run};
use anyhow::{ensure, Context, Result};
use serde::Serialize;
use serde_json::Value;
use std::{path::Path, sync::atomic::AtomicBool};

#[derive(Default, Debug, Clone, Serialize)]
pub struct Tags {
    pub title: String,
    pub artist: String,
    pub duration: Option<f64>,
    pub tracks: Vec<String>,
    pub cover: Option<u64>,
}

pub fn probe(src: &Path, stop: &AtomicBool) -> Result<Tags> {
    probe_track(src, 1, stop)
}

pub(super) fn probe_track(src: &Path, track: u16, stop: &AtomicBool) -> Result<Tags> {
    let src = src.canonicalize().context("找不到本地文件")?;
    ensure!(src.is_file(), "请选择普通文件");
    let entries = concat!(
        "format=duration:format_tags=title,artist:stream_tags=title,artist,language:",
        "stream=index,codec_type,codec_name,channels,sample_rate:stream_disposition=attached_pic"
    );
    let bytes = run(
        program("ffprobe")
            .args([
                "-v",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-show_entries",
                entries,
                "-of",
                "json",
            ])
            .arg(src),
        12,
        stop,
    )?;
    Ok(parse(&serde_json::from_slice(&bytes)?, track))
}

fn tag(values: &Value, key: &str) -> String {
    values
        .as_object()
        .and_then(|o| o.iter().find(|(k, _)| k.eq_ignore_ascii_case(key)))
        .and_then(|(_, v)| v.as_str())
        .unwrap_or("")
        .trim()
        .chars()
        .take(150)
        .collect()
}

fn track_name(stream: &Value, number: usize, title: &str) -> String {
    let mut fields = vec![number.to_string(), title.to_owned()];
    let lang = tag(&stream["tags"], "language");
    if !lang.eq_ignore_ascii_case("und") {
        fields.push(lang);
    }
    fields.push(tag(stream, "codec_name").to_ascii_uppercase());
    if let Some(channels) = stream["channels"].as_u64().filter(|n| *n > 0) {
        fields.push(format!("{channels} 声道"));
    }
    if let Some(rate) = stream["sample_rate"]
        .as_str()
        .and_then(|s| s.parse::<u32>().ok())
        .filter(|n| *n > 0)
    {
        fields.push(format!("{} kHz", rate as f64 / 1000.));
    }
    fields.retain(|v| !v.is_empty());
    fields.join(" · ")
}

fn parse(info: &Value, track: u16) -> Tags {
    let format = &info["format"];
    let duration = &format["duration"];
    let mut tags = Tags {
        title: tag(&format["tags"], "title"),
        artist: tag(&format["tags"], "artist"),
        duration: duration
            .as_f64()
            .or_else(|| duration.as_str()?.parse().ok())
            .filter(|v| (0.0..1e12).contains(v) && *v > 0.),
        ..Default::default()
    };
    if let Some(streams) = info["streams"].as_array() {
        for stream in streams {
            if stream["codec_type"] == "audio" {
                let title = tag(&stream["tags"], "title");
                let artist = tag(&stream["tags"], "artist");
                tags.tracks
                    .push(track_name(stream, tags.tracks.len() + 1, &title));
                if tags.tracks.len() == track as usize {
                    if !title.is_empty() {
                        tags.title = title;
                    }
                    if !artist.is_empty() {
                        tags.artist = artist;
                    }
                }
            } else if stream["disposition"]["attached_pic"] == 1
                && matches!(
                    stream["codec_name"].as_str(),
                    Some("mjpeg" | "png" | "webp")
                )
                && tags.cover.is_none()
            {
                tags.cover = stream["index"].as_u64();
            }
        }
    }
    tags
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn audio_track_numbers_ignore_video_and_cover_indexes() {
        let mut input = json!({
            "format":{"duration":"47.125","tags":{"artist":"album","TITLE":"global"}},
            "streams":[
                {"codec_type":"video","index":0},
                {"codec_type":"audio","index":1,"codec_name":"mp3","tags":{"language":"und"}},
                {"codec_type":"video","index":2,"codec_name":"png","disposition":{"attached_pic":1}},
                {"codec_type":"audio","index":3,"codec_name":"vorbis","channels":2,"sample_rate":"44100",
                "tags":{"TiTle":"  第二轨 ","ARTIST":"artist", "LANGUAGE":"zho"}}
            ]
        });
        let tags = parse(&input, 2);
        assert_eq!(
            tags.tracks,
            ["1 · MP3", "2 · 第二轨 · zho · VORBIS · 2 声道 · 44.1 kHz"]
        );
        assert_eq!(tags.cover, Some(2));
        assert_eq!(tags.artist, "artist");
        assert_eq!(tags.title, "第二轨");
        assert_eq!(tags.duration, Some(47.125));
        for invalid in [
            json!("NaN"),
            json!("N/A"),
            json!(-1),
            json!(0),
            json!("1e78"),
            Value::Null,
        ] {
            input["format"]["duration"] = invalid;
            let tags = parse(&input, 1);
            assert_eq!(tags.duration, None);
            assert_eq!(tags.title, "global");
            assert_eq!(tags.artist, "album");
        }
    }
}
