//! Desktop batch retries must never rerun a success or replace a prior file.
#[path = "fixtures/multitrack.rs"]
mod multitrack;
use anyhow::Result;
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::atomic::{AtomicBool, Ordering},
};
use studio::{batch::Queue, document::Document};

fn normal(q: &mut Queue, query: Value) -> Result<Value> {
    q.execute(
        serde_json::from_value(query)?,
        &AtomicBool::new(false),
        &AtomicBool::new(false),
        |_| {},
    )
}

fn data(s: &Value) -> Result<Vec<u8>> {
    Ok(fs::read(Path::new(s.as_str().unwrap()))?)
}

#[test]
fn mixed_inputs_retry_individually_keep_existing_and_retain_successes() -> Result<()> {
    let root = tempfile::tempdir()?;
    let output = root.path().join("结果");
    fs::create_dir(&output)?;
    let base = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    let project = root.path().join("A.mdc");
    base.write(&project, false, &AtomicBool::new(false))?;
    let missing = root.path().join("B.mdc");
    let clashing = root.path().join("c.mdc");
    fs::copy(&project, &clashing)?;
    let existing = output.join("c.mdm");
    fs::write(&existing, b"keep this")?;
    let mut queue = Queue::default();
    let result = normal(
        &mut queue,
        json!({"type":"start","files":[project,missing,clashing,project],"directory":output,"numbered":false}),
    )?;
    assert_eq!(result["completed"], 1);
    assert_eq!(result["failed"], 3);
    assert_eq!(result["skipped"], 0);
    let id = &result["id"];
    let first = &result["results"][0]["path"];
    let bytes = data(first)?;
    assert!(normal(&mut queue, json!({"type":"retry","id":id,"index":0})).is_err());
    assert!(normal(&mut queue, json!({"type":"retry","id":id,"index":77})).is_err());
    assert!(normal(
        &mut queue,
        json!({"type":"start","files":[],"directory":output,"numbered":false})
    )
    .is_err());
    fs::copy(&project, &missing)?;
    let next = normal(&mut queue, json!({"type":"retry","id":id,"index":1}))?;
    assert_eq!(next["completed"], 2);
    assert_eq!(next["failed"], 2);
    assert!(
        normal(&mut queue, json!({"type":"retry","id":id})).is_err(),
        "stale retry"
    );
    assert!(normal(
        &mut queue,
        json!({"type":"retry","id":next["id"],"directory":root.path().join("absent")})
    )
    .is_err());
    let all = normal(
        &mut queue,
        json!({"type":"retry","id":next["id"],"numbered":true}),
    )?;
    assert_eq!(all["completed"], 4);
    assert_eq!(all["failed"], 0);
    assert_eq!(all["results"][2]["path"], json!(output.join("c (2).mdm")));
    assert_eq!(all["results"][3]["path"], json!(output.join("A (2).mdm")));
    assert_eq!(all["results"][0]["path"], *first);
    assert_eq!(data(first)?, bytes);
    assert_eq!(fs::read(&existing)?, b"keep this");
    assert!(normal(&mut queue, json!({"type":"retry","id":all["id"]})).is_err());
    Ok(())
}

