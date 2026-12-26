//! A reviewed take is a single edit. No raw keys belong in an MDC or MDM.
use anyhow::Result;
use serde_json::{json, Value};
use std::sync::atomic::AtomicBool;
use studio::{document::check_album, session::Session};

fn send(s: &mut Session, v: Value) -> Result<Value> {
    s.run(serde_json::from_value(v)?, &AtomicBool::new(false))
}
fn edit(s: &mut Session, v: Value) -> Result<Value> {
    send(s, json!({"type":"edit","edit":v}))
}
fn request(settings: &Value) -> Value {
    json!({"type":"previewRecording","settings":settings,
      "take":{"a":3000,"b":8100,"level":3,"mode":"replace","adjustMs":0,
      "snap":4,"holds":true,"strokes":[[3500,12,3530],[3120,11,3800],[4370,11,4400],[6100,12,6120],[6138,11,6150],[7980,11,8080]]}})
}

#[test]
fn protected_take_can_be_previewed_auditioned_undone_saved_and_exported() -> Result<()> {
    let mut s = Session::default();
    let stop = &AtomicBool::new(false);
    let source = send(&mut s, json!({"type":"open","path":null}))?;
    edit(&mut s, json!({"op":"protect","level":3,"a":4200,"b":4500}))?;
    let settings = &source["settings"];
    let preview = send(&mut s, request(settings))?;
    assert_eq!(
        preview["recording"],
        json!({"keys":6,"pairs":1,"accepted":4,"skipped":0,"blocked":1})
    );
    let ticket = preview["ticket"].as_u64().unwrap();
    let original = s.trial_audio(ticket, false, stop)?;
    let recorded = s.trial_audio(ticket, true, stop)?;
    assert_ne!(original, recorded);
    let apply = json!({"type":"acceptChart","ticket":ticket});
    let accepted = send(&mut s, apply.clone())?;
    assert!(send(&mut s, apply).is_err());
    let current = &accepted["charts"]["3"];
    let before = &source["charts"]["3"];
    for note in before.as_array().unwrap() {
        let t = note[0].as_f64().unwrap();
        if !(3.0..8.1).contains(&t) || (4.0..5.4).contains(&t) {
            assert!(current.as_array().unwrap().contains(note), "{note}");
        }
    }
    for new in [
        json!([3.125, 11, "0F", 3.75]),
        json!([3.5, 12, "01", 3.5]),
        json!([6.125, 11, "0E", 6.125]),
    ] {
        assert!(current.as_array().unwrap().contains(&new), "{new}");
    }
    assert_eq!(edit(&mut s, json!({"op":"undo"}))?["charts"]["3"], *before);
    assert_eq!(edit(&mut s, json!({"op":"redo"}))?["charts"]["3"], *current);
    let folder = tempfile::tempdir()?;
    let project = folder.path().join("take.mdc");
    let album = folder.path().join("take.mdm");
    for path in [&project, &album] {
        send(
            &mut s,
            json!({"type":"write","path":path,"settings":settings,"markers":{},"overwrite":false}),
        )?;
    }
    let loaded = send(&mut s, json!({"type":"open","path":project}))?;
    for level in ["1", "2"] {
        assert_eq!(loaded["charts"][level], source["charts"][level]);
    }
    assert_eq!(loaded["charts"]["3"], *current);
    assert_eq!(loaded["protected_ranges"]["3"], json!([[4200, 4500]]));
    assert_eq!(loaded["settings"], *settings);
    assert_eq!(check_album(&album, true, stop)?["ok"], true);
    Ok(())
}

#[test]
fn default_layer_preserves_every_original_note_and_failed_takes_invalidate_tickets() -> Result<()> {
    let mut s = Session::default();
    let source = send(&mut s, json!({"type":"open","path":null}))?;
    let settings = &source["settings"];
    let mut input = request(settings);
    input["take"].as_object_mut().unwrap().remove("mode");
    input["take"]["strokes"] = json!([[3010, 11, 3020], [3250, 11, 3310], [4610, 12, 4800]]);
    let trial = send(&mut s, input.clone())?;
    assert_eq!(trial["recording"]["blocked"], 2);
    assert_eq!(trial["recording"]["accepted"], 1);
    assert_eq!(trial["delta"]["added"], 1);
    assert_eq!(trial["delta"]["removed"], 0);
    assert_eq!(trial["delta"]["modified"], 0);
    let mut bad = input.clone();
    bad["take"]["strokes"] = json!([[3000, 11, 3050]]);
    assert!(send(&mut s, bad).is_err());
    assert!(send(
        &mut s,
        json!({"type":"acceptChart","ticket":trial["ticket"]})
    )
    .is_err());
    assert!(edit(&mut s, json!({"op":"undo"})).is_err());
    let latest = send(&mut s, input)?;
    let applied = send(
        &mut s,
        json!({"type":"acceptChart","ticket":latest["ticket"]}),
    )?;
    let new = applied["charts"]["3"].as_array().unwrap();
    assert!(source["charts"]["3"]
        .as_array()
        .unwrap()
        .iter()
        .all(|v| new.contains(v)));
    let mut stale = request(settings);
    stale["settings"]["offset"] = 42.into();
    assert!(send(&mut s, stale).is_err());
    let mut draft = request(settings);
    draft["settings"]["unapplied"] = true.into();
    assert!(send(&mut s, draft).is_err());
    Ok(())
}
