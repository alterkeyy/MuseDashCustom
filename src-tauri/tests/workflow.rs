use anyhow::Result;
use std::{fs, path::Path, sync::atomic::AtomicBool};
use studio::{
    archive,
    document::{check_album, Document},
    model::{groups, Grid},
};

#[test]
fn reopen_and_reexport_all_formats() -> Result<()> {
    let stop = &AtomicBool::new(false);
    let dir = tempfile::tempdir()?;
    let at = |name: &str| dir.path().join(name);
    let mut demo = Document::open(None, None, &Default::default(), stop)?;
    assert_eq!(demo.project.settings.bpm, 120.);
    assert!(demo.project.charts[&3].iter().any(|n| n.2 == "0F"));
    demo.project.markers.bookmarks.push((1500, "副歌".into()));
    demo.project.settings.variable = true;
    demo.project.settings.start = 1.5;
    demo.project.settings.end = 19.5;
    demo.project.settings.fade = 0.5;
    demo.project.settings.title = "示例".into();
    demo.project.settings.preview = 2.;
    demo.project.settings.length = 4.;
    demo.project.grids.insert(
        3,
        Grid {
            bpm: 120.,
            origin: 1.5,
            changes: vec![(4, 142), (6, 91)],
        },
    );
    let project = at("demo.mdc");
    demo.write(&project, false, stop)?;
    let opened = Document::open(Some(&project), None, &Default::default(), stop)?;
    assert_eq!(demo.project.charts, opened.project.charts);
    assert_eq!(demo.project.markers, opened.project.markers);
    assert_eq!(opened.project.settings, demo.project.settings);
    let guide = at("guide.ogg");
    let proof = opened.guide(&guide, &opened.project.settings, 3, false, stop)?;
    assert!(proof["events"].as_u64().unwrap() > 0);
    assert!(opened
        .guide(&guide, &opened.project.settings, 3, false, stop)
        .is_err());
    let song = at("示例.mdm");
    opened.write(&song, false, stop)?;
    assert!(opened.write(&song, false, stop).is_err());
    let report = check_album(&song, true, stop)?;
    assert!((report["duration_seconds"].as_f64().unwrap() - 18.).abs() < 0.04);
    assert!((report["preview_seconds"].as_f64().unwrap() - 4.).abs() < 0.04);
    let imported = Document::open(Some(&song), None, &Default::default(), stop)?;
    assert_eq!(
        imported.project.grids[&3].changes,
        demo.project.grids[&3].changes
    );
    assert!(imported.write(&song, true, stop).is_err());
    let second = at("copy.mdm");
    imported.write(&second, false, stop)?;
    let files = [song, second];
    let pack = at("测试.mdp");
    let report = archive::pack(&files, &pack, "测试", "#ff8080", false, stop)?;
    assert_eq!(
        report["members"],
        serde_json::json!(["示例.mdm", "copy.mdm"])
    );
    assert_eq!(
        archive::check_pack(&pack, true, stop)?["albums"]
            .as_array()
            .unwrap()
            .len(),
        2
    );
    let track = Document::open(Some(&pack), Some("copy.mdm"), &Default::default(), stop)?;
    assert_eq!(
        groups(&track.project.charts[&3])?,
        groups(&imported.project.charts[&3])?
    );
    assert!(Document::open(Some(&pack), Some("../copy.mdm"), &Default::default(), stop).is_err());
    Ok(())
}

#[test]
fn never_publish_failed_or_cancelled_output() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let target = dir.path().join("song.mdm");
    fs::write(&target, b"mine")?;
    let result: Result<()> = archive::atomic(
        &target,
        true,
        &AtomicBool::new(false),
        |_| Ok(()),
        |_| anyhow::bail!("broken"),
    );
    assert!(result.is_err());
    let check = |_: &Path| Ok(());
    assert!(archive::atomic(&target, true, &AtomicBool::new(true), |_| Ok(()), check).is_err());
    assert_eq!(fs::read(&target)?, b"mine");
    assert!(archive::atomic(
        &target,
        true,
        &AtomicBool::new(false),
        |_| {
            fs::write(&target, b"external change")?;
            Ok(())
        },
        check
    )
    .is_err());
    assert_eq!(fs::read(&target)?, b"external change");
    assert_eq!(fs::read_dir(dir.path())?.count(), 1);
    Ok(())
}

#[test]
fn reject_traversal_and_case_aliases() -> Result<()> {
    let dir = tempfile::tempdir()?;
    for names in [["info.json", "Info.json"], ["demo.ogg", "../music.ogg"]] {
        let path = dir.path().join("invalid.mdm");
        let mut z = zip::ZipWriter::new(fs::File::create(&path)?);
        for n in names {
            archive::put(&mut z, n, b"invalid")?;
        }
        drop(z.finish()?);
        assert!(archive::open(&path, false).is_err());
    }
    Ok(())
}

#[test]
fn reject_duplicate_names_and_mismatched_archive_headers() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let path = dir.path().join("aliases.mdm");
    let mut z = zip::ZipWriter::new(fs::File::create(&path)?);
    archive::put(&mut z, "first.bin", b"A")?;
    archive::put(&mut z, "other.bin", b"B")?;
    drop(z.finish()?);
    assert!(archive::open(&path, false).is_ok());
    let mut contents = fs::read(&path)?;
    // Break just the local name, then also create a repeated directory key.
    let positions: Vec<_> = contents
        .windows(9)
        .enumerate()
        .filter_map(|(i, s)| (s == b"other.bin").then_some(i))
        .collect();
    assert_eq!(positions.len(), 2);
    for at in positions {
        contents[at..at + 9].copy_from_slice(b"first.bin");
        fs::write(&path, &contents)?;
        assert!(archive::open(&path, false).is_err());
    }
    Ok(())
}

#[test]
fn output_planning_refuses_replaced_or_late_files() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let target = dir.path().join("result.mdm");
    let mode = archive::Publish::plan(&target, true)?;
    fs::write(&target, b"created after selecting the filename")?;
    let attempt = |mode| {
        archive::atomic(
            &target,
            mode,
            &AtomicBool::new(false),
            |_| Ok(()),
            |_| Ok(()),
        )
    };
    assert!(attempt(mode).is_err());
    assert!(archive::Publish::plan(&target, false).is_err());
    let expected = archive::Publish::plan(&target, true)?;
    fs::write(&target, b"another revision")?;
    assert!(attempt(expected).is_err());
    assert_eq!(fs::read(target)?, b"another revision");
    Ok(())
}

#[cfg(unix)]
#[test]
fn replaced_file_with_matching_length_and_mtime_keeps_its_contents() -> Result<()> {
    let dir = tempfile::tempdir()?;
    let target = dir.path().join("export.mdm");
    let replacement = dir.path().join("replacement");
    fs::write(&target, b"before")?;
    fs::write(&replacement, b"extern")?;
    let expected = archive::Publish::plan(&target, true)?;
    fs::OpenOptions::new()
        .write(true)
        .open(&replacement)?
        .set_modified(fs::metadata(&target)?.modified()?)?;
    fs::rename(replacement, &target)?;
    assert!(archive::atomic(
        &target,
        expected,
        &AtomicBool::new(false),
        |_| Ok(()),
        |_| Ok(())
    )
    .is_err());
    assert_eq!(fs::read(target)?, b"extern");
    Ok(())
}