#[test]
fn pause_and_immediate_stop_keep_pending_rows_and_snapshot_the_recipe() -> Result<()> {
    let root = tempfile::tempdir()?;
    let file = |name: &str| root.path().join(name);
    let base = Document::open(None, None, &Default::default(), &AtomicBool::new(false))?;
    let media = file("original.ogg");
    fs::copy(base.music(), &media)?;
    let existing = file("saved.mdc");
    base.write(&existing, false, &AtomicBool::new(false))?;
    let mut template = base.project.settings.clone();
    template.level_density = Some([70, 95, 140]);
    template.levels = vec![2];
    template.designer = "队列测试".into();
    template.title = "不能带入其他曲目".into();
    template.scene = "scene_03".into();
    let mut queue = Queue::default();
    let request = json!({"type":"start","files":[media,existing],"directory":root.path(),"numbered":false,"preset":template});
    let stop = AtomicBool::new(false);
    let finish = AtomicBool::new(false);
    let first = queue.execute(serde_json::from_value(request)?, &stop, &finish, |p| {
        assert_eq!(p.total, 2);
        assert_eq!(p.position, 1);
        finish.store(true, Ordering::Relaxed);
    })?;
    assert_eq!(first["completed"], 1);
    assert_eq!(first["skipped"], 1);
    assert_eq!(first["results"][1]["status"], "pending");
    assert_eq!(first["results"][1]["input"], json!(existing));
    let song = file("original.mdm");
    let bytes = fs::read(&song)?;
    let info = |p: &PathBuf| -> Result<Value> {
        let mut z = studio::archive::open(p, false)?;
        Ok(serde_json::from_slice(&studio::archive::bytes(
            &mut z,
            "info.json",
        )?)?)
    };
    let custom = info(&song)?;
    assert_eq!(custom["levelDesigner"], "队列测试");
    assert_eq!(custom["scene"], "scene_03");
    assert_ne!(custom["name"], "不能带入其他曲目");
    assert_eq!(custom["difficulty2"], "6");
    assert_ne!(custom["difficulty1"], "3");
    finish.store(false, Ordering::Relaxed);
    let interrupted = queue.execute(
        serde_json::from_value(json!({"type":"retry","id":first["id"]}))?,
        &stop,
        &finish,
        |_| stop.store(true, Ordering::Relaxed),
    )?;
    assert_eq!(interrupted["skipped"], 1);
    assert_eq!(interrupted["completed"], 1);
    assert!(!file("saved.mdm").exists());
    let second_dir = file("继续");
    fs::create_dir(&second_dir)?;
    let last = normal(
        &mut queue,
        json!({"type":"retry","id":interrupted["id"],"directory":second_dir}),
    )?;
    assert_eq!(last["completed"], 2);
    assert_eq!(last["skipped"], 0);
    let saved = info(&second_dir.join("saved.mdm"))?;
    assert_eq!(saved["difficulty1"], "3");
    assert_eq!(saved["levelDesigner"], "MuseDashCustom");
    assert_eq!(fs::read(song)?, bytes);
    Ok(())
}

#[test]
#[ignore = "full offline queue and pack matrix with 50 media inputs"]
fn fifty_track_batch_resumes_and_preserves_completed_files() -> Result<()> {
    use std::collections::BTreeSet;
    use studio::archive;
    let root = tempfile::tempdir()?;
    let dir = root.path();
    let output = dir.join("output");
    let sub = dir.join("duplicates");
    fs::create_dir(&output)?;
    fs::create_dir(&sub)?;
    let stop = AtomicBool::new(false);
    let finish = AtomicBool::new(false);
    let doc = Document::open(None, None, &Default::default(), &stop)?;
    let fixture = dir.join("demo.mdc");
    doc.write(&fixture, false, &stop)?;
    let mut files = vec![];
    let mut broken = vec![];
    let mut silent = vec![];
    for i in 0..50 {
        let mut file = if i >= 45 {
            sub.join(format!("Track-{}.mdc", i - 45))
        } else {
            dir.join(format!("track-{i}.mdc"))
        };
        if [12, 18, 22, 25].contains(&i) {
            fs::write(&file, b"broken project")?;
            broken.push(file.clone());
        } else if [10, 15, 30].contains(&i) {
            file.set_extension("ogg");
            fs::write(&file, &doc.cover)?;
            silent.push(file.clone());
        } else {
            fs::copy(&fixture, &file)?;
        }
        files.push(file);
    }
    let mut q = Queue::default();
    let init = json!({"type":"start","files":files,"directory":output,"numbered":false});
    let first = q.execute(serde_json::from_value(init)?, &stop, &finish, |p| {
        if p.position == 17 {
            finish.store(true, Ordering::Relaxed);
        }
    })?;
    assert_eq!(first["skipped"], 33);
    assert_eq!(first["failed"], 3);
    assert_eq!(first["completed"], 14);
    let completed = first["results"]
        .as_array()
        .unwrap()
        .iter()
        .filter_map(|item| item["path"].as_str())
        .map(|s| {
            let path = PathBuf::from(s);
            let bytes = fs::read(&path).unwrap();
            let stamp = archive::stamp(&path).unwrap();
            (path, bytes, stamp)
        })
        .collect::<Vec<_>>();
    finish.store(false, Ordering::Relaxed);
    let retry = json!({"type":"retry","id":first["id"]});
    let interrupted = q.execute(serde_json::from_value(retry)?, &stop, &finish, |p| {
        if p.position == 2 {
            stop.store(true, Ordering::Relaxed);
        }
    })?;
    assert_eq!(interrupted["completed"], 14);
    assert_eq!(interrupted["skipped"], 34);
    let retry = json!({"type":"retry","id":interrupted["id"]});
    let full = normal(&mut q, retry)?;
    assert_eq!(full["completed"], 38);
    assert_eq!(full["failed"], 12); // 4 broken, 3 without audio, 5 duplicate names
    assert_eq!(full["skipped"], 0);
    for path in broken {
        fs::copy(&fixture, path)?;
    }
    for path in silent {
        fs::copy(doc.music(), path)?;
    }
    let last = normal(
        &mut q,
        json!({"type":"retry","id":full["id"],"numbered":true}),
    )?;
    assert_eq!(last["completed"], 50);
    assert_eq!(last["failed"], 0);
    assert_eq!(last["skipped"], 0);
    for (path, bytes, stamp) in completed {
        assert_eq!(archive::stamp(&path)?, stamp);
        assert_eq!(fs::read(&path)?, bytes);
    }
    let albums = last["results"]
        .as_array()
        .unwrap()
        .iter()
        .map(|row| PathBuf::from(row["path"].as_str().unwrap()))
        .collect::<Vec<_>>();
    assert_eq!(albums.iter().collect::<BTreeSet<_>>().len(), 50);
    let pack = dir.join("mixed.mdp");
    let idle = AtomicBool::new(false);
    archive::pack(&albums, &pack, "批量测试", "#b9a7ff", false, &idle)?;
    assert_eq!(
        archive::check_pack(&pack, true, &idle)?["albums"]
            .as_array()
            .unwrap()
            .len(),
        50
    );
    normal(&mut q, json!({"type":"forget","id":last["id"]}))?;
    assert!(normal(&mut q, json!({"type":"retry","id":last["id"]})).is_err());
    assert!(albums.iter().all(|p| p.is_file()));
    println!("14 done + 3 failed + 33 pending -> immediate stop -> 38 done + 12 failed -> 50 unique, deep-checked. First 14 unchanged.");
    Ok(())
}

