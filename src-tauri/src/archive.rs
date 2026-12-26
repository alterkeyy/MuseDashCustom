//! Bounded ZIP I/O. Archive names never become extraction destinations.
use crate::media::checkpoint;
use anyhow::{bail, ensure, Context, Result};
use serde_json::{json, Value};
use std::{
    collections::HashSet,
    fs::{self, File},
    io::{Read, Seek, Write},
    path::{Path, PathBuf},
    sync::atomic::AtomicBool,
    time::SystemTime,
};
use tempfile::NamedTempFile;
use zip::{write::SimpleFileOptions, CompressionMethod, ZipArchive, ZipWriter};

const MIB: u64 = 1024 * 1024;
pub const MAX_SONG: u64 = 256 * MIB;
const MAX_PACK: u64 = 4096 * MIB;
type Archive = ZipArchive<File>;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Stamp {
    bytes: u64,
    modified: SystemTime,
    created: Option<SystemTime>,
    #[cfg(unix)]
    identity: (u64, u64, i64, i64),
}
pub fn stamp(path: &Path) -> Result<Option<Stamp>> {
    match fs::symlink_metadata(path) {
        Ok(m) => {
            ensure!(m.is_file(), "只支持普通文件");
            Ok(Some(Stamp {
                bytes: m.len(),
                modified: m.modified()?,
                created: m.created().ok(),
                #[cfg(unix)]
                identity: {
                    use std::os::unix::fs::MetadataExt;
                    (m.dev(), m.ino(), m.ctime(), m.ctime_nsec())
                },
            }))
        }
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
        Err(e) => Err(e.into()),
    }
}

/// A confirmed overwrite is bound to the revision present when the user
/// selected a target, not the one that happens to exist when encoding ends.
pub enum Publish {
    New,
    Overwrite,
    Revision(Stamp),
}
impl Publish {
    /// CLI confirmation happens before conversion, which can take minutes.
    pub fn plan(path: &Path, overwrite: bool) -> Result<Self> {
        match stamp(path)? {
            None => Ok(Self::New),
            Some(current) if overwrite => Ok(Self::Revision(current)),
            Some(_) => bail!("目标已存在，请选择其他名称或明确允许覆盖"),
        }
    }
}
impl From<bool> for Publish {
    fn from(overwrite: bool) -> Self {
        if overwrite {
            Self::Overwrite
        } else {
            Self::New
        }
    }
}

