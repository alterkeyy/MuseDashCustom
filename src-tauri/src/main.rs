#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod picker;
mod startup;

use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use studio::{
    model::Settings,
    session::{Request, Session, Timing},
};
use tauri::{ipc::Response, State};

#[derive(Default)]
struct Engine {
    launched: AtomicBool,
    session: Mutex<Session>,
    current: Mutex<Option<Arc<AtomicBool>>>,
    finish_current: AtomicBool,
}
type Shared = Arc<Engine>;

struct Job(Shared);
impl Drop for Job {
    fn drop(&mut self) {
        if let Ok(mut current) = self.0.current.lock() {
            *current = None;
        }
    }
}

async fn dispatch<T: Send + 'static>(
    engine: Shared,
    work: impl FnOnce(&mut Session, &AtomicBool) -> anyhow::Result<T> + Send + 'static,
) -> Result<T, String> {
    let stop = Arc::new(AtomicBool::new(false));
    {
        let mut current = engine.current.lock().map_err(|_| "任务状态异常")?;
        if current.is_some() {
            return Err("当前任务尚未结束".into());
        }
        *current = Some(stop.clone());
    }
    let job = Job(engine);
    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let mut session = job.0.session.lock().map_err(|_| "会话异常，请重启工作室")?;
        work(&mut session, &stop).map_err(|err| format!("{err:#}"))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn launch_files(state: State<'_, Shared>) -> Result<startup::Launch, String> {
    if state.launched.swap(true, Ordering::Relaxed) {
        return Ok(startup::Launch::default());
    }
    tauri::async_runtime::spawn_blocking(|| startup::parse(std::env::args_os().skip(1)))
        .await
        .map_err(|_| "读取启动参数失败".to_string())?
}

#[tauri::command]
async fn studio(state: State<'_, Shared>, request: Request) -> Result<serde_json::Value, String> {
    dispatch(state.inner().clone(), move |s, stop| s.run(request, stop)).await
}

// Background measurements must not claim the foreground job slot. Foreground
// edits wait for the short read lock instead of being rejected as "busy".
#[tauri::command]
async fn timing(state: State<'_, Shared>, settings: Settings, level: u8) -> Result<Timing, String> {
    let engine = state.inner().clone();
    tauri::async_runtime::spawn_blocking(move || {
        let session = engine
            .session
            .lock()
            .map_err(|_| "会话异常，请重启工作室")?;
        session
            .timing(&settings, level)
            .map_err(|e| format!("{e:#}"))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn audio(state: State<'_, Shared>, preview: Option<Settings>) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |s, stop| {
        s.audio(preview, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
async fn album_audio(
    state: State<'_, Shared>,
    path: std::path::PathBuf,
    member: Option<String>,
    expected: String,
) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |_, stop| {
        studio::verification::preview(&path, member.as_deref(), &expected, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
async fn input_audio(
    state: State<'_, Shared>,
    path: std::path::PathBuf,
    track: u16,
    start: f64,
    length: f64,
) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |_, stop| {
        studio::media::preview_input(&path, track, start, length, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
async fn practice_audio(
    state: State<'_, Shared>,
    spec: studio::document::practice::Practice,
    settings: Settings,
) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |s, stop| {
        s.practice_audio(spec, &settings, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
async fn trial_audio(
    state: State<'_, Shared>,
    ticket: u64,
    alternate: bool,
) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |s, stop| {
        s.trial_audio(ticket, alternate, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
fn cancel(state: State<'_, Shared>) {
    if let Ok(current) = state.current.lock() {
        if let Some(stop) = current.as_ref() {
            stop.store(true, Ordering::Relaxed);
        }
    }
}

#[tauri::command]
async fn batch(
    state: State<'_, Shared>,
    request: studio::batch::Action,
    progress: tauri::ipc::Channel<studio::batch::Progress>,
) -> Result<serde_json::Value, String> {
    let engine = state.inner().clone();
    dispatch(engine.clone(), move |session, stop| {
        engine.finish_current.store(false, Ordering::Relaxed);
        session.convert_batch(request, stop, &engine.finish_current, |i| {
            let _ = progress.send(i);
        })
    })
    .await
}

#[tauri::command]
fn finish_batch(state: State<'_, Shared>) {
    state.finish_current.store(true, Ordering::Relaxed);
}

fn main() {
    tauri::Builder::default()
        .manage(Shared::default())
        .invoke_handler(tauri::generate_handler![
            picker::choose_local,
            launch_files,
            studio,
            timing,
            audio,
            trial_audio,
            input_audio,
            album_audio,
            practice_audio,
            cancel,
            batch,
            finish_batch
        ])
        .run(tauri::generate_context!())
        .expect("无法启动 MuseDashCustom");
}
