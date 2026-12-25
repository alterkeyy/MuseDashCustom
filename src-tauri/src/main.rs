#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc, Mutex,
};
use studio::{
    model::Settings,
    session::{Request, Session},
};
use tauri::{ipc::Response, State};

#[derive(Default)]
struct Engine {
    session: Mutex<Session>,
    cancel: AtomicBool,
    busy: AtomicBool,
}
type Shared = Arc<Engine>;

struct Job(Shared);
impl Drop for Job {
    fn drop(&mut self) {
        self.0.cancel.store(false, Ordering::Release);
        self.0.busy.store(false, Ordering::Release);
    }
}

async fn dispatch<T: Send + 'static>(
    engine: Shared,
    work: impl FnOnce(&mut Session, &AtomicBool) -> anyhow::Result<T> + Send + 'static,
) -> Result<T, String> {
    if engine.busy.swap(true, Ordering::AcqRel) {
        return Err("当前任务尚未结束".into());
    }
    let job = Job(engine);
    tauri::async_runtime::spawn_blocking(move || {
        let job = job;
        let mut session = job.0.session.lock().map_err(|_| "会话异常，请重启工作室")?;
        work(&mut session, &job.0.cancel).map_err(|err| format!("{err:#}"))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn studio(state: State<'_, Shared>, request: Request) -> Result<serde_json::Value, String> {
    dispatch(state.inner().clone(), move |s, stop| s.run(request, stop)).await
}

#[tauri::command]
async fn audio(state: State<'_, Shared>, preview: Option<Settings>) -> Result<Response, String> {
    dispatch(state.inner().clone(), move |s, stop| {
        s.audio(preview, stop).map(Response::new)
    })
    .await
}

#[tauri::command]
fn cancel(state: State<'_, Shared>) {
    if state.busy.load(Ordering::Acquire) {
        state.cancel.store(true, Ordering::Release);
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .manage(Shared::default())
        .invoke_handler(tauri::generate_handler![studio, audio, cancel])
        .run(tauri::generate_context!())
        .expect("无法启动 MuseDashCustom");
}
