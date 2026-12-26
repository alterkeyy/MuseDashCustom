//! The webview can request a known chooser, never an arbitrary default path.
//! Keep the native handle alive through its response, then release it on the
//! same thread. A cancelled picker returns an empty vector.
use serde::Deserialize;
use std::path::PathBuf;
use tauri::WebviewWindow;

#[derive(Debug, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Format {
    Mdc,
    Mdm,
    Mdp,
    Ogg,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "camelCase", deny_unknown_fields)]
pub enum Request {
    // Empty structs ensure serde also rejects extra path/filter fields on
    // the non-save variants of this internally tagged enum.
    Media {},
    Cover {},
    Verify {},
    Albums {},
    Batch {},
    Folder {},
    Save { title: String, extension: Format },
}

impl Request {
    fn spec(&self) -> (&'static str, &'static [&'static str]) {
        match self {
            Self::Media {} => ("选择音视频、工程或谱包", &[]),
            Self::Cover {} => ("选择封面", &["jpg", "jpeg", "png", "bmp", "webp"]),
            Self::Verify {} => ("选择要校验的谱包", &["mdm", "mdp"]),
            Self::Albums {} => ("选择要打包的谱面", &["mdm"]),
            Self::Batch {} => ("批量选择媒体或工程", &[]),
            Self::Folder {} => ("选择批量输出目录", &[]),
            Self::Save { extension, .. } => match extension {
                Format::Mdc => ("保存 MDC", &["mdc"]),
                Format::Mdm => ("保存 MDM", &["mdm"]),
                Format::Mdp => ("保存 MDP", &["mdp"]),
                Format::Ogg => ("保存 OGG", &["ogg"]),
            },
        }
    }
    fn multiple(&self) -> bool {
        matches!(self, Self::Albums {} | Self::Batch {})
    }

    fn suggested(&self) -> Option<String> {
        let Self::Save { title, .. } = self else {
            return None;
        };
        let extension = self.spec().1[0];
        let mut safe = String::new();
        for c in title.trim().chars().take(100) {
            if safe.len() + c.len_utf8() > 235 {
                break;
            }
            safe.push(if c.is_control() || r#"/\:*?"<>|"#.contains(c) {
                '_'
            } else {
                c
            });
        }
        let trimmed = safe.trim_end_matches([' ', '.']);
        let base = match trimmed.rsplit_once('.') {
            Some((stem, ext)) if ext.eq_ignore_ascii_case(extension) => {
                stem.trim_end_matches([' ', '.'])
            }
            _ => trimmed,
        };
        let base = if base.is_empty() { "Untitled" } else { base };
        let stem = base
            .split('.')
            .next()
            .unwrap_or_default()
            .trim()
            .to_ascii_uppercase();
        let reserved = matches!(
            stem.as_str(),
            "AUX" | "CON" | "PRN" | "NUL" | "CONIN$" | "CONOUT$"
        ) || matches!(
            stem.as_bytes(),
            [b'C', b'O', b'M', b'1'..=b'9'] | [b'L', b'P', b'T', b'1'..=b'9']
        );
        Some(format!(
            "{}{base}.{extension}",
            if reserved { "_" } else { "" }
        ))
    }
}

type Selection = Result<Vec<PathBuf>, String>;

#[tauri::command]
pub async fn choose_local(window: WebviewWindow, request: Request) -> Selection {
    if window.label() != "main" {
        return Err("请在主窗口选择文件".into());
    }
    let files = pick(window, request).await?;
    if files
        .iter()
        .any(|path| !path.is_absolute() || path.to_str().is_none())
    {
        return Err("请选择路径能以 Unicode 表示的本地文件或目录".into());
    }
    Ok(files)
}