/// Create a sibling file; never replace a different version seen during conversion.
pub fn atomic<T>(
    path: &Path,
    mode: impl Into<Publish>,
    stop: &AtomicBool,
    make: impl FnOnce(&mut File) -> Result<()>,
    check: impl FnOnce(&Path) -> Result<T>,
) -> Result<T> {
    let before = stamp(path)?;
    match mode.into() {
        Publish::New => ensure!(before.is_none(), "目标已存在，请选择其他名称或明确允许覆盖"),
        Publish::Revision(expected) => ensure!(
            before.as_ref() == Some(&expected),
            "目标文件已被移动或外部修改，未覆盖"
        ),
        Publish::Overwrite => {}
    }
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or_else(|| Path::new("."));
    fs::create_dir_all(parent)?;
    let mut temp = NamedTempFile::new_in(parent)?;
    make(temp.as_file_mut())?;
    temp.as_file().sync_all()?;
    checkpoint(stop)?;
    let result = check(temp.path())?;
    checkpoint(stop)?;
    if before.is_some() {
        ensure!(stamp(path)? == before, "目标文件已被外部修改，未覆盖");
        temp.persist(path)?;
    } else {
        temp.persist_noclobber(path)?;
    }
    Ok(result)
}
pub fn open(path: &Path, pack: bool) -> Result<Archive> {
    // Reject directories, FIFOs and devices before attempting a blocking open.
    ensure!(
        fs::metadata(path).context("无法打开归档")?.is_file(),
        "请选择普通归档文件"
    );
    let f = File::open(path).context("无法打开归档")?;
    let max = if pack { MAX_PACK + 65536 } else { MAX_SONG };
    ensure!(f.metadata()?.len() <= max + MIB, "文件过大");
    let mut zip = ZipArchive::new(f).context("压缩包损坏或格式不正确")?;
    // len() counts unique file names. Reject duplicates before using it as
    // the number of entries, and reject conflicting local/central headers.
    ensure!(!zip.has_duplicate_names(), "归档中存在同名条目");
    ensure!(zip.len() <= if pack { 257 } else { 32 }, "条目过多");
    zip.validate_header_consistency()
        .context("归档条目与目录索引不一致")?;
    let mut size = 0;
    let mut names = HashSet::new();
    for i in 0..zip.len() {
        let file = zip.by_index(i)?;
        let name = file.name().context("无法读取归档文件名")?;
        let name = name.as_ref();
        ensure!(
            !matches!(name, "" | "." | "..")
                && !name.contains(['/', '\\', ':'])
                && !name.chars().any(char::is_control)
                && name.len() <= 255
                && names.insert(name.to_lowercase()),
            "归档文件名重复或含路径"
        );
        ensure!(
            !file.is_symlink()
                && !file.encrypted()
                && matches!(
                    file.compression(),
                    CompressionMethod::Stored | CompressionMethod::Deflated
                ),
            "不支持加密、链接或此压缩方式"
        );
        let limit = match name {
            "pack.json" if pack => 65536,
            n if pack && n.ends_with(".mdm") && n.len() > 4 => MAX_SONG,
            _ if pack => bail!("曲包只允许根目录中的 pack.json 和 .mdm"),
            "info.json" => 65536,
            "project.json" => 20 * MIB,
            "music.ogg" => 192 * MIB,
            "demo.ogg" => 16 * MIB,
            "cover.png" => 5 * MIB,
            "map1.bms" | "map2.bms" | "map3.bms" => 2 * MIB,
            n if n.ends_with(".bms") => bail!("不能无损编辑额外难度"),
            _ => MIB,
        };
        ensure!(file.size() <= limit, "{name} 超过大小限制");
        size += file.size();
    }
    ensure!(size <= max, "归档解压后过大");
    Ok(zip)
}
pub fn bytes(zip: &mut Archive, key: &str) -> Result<Vec<u8>> {
    let mut buf = vec![];
    extract(zip, key, &mut buf, &AtomicBool::new(false))?;
    Ok(buf)
}
pub fn extract(
    zip: &mut Archive,
    key: &str,
    out: &mut impl Write,
    stop: &AtomicBool,
) -> Result<()> {
    let mut member = zip
        .by_name(key)
        .with_context(|| format!("归档缺少 {key}"))?;
    let size = member.size();
    let n = copy_bounded(&mut member, out, size, stop)?;
    ensure!(n == size, "归档条目不完整");
    Ok(())
}
pub fn copy_bounded(
    src: &mut impl Read,
    out: &mut impl Write,
    limit: u64,
    stop: &AtomicBool,
) -> Result<u64> {
    let mut buf = vec![0_u8; 256 * 1024];
    let mut size = 0;
    loop {
        checkpoint(stop)?;
        let count = src.read(&mut buf)?;
        if count == 0 {
            break;
        }
        size += count as u64;
        ensure!(size <= limit, "文件超过限制");
        out.write_all(&buf[..count])?;
    }
    Ok(size)
}
pub fn put<W: Write + Seek>(zip: &mut ZipWriter<W>, name: &str, buf: &[u8]) -> Result<()> {
    zip.start_file(
        name,
        SimpleFileOptions::default().compression_method(CompressionMethod::Deflated),
    )?;
    zip.write_all(buf)?;
    Ok(())
}
pub fn add_file<W: Write + Seek>(
    zip: &mut ZipWriter<W>,
    name: &str,
    source: &Path,
    stop: &AtomicBool,
) -> Result<()> {
    let mut file = File::open(source)?;
    let before = file.metadata()?;
    ensure!(
        before.is_file() && before.len() <= MAX_SONG,
        "曲目过大或不是文件"
    );
    zip.start_file(
        name,
        SimpleFileOptions::default().compression_method(CompressionMethod::Stored),
    )?;
    let size = copy_bounded(&mut file, zip, before.len(), stop)?;
    ensure!(
        size == before.len() && before.modified()? == file.metadata()?.modified()?,
        "输入在打包时被修改"
    );
    Ok(())
}