#[test]
fn cli_numbering_is_explicit_and_preserves_output_including_during_dry_run() -> Result<()> {
    use std::process::Command;
    let stop = &AtomicBool::new(false);
    let tmp = tempfile::tempdir()?;
    let src = tmp.path().join("Album.mdc");
    let other = tmp.path().join("Album.mdm");
    let output = tmp.path().join("new");
    let existing = output.join("Album.mdm");
    let doc = Document::open(None, None, &Default::default(), stop)?;
    doc.write(&src, false, stop)?;
    doc.write(&other, false, stop)?;
    fs::create_dir(&output)?;
    fs::write(&existing, b"old")?;
    let batch = || {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_mdc"));
        cmd.arg("batch")
            .arg(&src)
            .arg(&other)
            .arg("-o")
            .arg(&output)
            .args(["--numbered", "--json"]);
        cmd
    };
    assert!(!batch().arg("--overwrite").output()?.status.success());
    let planned = batch().arg("--dry-run").output()?;
    assert!(
        planned.status.success(),
        "{}",
        String::from_utf8_lossy(&planned.stderr)
    );
    assert_eq!(fs::read_dir(&output)?.count(), 1);
    let actual = batch().output()?;
    assert!(actual.status.success());
    let first: Value = serde_json::from_slice(&planned.stdout)?;
    let last: Value = serde_json::from_slice(&actual.stdout)?;
    for i in 0..2 {
        assert_eq!(first["results"][i]["path"], last["results"][i]["path"]);
        assert_eq!(last["results"][i]["report"]["ok"], true);
        assert!(output.join(format!("Album ({}).mdm", i + 2)).is_file());
    }
    assert_eq!(fs::read(existing)?, b"old");
    Ok(())
}

#[test]
fn one_shot_desktop_keeps_its_report_and_never_overwrites() -> Result<()> {
    use std::cell::Cell;
    let stop = AtomicBool::new(false);
    let root = tempfile::tempdir()?;
    let dir = root.path();
    let input = dir.join("one.mdc");
    let original = Document::open(None, None, &Default::default(), &stop)?;
    original.write(&input, false, &stop)?;
    let observed = Cell::new(0);
    let run = || {
        studio::batch::desktop(std::slice::from_ref(&input), dir, &stop, |n| {
            observed.set(n)
        })
    };
    let done = run()?;
    assert_eq!(observed.get(), 1);
    assert_eq!(done["results"][0]["report"]["title"], "Orbit");
    let bytes = fs::read(dir.join("one.mdm"))?;
    assert_eq!(run()?["failed"], 1);
    assert_eq!(fs::read(dir.join("one.mdm"))?, bytes);
    Ok(())
}