#[cfg(target_os = "linux")]
async fn pick(window: WebviewWindow, request: Request) -> Selection {
    use gtk::{prelude::*, FileChooserAction, FileChooserNative, FileFilter, ResponseType};
    let (send, mut receive) = tauri::async_runtime::channel(1);
    let owner = window.clone();
    window
        .run_on_main_thread(move || {
            let Ok(parent) = owner.gtk_window() else {
                let _ = send.try_send(Err("找不到工作室窗口".to_string()));
                return;
            };
            gtk::glib::MainContext::default().spawn_local(async move {
                let action = match request {
                    Request::Folder {} => FileChooserAction::SelectFolder,
                    Request::Save { .. } => FileChooserAction::Save,
                    _ => FileChooserAction::Open,
                };
                let (caption, extensions) = request.spec();
                let dialog =
                    FileChooserNative::new(Some(caption), Some(&parent), action, None, None);
                dialog.set_modal(true);
                dialog.set_local_only(true);
                dialog.set_select_multiple(request.multiple());
                if let Some(name) = request.suggested() {
                    dialog.set_do_overwrite_confirmation(true);
                    dialog.set_current_name(&name);
                }
                if !extensions.is_empty() {
                    let filter = FileFilter::new();
                    filter.set_name(Some(caption));
                    for ext in extensions {
                        filter.add_pattern(&format!("*.{ext}"));
                        filter.add_pattern(&format!("*.{}", ext.to_ascii_uppercase()));
                    }
                    dialog.add_filter(filter);
                }
                let paths = if dialog.run_future().await == ResponseType::Accept {
                    dialog.filenames()
                } else {
                    Vec::new()
                };
                dialog.destroy();
                // gtk_native_dialog_destroy ends the interaction. The owned
                // gtk-rs reference must also be dropped to free the underlying UI.
                drop(dialog);
                let _ = send.try_send(Ok(paths));
            });
        })
        .map_err(|_| "无法在主窗口打开文件选择器".to_owned())?;
    receive.recv().await.ok_or("文件选择器已关闭")?
}

#[cfg(not(target_os = "linux"))]
async fn pick(window: WebviewWindow, request: Request) -> Selection {
    tauri::async_runtime::spawn_blocking(move || {
        let (caption, extensions) = request.spec();
        let mut dialog = rfd::FileDialog::new()
            .set_title(caption)
            .set_parent(&window);
        if !extensions.is_empty() {
            dialog = dialog.add_filter(caption, extensions);
        }
        if request.multiple() {
            return dialog.pick_files().unwrap_or_default();
        }
        let file = if let Some(name) = request.suggested() {
            dialog.set_file_name(name).save_file()
        } else if matches!(request, Request::Folder {}) {
            dialog.pick_folder()
        } else {
            dialog.pick_file()
        };
        file.into_iter().collect()
    })
    .await
    .map_err(|_| "文件选择器异常退出".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_known_modes_and_extensions_can_open_choosers() {
        for raw in [
            r#"{"kind":"folder","path":"/tmp"}"#,
            r#"{"kind":"save","title":"test","extension":"exe"}"#,
            r#"{"kind":"other"}"#,
        ] {
            assert!(serde_json::from_str::<Request>(raw).is_err(), "{raw}")
        }
        assert!(serde_json::from_str::<Request>(r#"{"kind":"folder"}"#).is_ok());
        assert!(Request::Albums {}.multiple() && Request::Batch {}.multiple());
        assert!(!Request::Cover {}.multiple() && !Request::Verify {}.multiple());
        assert_eq!(Request::Albums {}.spec().1, ["mdm"]);
        assert_eq!(Request::Verify {}.spec().1, ["mdm", "mdp"]);
        assert!(Request::Media {}.suggested().is_none());
    }
    #[test]
    fn proposed_names_are_one_portable_filename() {
        let name = |title: &str| {
            Request::Save {
                title: title.to_owned(),
                extension: Format::Mdc,
            }
            .suggested()
            .unwrap()
        };
        assert_eq!(name("  中文 #1.MDC "), "中文 #1.mdc");
        assert_eq!(name("....."), "Untitled.mdc");
        assert_eq!(name("aux"), "_aux.mdc");
        assert_eq!(name("Com5.abc"), "_Com5.abc.mdc");
        assert_eq!(name("X:\\路径/\0*?"), "X__路径____.mdc");
        let title = name(&"曲".repeat(500));
        assert!(title.len() <= 240 && title.ends_with(".mdc"));
    }
}