/// Materialize a single validated member at a fixed private filename.
pub(crate) fn unpack_member(
    pack_path: &Path,
    key: &str,
    dir: &Path,
    stop: &AtomicBool,
) -> Result<PathBuf> {
    let mut pack = open(pack_path, true)?;
    let manifest = pack_index(&mut pack)?;
    ensure!(
        manifest["members"]
            .as_array()
            .is_some_and(|m| m.iter().any(|v| v == key)),
        "曲包中找不到所选曲目"
    );
    let path = dir.join("track.mdm");
    extract(&mut pack, key, &mut File::create_new(&path)?, stop)?;
    Ok(path)
}

pub fn pack_index(zip: &mut Archive) -> Result<Value> {
    let info: Value = serde_json::from_slice(&bytes(zip, "pack.json")?)?;
    let title = info["title"].as_str().context("曲包缺少标题")?;
    let color = info["titleColorHex"].as_str().unwrap_or("#ffffff");
    validate_pack_meta(title, color)?;
    let mut members = zip
        .file_names()
        .collect::<zip::result::ZipResult<Vec<_>>>()?;
    members.retain(|n| n.ends_with(".mdm"));
    ensure!(!members.is_empty(), "曲包为空");
    Ok(json!({"title":title,"color":color,"members":members}))
}
fn validate_pack_meta(title: &str, color: &str) -> Result<()> {
    ensure!(
        !title.trim().is_empty()
            && title.chars().count() <= 120
            && !title.chars().any(char::is_control),
        "曲包标题无效"
    );
    ensure!(
        color.starts_with('#')
            && color.len() == 7
            && color[1..].bytes().all(|b| b.is_ascii_hexdigit()),
        "请输入 #RRGGBB 颜色"
    );
    Ok(())
}
pub fn pack(
    files: &[PathBuf],
    out: &Path,
    title: &str,
    color: &str,
    overwrite: impl Into<Publish>,
    stop: &AtomicBool,
) -> Result<Value> {
    validate_pack_meta(title, color)?;
    ensure!(
        out.extension()
            .is_some_and(|x| x.eq_ignore_ascii_case("mdp")),
        "请使用 .mdp 文件名"
    );
    ensure!((1..=256).contains(&files.len()), "请选择 1–256 首 MDM");
    let mut seen = HashSet::new();
    let mut names = vec![];
    let mut total = 0;
    for path in files {
        ensure!(
            path.extension()
                .is_some_and(|x| x.eq_ignore_ascii_case("mdm")),
            "请选择 .mdm"
        );
        let stem = path
            .file_stem()
            .and_then(|x| x.to_str())
            .context("无效文件名")?;
        let name = format!("{stem}.mdm");
        ensure!(seen.insert(name.to_lowercase()), "曲目重名 · {name}");
        ensure!(
            !stem.contains(['/', '\\', ':', '*', '?', '"', '<', '>', '|'])
                && !stem.chars().any(char::is_control)
                && stem.len() <= 210
                && stem.trim_matches([' ', '.']) == stem,
            "请先修改曲目文件名 · {name}"
        );
        total += fs::metadata(path)?.len();
        ensure!(total <= MAX_PACK, "曲包超过 4 GiB");
        names.push(name);
    }
    atomic(
        out,
        overwrite,
        stop,
        |file| {
            let mut z = ZipWriter::new(file);
            put(
                &mut z,
                "pack.json",
                &serde_json::to_vec(
                    &json!({"title":title.trim(),"titleColorHex":color,"longTextScroll":false}),
                )?,
            )?;
            for (name, path) in names.iter().zip(files) {
                add_file(&mut z, name, path, stop)?;
            }
            z.finish()?;
            Ok(())
        },
        |path| check_pack(path, false, stop),
    )
}

pub fn check_pack(path: &Path, deep: bool, stop: &AtomicBool) -> Result<Value> {
    let mut z = open(path, true)?;
    let mut report = pack_index(&mut z)?;
    let dir = tempfile::tempdir()?;
    let mut albums = vec![];
    for member in report["members"].as_array().context("缺少曲目")? {
        let file = dir.path().join("item.mdm");
        extract(
            &mut z,
            member.as_str().unwrap(),
            &mut File::create(&file)?,
            stop,
        )?;
        albums.push(crate::document::check_album(&file, deep, stop)?);
    }
    report["albums"] = albums.into();
    Ok(report)
}