#[test]
fn retry_options_apply_to_one_input_and_loudness_summaries_survive_a_pause() -> Result<()> {
    let root = tempfile::tempdir()?;
    let stop = AtomicBool::new(false);
    let dest = root.path().join("mix");
    fs::create_dir(&dest)?;
    let first = root.path().join("base.mdc");
    let mut song = Document::open(None, None, &Default::default(), &stop)?;
    song.project.settings.start = 1.;
    song.project.settings.end = 6.5;
    song.project.settings.gain = 8.;
    song.write(&first, false, &stop)?;
    let original = fs::read(&first)?;
    let multi = multitrack::create(root.path())?;
    let mut queue = Queue::default();
    let start = json!({"type":"start","directory":dest,"files":[first,multi],"numbered":false,"targetLufs":-20.0,
    "preset":song.project.settings});
    let view = normal(&mut queue, start.clone())?;
    assert_eq!(view["completed"], 1);
    assert_eq!(view["failed"], 1);
    assert_eq!(view["target_lufs"], -20.);
    let done = &view["results"][0];
    assert!(done["gain"]["gain_db"].as_f64().unwrap() < 0.);
    assert!(done["gain"]["estimated_peak_dbtp"].as_f64().unwrap() <= -1.5);
    assert!(done.get("report").is_none());
    let output = data(&done["path"])?;
    let id = &view["id"];
    let mut invalid = start;
    invalid["targetLufs"] = json!(-33.);
    assert!(normal(&mut queue, invalid).is_err());
    for bad in [
        json!({"index":0,"options":{"track":2}}),
        json!({"options":{"track":2}}),
        json!({"index":1,"options":{"stem":"drums"}}),
        json!({"index":1,"options":{"track":0}}),
        json!({"index":1,"options":{"length":1}}),
    ] {
        let mut retry = bad;
        retry["type"] = "retry".into();
        retry["id"] = id.clone();
        assert!(normal(&mut queue, retry).is_err());
    }
    let again = normal(
        &mut queue,
        json!({"type":"retry","id":id,"index":1,
   "options":{"track":1,"manual_bpm":125.,"start":2.,"length":6.}}),
    )?;
    assert_eq!(again["failed"], 1);
    assert_eq!(again["results"][1]["options"]["manual_bpm"], 125.);
    assert_eq!(again["results"][0], *done);
    let resume = serde_json::from_value(json!({"type":"retry","id":again["id"],"index":1,
   "options":{"track":2,"manual_bpm":125.,"start":2.,"length":6.}}))?;
    let paused = queue.execute(resume, &stop, &AtomicBool::new(false), |_| {
        stop.store(true, Ordering::Relaxed)
    })?;
    assert_eq!(paused["skipped"], 1);
    assert_eq!(paused["results"][1]["options"]["track"], 2);
    assert_eq!(paused["results"][0], *done);
    stop.store(false, Ordering::Relaxed);
    let all = normal(&mut queue, json!({"type":"retry","id":paused["id"]}))?;
    assert_eq!(all["completed"], 2, "{all}");
    assert_eq!(all["results"][0], *done);
    assert_eq!(data(&done["path"])?, output);
    assert_eq!(fs::read(&first)?, original);
    let row = &all["results"][1];
    assert_eq!(row["gain"]["target_lufs"], -20.);
    let check =
        studio::document::check_album(Path::new(row["path"].as_str().unwrap()), true, &stop)?;
    assert_eq!(check["title"], "Orbit Two");
    assert_eq!(check["bpm"], 125.);
    assert!((check["duration_seconds"].as_f64().unwrap() - 6.).abs() < 0.05);
    Ok(())
}

#[test]
fn a_portable_project_cannot_be_reinterpreted_as_a_media_retry() -> Result<()> {
    let folder = tempfile::tempdir()?;
    let path = folder.path().join("broken.mdc");
    fs::write(&path, b"invalid")?;
    let mut q = Queue::default();
    let view = normal(
        &mut q,
        json!({"type":"start","files":[path],"numbered":false,"directory":folder.path()}),
    )?;
    assert_eq!(view["failed"], 1);
    assert!(view.get("target_lufs").is_none());
    assert!(normal(
        &mut q,
        json!({"type":"retry","id":view["id"],"index":0,"options":{"track":1}})
    )
    .is_err());
    assert!(normal(&mut q, json!({"type":"forget","id":view["id"]})).is_ok());
    Ok(())
}
