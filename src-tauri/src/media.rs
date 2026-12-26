//! Bounded local media processing. Never invoke a shell or stream user paths to a server.
use crate::dsp::RATE;
use crate::model::Settings;
use anyhow::{bail, ensure, Context, Result};
use image::{ImageFormat, ImageReader, Rgb, RgbImage};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::{
    f64::consts::TAU,
    fs,
    io::{Cursor, Read, Seek},
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::atomic::{AtomicBool, Ordering},
    time::{Duration, Instant},
};

#[derive(Clone, Serialize, Deserialize, Debug)]
#[serde(default)]
pub struct Import {
    pub track: u16,
    pub start: f64,
    pub length: f64,
    pub manual_bpm: f64,
    pub stem: String,
    pub device: String,
}
impl Default for Import {
    fn default() -> Self {
        Self {
            track: 1,
            start: 0.,
            length: 0.,
            manual_bpm: 0.,
            stem: "mix".into(),
            device: "auto".into(),
        }
    }
}
#[derive(Default, Debug, Clone, Serialize)]
pub struct Tags {
    pub title: String,
    pub artist: String,
    pub tracks: Vec<String>,
    pub cover: Option<u64>,
}

pub fn checkpoint(stop: &AtomicBool) -> Result<()> {
    ensure!(!stop.load(Ordering::Relaxed), "任务已取消");
    Ok(())
}
pub(crate) fn program(name: &str) -> Command {
    let candidate = std::env::current_exe()
        .ok()
        .map(|p| p.with_file_name(format!("{name}{}", std::env::consts::EXE_SUFFIX)));
    let cmd = Command::new(
        candidate
            .filter(|p| p.is_file())
            .unwrap_or_else(|| PathBuf::from(name)),
    );
    #[cfg(windows)]
    let cmd = {
        use std::os::windows::process::CommandExt;
        let mut cmd = cmd;
        cmd.creation_flags(0x08000000);
        cmd
    };
    cmd
}
pub(crate) fn run(cmd: &mut Command, secs: u64, stop: &AtomicBool) -> Result<Vec<u8>> {
    checkpoint(stop)?;
    let mut output = tempfile::tempfile()?;
    let mut errors = tempfile::tempfile()?;
    let name = Path::new(cmd.get_program())
        .file_name()
        .unwrap_or_default()
        .to_string_lossy()
        .into_owned();
    let mut child = cmd
        .stdin(Stdio::null())
        .stdout(output.try_clone()?)
        .stderr(errors.try_clone()?)
        .spawn()
        .with_context(|| format!("无法启动 {name}，请检查 PATH"))?;
    let start = Instant::now();
    loop {
        if stop.load(Ordering::Relaxed) || start.elapsed() > Duration::from_secs(secs) {
            let _ = child.kill();
            let _ = child.wait();
            checkpoint(stop)?;
            bail!("{name} 运行超时");
        }
        match child.try_wait() {
            Ok(Some(status)) => {
                if !status.success() {
                    errors.rewind()?;
                    let mut msg = vec![];
                    errors.take(1300).read_to_end(&mut msg)?;
                    bail!("{name} 失败 · {}", String::from_utf8_lossy(&msg));
                }
                break;
            }
            Ok(None) => std::thread::sleep(Duration::from_millis(25)),
            Err(err) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err(err.into());
            }
        }
    }
    let size = output.metadata()?.len();
    ensure!(size <= 2 * 1024 * 1024, "媒体信息过大");
    let mut bytes = Vec::with_capacity(size as usize);
    output.rewind()?;
    output.read_to_end(&mut bytes)?;
    Ok(bytes)
}
pub(crate) fn ffmpeg() -> Command {
    let mut cmd = program("ffmpeg");
    cmd.args([
        "-nostdin",
        "-hide_banner",
        "-v",
        "error",
        "-y",
        "-protocol_whitelist",
        "file,pipe",
    ]);
    cmd
}
pub fn probe(src: &Path, stop: &AtomicBool) -> Result<Tags> {
    probe_track(src, 1, stop)
}
fn probe_track(src: &Path, track: u16, stop: &AtomicBool) -> Result<Tags> {
    let src = src.canonicalize().context("找不到本地文件")?;
    ensure!(src.is_file(), "请选择普通文件");
    let mut cmd = program("ffprobe");
    let bytes=run(cmd.args(["-v","error","-protocol_whitelist","file,pipe","-show_entries","format_tags=title,artist:stream_tags=title,artist,language:stream=index,codec_type,codec_name,channels,sample_rate:stream_disposition=attached_pic","-of","json"]).arg(src),12,stop)?;
    let info: Value = serde_json::from_slice(&bytes)?;
    let mut tags = Tags::default();
    let tag = |v: &Value, key: &str| {
        v.as_object()
            .and_then(|o| o.iter().find(|(k, _)| k.eq_ignore_ascii_case(key)))
            .and_then(|(_, v)| v.as_str())
            .unwrap_or("")
            .trim()
            .chars()
            .take(150)
            .collect::<String>()
    };
    let strings = |v: &Value| {
        v.as_str()
            .unwrap_or_default()
            .chars()
            .take(150)
            .collect::<String>()
    };
    tags.title = tag(&info["format"]["tags"], "title");
    tags.artist = tag(&info["format"]["tags"], "artist");
    if let Some(streams) = info["streams"].as_array() {
        for stream in streams {
            if stream["codec_type"] == "audio" {
                let desc = format!(
                    "{} · {} {} {}",
                    tags.tracks.len() + 1,
                    strings(&stream["codec_name"]),
                    strings(&stream["tags"]["language"]),
                    strings(&stream["tags"]["title"])
                );
                tags.tracks.push(desc);
                if tags.tracks.len() == track as usize {
                    let title = tag(&stream["tags"], "title");
                    let artist = tag(&stream["tags"], "artist");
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
    Ok(tags)
}
pub fn convert(src: &Path, dir: &Path, opt: &Import, stop: &AtomicBool) -> Result<Tags> {
    let src = src.canonicalize().context("找不到输入文件")?;
    ensure!(
        src.is_file() && opt.track > 0,
        "请选择本地媒体文件与有效音轨"
    );
    ensure!(
        (0.0..1e12).contains(&opt.start)
            && (opt.length == 0. || (3.0..=1200.).contains(&opt.length)),
        "导入片段应在 3 秒至 20 分钟内"
    );
    let tags = probe_track(&src, opt.track, stop).unwrap_or_default();
    ensure!(
        tags.tracks.is_empty() || opt.track as usize <= tags.tracks.len(),
        "音轨序号超出范围"
    );
    let mut cmd = ffmpeg();
    if opt.start > 0. {
        cmd.arg("-ss").arg(opt.start.to_string());
    }
    cmd.arg("-i")
        .arg(src)
        .arg("-map")
        .arg(format!("0:a:{}", opt.track - 1))
        .args(["-map_metadata", "-1", "-t"])
        .arg(if opt.length > 0. { opt.length } else { 1201. }.to_string())
        .args(["-ac", "2", "-ar", "44100", "-c:a", "libvorbis", "-q:a", "5"])
        .arg(dir.join("music.ogg"));
    run(&mut cmd, 600, stop)?;
    Ok(tags)
}
pub fn extract_cover(src: &Path, index: u64, dir: &Path, stop: &AtomicBool) -> Result<Vec<u8>> {
    ensure!(probe(src, stop)?.cover == Some(index), "未找到内嵌封面");
    let target = dir.join("attached.bin");
    run(
        ffmpeg()
            .arg("-i")
            .arg(src.canonicalize()?)
            .arg("-map")
            .arg(format!("0:{index}"))
            .args([
                "-frames:v",
                "1",
                "-c:v",
                "copy",
                "-fs",
                "33554432",
                "-f",
                "image2pipe",
            ])
            .arg(&target),
        30,
        stop,
    )?;
    picture(&target)
}

fn channel(src: &Path, left: bool, stop: &AtomicBool) -> Result<Vec<f32>> {
    let mut cmd = ffmpeg();
    let mut file = tempfile::Builder::new().suffix(".pcm").tempfile()?;
    cmd.arg("-i").arg(src);
    if left {
        cmd.args(["-af", "pan=mono|c0=c0"]);
    }
    cmd.args(["-t", "1201", "-ac", "1", "-ar", "11025", "-f", "f32le"])
        .arg(file.path());
    run(&mut cmd, 600, stop)?;
    let len = file.as_file().metadata()?.len() as usize / 4;
    ensure!(
        (RATE * 3..=RATE * 1200).contains(&len),
        "请导入 3 秒至 20 分钟的音轨，长文件可先指定片段"
    );
    let mut out = Vec::with_capacity(len);
    let mut block = vec![0u8; 65536];
    while out.len() < len {
        checkpoint(stop)?;
        let size = block.len().min(4 * (len - out.len()));
        file.as_file_mut().read_exact(&mut block[..size])?;
        out.extend(
            block[..size]
                .chunks_exact(4)
                .map(|v| f32::from_le_bytes(v.try_into().unwrap())),
        );
    }
    ensure!(out.iter().all(|v| v.is_finite()), "音频包含异常样本");
    Ok(out)
}

pub fn samples(src: &Path, stop: &AtomicBool) -> Result<Vec<f32>> {
    let peak = |a: &[f32]| a.iter().fold(0.0_f32, |m, x| m.max(x.abs()));
    let mut pcm = channel(src, false, stop)?;
    if peak(&pcm) < 0.03 {
        let left = channel(src, true, stop)?;
        if peak(&left) > peak(&pcm) * 4. {
            pcm = left;
        }
        let max = peak(&pcm);
        if max > 1e-6 && max < 0.03 {
            for x in &mut pcm {
                *x *= 0.5 / max;
            }
        }
    }
    Ok(pcm)
}

pub fn stem(dir: &Path, opt: &Import, stop: &AtomicBool) -> Result<Vec<f32>> {
    ensure!(
        matches!(opt.stem.as_str(), "drums" | "vocals" | "bass" | "other")
            && matches!(opt.device.as_str(), "auto" | "cpu" | "cuda"),
        "无效分轨参数"
    );
    let out = tempfile::tempdir_in(dir)?;
    let mut cmd = program("demucs");
    cmd.args(["-n", "htdemucs", "--two-stems", &opt.stem, "-o"])
        .arg(out.path());
    if opt.device != "auto" {
        cmd.args(["-d", &opt.device]);
    }
    cmd.arg(dir.join("music.ogg"));
    run(&mut cmd, 3600, stop)?;
    samples(
        &out.path()
            .join("htdemucs/music")
            .join(format!("{}.wav", opt.stem)),
        stop,
    )
}

pub enum Render<'a> {
    Full,
    Preview,
    Guide(&'a Path),
}
pub fn render(
    dir: &Path,
    out: &Path,
    cfg: &Settings,
    duration: f64,
    mode: Render<'_>,
    stop: &AtomicBool,
) -> Result<()> {
    let preview = matches!(mode, Render::Preview);
    let full = cfg.duration(duration)?;
    let start = if !preview {
        0.
    } else if cfg.preview >= 0. {
        cfg.preview
    } else {
        (full * 0.33).min(full - cfg.length).max(0.)
    };
    let length = if preview {
        cfg.length.min(full - start)
    } else {
        full
    };
    let mut filters = format!("volume={}dB", cfg.gain);
    if cfg.fade > 0. {
        filters.push_str(&format!(
            ",asetpts=N/SR/TB+{start}/TB,afade=t=in:d={},afade=t=out:st={}:d={},asetpts=N/SR/TB",
            cfg.fade,
            full - cfg.fade,
            cfg.fade
        ));
    }
    let mut command = ffmpeg();
    command
        .arg("-ss")
        .arg(format!("{:.6}", cfg.start + start))
        .arg("-i")
        .arg(dir.join("music.ogg"));
    if let Render::Guide(cues) = mode {
        let stereo = "aformat=sample_rates=44100:channel_layouts=stereo";
        let mix=format!("[0:a:0]{filters},asetpts=PTS-STARTPTS,{stereo}[music];[1:a:0]{stereo}[ticks];[music][ticks]amix=inputs=2:duration=first:weights='0.72 0.4':normalize=0[out]");
        command
            .arg("-i")
            .arg(cues)
            .arg("-filter_complex")
            .arg(mix)
            .args(["-map", "[out]"]);
    } else {
        command.args(["-map", "0:a:0", "-af", &filters]);
    }
    run(
        command
            .arg("-t")
            .arg(format!("{length:.6}"))
            .args([
                "-map_metadata",
                "-1",
                "-c:a",
                "libvorbis",
                "-q:a",
                if preview { "4" } else { "5" },
            ])
            .arg(out),
        600,
        stop,
    )?;

    Ok(())
}

pub fn decode_duration(path: &Path, stop: &AtomicBool) -> Result<f64> {
    let output = run(
        ffmpeg()
            .args(["-xerror", "-f", "ogg", "-i"])
            .arg(path)
            .args([
                "-map",
                "0:a:0",
                "-t",
                "1201",
                "-progress",
                "pipe:1",
                "-nostats",
                "-f",
                "null",
                "-",
            ]),
        600,
        stop,
    )?;
    let us = String::from_utf8(output)?
        .lines()
        .filter_map(|l| l.strip_prefix("out_time_us=")?.parse::<u64>().ok())
        .next_back()
        .context("无法读取时长")?;
    Ok(us as f64 / 1e6)
}

pub fn png(img: RgbImage) -> Result<Vec<u8>> {
    let mut bytes = Cursor::new(vec![]);
    img.write_to(&mut bytes, ImageFormat::Png)?;
    Ok(bytes.into_inner())
}
pub fn picture(src: &Path) -> Result<Vec<u8>> {
    ensure!(
        src.is_file() && fs::metadata(src)?.len() <= 32 * 1024 * 1024,
        "请使用 32 MiB 以内的图片"
    );
    let mut reader = ImageReader::open(src)?.with_guessed_format()?;
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(10000);
    limits.max_image_height = Some(10000);
    limits.max_alloc = Some(128 * 1024 * 1024);
    reader.limits(limits);
    let image = reader
        .decode()?
        .resize_to_fill(512, 512, image::imageops::FilterType::Lanczos3);
    png(image.into_rgb8())
}
pub fn art(wave: &[f32]) -> Result<Vec<u8>> {
    let mut img = RgbImage::from_fn(512, 512, |x, y| {
        let r = ((x as f64 - 256.).hypot(y as f64 - 256.)) as u32;
        if r < 58 {
            Rgb([99, 221, 195])
        } else if r < 211 {
            let tone = if r.is_multiple_of(7) { 26 } else { 0 };
            Rgb([25 + tone, 24 + tone, 56 + tone])
        } else {
            Rgb([66 + (x / 5) as u8, 53 + (y / 9) as u8, 154])
        }
    });
    for x in (16..496).step_by(6) {
        let h = (wave[x * wave.len() / 512].min(1.) * 147.) as u32 + 3;
        for y in 256 - h..256 + h {
            for i in 0..3 {
                img.put_pixel(x as u32 + i, y, Rgb([255, 178, 139]));
            }
        }
    }
    png(img)
}

/// Re-render the existing Orbit test fixture without a Python runtime.
pub fn demo(path: &Path) -> Result<()> {
    let rate = 44100;
    let mut writer = hound::WavWriter::create(
        path,
        hound::WavSpec {
            channels: 1,
            sample_rate: rate,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        },
    )?;
    for s in 0..rate * 32 {
        let time = s as f64 / rate as f64;
        let i = (time * 4.) as usize;
        let t = time - i as f64 / 4.;
        let mut y = 0.;
        if i >= 32 || i.is_multiple_of(2) {
            let f = [220., 330., 440., 554.365, 659.255, 554.365, 440., 330.][i / 2 % 8];
            let kick = (TAU * (51. * t + 2. * (1. - (-40. * t).exp()))).sin() * (-21. * t).exp();
            let bell = |u: f64| {
                0.5 * ((TAU * 1760. * u).sin() + (TAU * 2640. * u).sin()) * (-34. * u).exp()
            };
            y = 0.28 * (TAU * f * t).sin() * (-10. * t).exp()
                + if i.is_multiple_of(2) {
                    0.66 * kick
                } else {
                    0.4 * bell(t)
                };
            if i >= 96 && i % 4 == 3 {
                y += 0.38 * bell((t + 0.125) % 0.25);
            }
        }
        for (at, f, length) in [
            (4., 494., 1.6),
            (10., 784., 2.1),
            (18., 988., 1.7),
            (26., 587., 2.3),
        ] {
            let u = time - at;
            if u >= 0. && u < length {
                y += 0.18 * (u.min(length - u) * 15.).min(1.) * (TAU * f * u).sin();
            }
        }
        writer.write_sample((y.clamp(-1., 1.) * 30000.) as i16)?;
    }
    writer.finalize()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn analyze_rendered_demo() -> Result<()> {
        let temp = tempfile::tempdir()?;
        let dir = temp.path();
        let path = dir.join("Orbit.wav");
        let stop = AtomicBool::new(false);
        demo(&path)?;
        convert(&path, dir, &Import::default(), &stop)?;
        let pcm = samples(&dir.join("music.ogg"), &stop)?;
        let (bpm, events) = crate::dsp::analyze(&pcm, &stop)?;
        let spans = crate::dsp::sustains(&pcm, &stop)?;
        println!(
            "Orbit: {bpm} BPM {} events {} peaks",
            events.len(),
            spans.len()
        );
        assert_eq!(bpm, 120.);
        assert_eq!(pcm.len(), 32 * RATE);
        assert!(spans.len() >= 4);
        assert!(events.len() > 90);
        Ok(())
    }
}
