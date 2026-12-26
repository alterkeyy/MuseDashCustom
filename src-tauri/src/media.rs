//! Bounded local media processing. Never invoke a shell or stream user paths to a server.
mod decoder;
pub mod loudness;
mod probe;
mod process;
mod vorbis;
use crate::model::Settings;
use anyhow::{ensure, Context, Result};
pub use decoder::samples;
pub(crate) use decoder::signal;
use image::{ImageFormat, ImageReader, Rgb, RgbImage};
use probe::probe_track;
pub use probe::{probe, Tags};
pub(crate) use process::run;
use serde::{Deserialize, Serialize};
use std::{
    f64::consts::TAU,
    fs,
    io::Cursor,
    path::{Path, PathBuf},
    process::Command,
    sync::atomic::{AtomicBool, Ordering},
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
impl Import {
    pub(crate) fn check(&self) -> Result<()> {
        ensure!(self.track > 0, "音轨编号从 1 开始");
        ensure!(
            (0.0..1e12).contains(&self.start)
                && (self.length == 0. || (3.0..=1200.).contains(&self.length)),
            "导入片段应在 3 秒至 20 分钟内"
        );
        ensure!(
            self.manual_bpm == 0. || (40.0..=300.).contains(&self.manual_bpm),
            "手动速度应为 40 至 300 BPM，或填 0 自动分析"
        );
        ensure!(
            matches!(self.device.as_str(), "auto" | "cpu" | "cuda"),
            "无效分轨设备"
        );
        if self.stem != "mix" {
            ensure!(self.manual_bpm == 0., "使用分轨时请关闭手动铺拍");
            ensure!(
                matches!(self.stem.as_str(), "drums" | "vocals" | "bass" | "other"),
                "无效分轨参数"
            );
        }
        Ok(())
    }
}

pub fn checkpoint(stop: &AtomicBool) -> Result<()> {
    ensure!(!stop.load(Ordering::Relaxed), "任务已取消");
    Ok(())
}
pub(crate) fn program(name: &str) -> Command {
    let candidate = std::env::current_exe()
        .ok()
        .map(|p| p.with_file_name(format!("{name}{}", std::env::consts::EXE_SUFFIX)));
    Command::new(
        candidate
            .filter(|p| p.is_file())
            .unwrap_or_else(|| PathBuf::from(name)),
    )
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

fn local_input(src: &Path, opt: &Import, stop: &AtomicBool) -> Result<PathBuf> {
    opt.check()?;
    checkpoint(stop)?;
    let src = src.canonicalize().context("找不到输入文件")?;
    ensure!(src.is_file(), "请选择本地媒体文件");
    Ok(src)
}

fn select_audio(src: &Path, opt: &Import, limit: f64) -> Command {
    let length = if opt.length > 0. {
        opt.length.min(limit)
    } else {
        limit
    };
    let mut cmd = ffmpeg();
    cmd.args(["-abort_on", "empty_output"]);
    if opt.start > 0. {
        cmd.arg("-ss").arg(opt.start.to_string());
    }
    cmd.arg("-i")
        .arg(src)
        .arg("-map")
        .arg(format!("0:a:{}", opt.track - 1))
        // Seek on the input timeline, but count the requested duration in
        // decoded audio. A video can start seconds before this audio stream.
        .args(["-map_metadata", "-1", "-af", "asetpts=N/SR/TB", "-t"])
        .arg(length.to_string())
        .args(["-ac", "2", "-ar", "44100", "-c:a", "libvorbis", "-q:a", "5"]);
    cmd
}

/// Audition an input stream before import. Only FFmpeg is involved, even when
/// the eventual analysis requests a stem. No session files are touched.
pub fn preview_input(
    src: &Path,
    track: u16,
    start: f64,
    length: f64,
    stop: &AtomicBool,
) -> Result<Vec<u8>> {
    let opt = Import {
        track,
        start,
        length,
        ..Default::default()
    };
    let src = local_input(src, &opt, stop)?;
    let mut cmd = select_audio(&src, &opt, 8.);
    cmd.args(["-f", "ogg", "pipe:1"]);
    match run(cmd, 30, stop) {
        Ok(bytes) => Ok(bytes),
        Err(error) => {
            checkpoint(stop)?;
            Err(error.context("无法试听，请检查音轨和截取起点"))
        }
    }
}

pub fn convert(src: &Path, dir: &Path, opt: &Import, stop: &AtomicBool) -> Result<Tags> {
    let src = local_input(src, opt, stop)?;
    let tags = match probe_track(&src, opt.track, stop) {
        Ok(tags) => {
            ensure!(
                !tags.tracks.is_empty(),
                "文件中没有音轨，请选择包含音频的文件"
            );
            tags
        }
        Err(_) => {
            // ffprobe is optional. Even if it timed out, FFmpeg may still decode
            // a manually specified stream. Cancellation must take precedence.
            checkpoint(stop)?;
            Tags::default()
        }
    };
    ensure!(
        tags.tracks.is_empty() || opt.track as usize <= tags.tracks.len(),
        "音轨序号超出范围"
    );
    let mut cmd = select_audio(&src, opt, 1201.);
    cmd.arg(dir.join("music.ogg"));
    run(cmd, 600, stop)?;
    Ok(tags)
}

pub fn extract_cover(src: &Path, index: u64, dir: &Path, stop: &AtomicBool) -> Result<Vec<u8>> {
    ensure!(probe(src, stop)?.cover == Some(index), "未找到内嵌封面");
    let target = dir.join("attached.bin");
    let mut cmd = ffmpeg();
    cmd.arg("-i")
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
        .arg(&target);
    run(cmd, 30, stop)?;
    picture(&target)
}

pub fn stem(dir: &Path, opt: &Import, stop: &AtomicBool) -> Result<Vec<f32>> {
    opt.check()?;
    ensure!(opt.stem != "mix", "请选择分轨音源");
    let out = tempfile::tempdir_in(dir)?;
    let mut cmd = program("demucs");
    cmd.args(["-n", "htdemucs", "--two-stems", &opt.stem, "-o"])
        .arg(out.path());
    if opt.device != "auto" {
        cmd.args(["-d", &opt.device]);
    }
    cmd.arg(dir.join("music.ogg"));
    run(cmd, 3600, stop)?;
    samples(
        &out.path()
            .join("htdemucs/music")
            .join(format!("{}.wav", opt.stem)),
        stop,
    )
}

// Use the same envelope for full export, previews, and measurement.
// A preview starts inside the mix, so move its timestamps before fading.
fn mix_filters(gain: f64, fade: f64, full: f64, start: f64) -> String {
    let mut filters = format!("volume={gain}dB");
    if fade > 0. {
        filters.push_str(&format!(
            ",asetpts=N/SR/TB+{start}/TB,afade=t=in:d={},afade=t=out:st={}:d={},asetpts=N/SR/TB",
            fade,
            full - fade,
            fade
        ));
    }
    filters
}

pub enum Render<'a> {
    Full,
    Preview,
    Guide(&'a Path),
    Audition {
        cues: &'a Path,
        start: f64,
        length: f64,
    },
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
    let (start, length) = match mode {
        Render::Audition { start, length, .. } => {
            ensure!(
                start >= 0. && (0.249..=8.001).contains(&length) && start + length <= full + 0.001,
                "试编区间超出歌曲"
            );
            (start, length)
        }
        Render::Preview => {
            let start = if cfg.preview >= 0. {
                cfg.preview
            } else {
                (full * 0.33).min(full - cfg.length).max(0.)
            };
            (start, cfg.length.min(full - start))
        }
        _ => (0., full),
    };
    let filters = mix_filters(cfg.gain, cfg.fade, full, start);
    let mut command = ffmpeg();
    command
        .arg("-ss")
        .arg(format!("{:.6}", cfg.start + start))
        .arg("-i")
        .arg(dir.join("music.ogg"));
    if let Render::Guide(cues) | Render::Audition { cues, .. } = mode {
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
        .arg(out);
    run(command, 600, stop)?;

    Ok(())
}

pub fn decode_duration(path: &Path, stop: &AtomicBool) -> Result<f64> {
    let mut cmd = ffmpeg();
    cmd.args(["-xerror", "-f", "ogg", "-i"]).arg(path).args([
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
    ]);
    let output = run(cmd, 600, stop)?;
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
    use crate::dsp::RATE;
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
