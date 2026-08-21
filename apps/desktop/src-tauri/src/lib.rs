use serde::Serialize;
use serde_json::Value;
use std::net::TcpListener;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use tauri::menu::{Menu, MenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, RunEvent, State, WindowEvent};
use uuid::Uuid;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

const CREATE_NO_WINDOW: u32 = 0x08000000;

struct CoreState {
    base_url: String,
    token: String,
    client: reqwest::Client,
    child: Mutex<Child>,
}

#[derive(Serialize)]
struct ApiResponse {
    status: u16,
    body: String,
}

fn sidecar_path(app: &AppHandle) -> Result<PathBuf, String> {
    let mut candidates = Vec::new();
    if let Ok(executable) = std::env::current_exe() {
        if let Some(folder) = executable.parent() {
            candidates.push(folder.join("omega-core.exe"));
            candidates.push(folder.join("omega-core-x86_64-pc-windows-msvc.exe"));
        }
    }
    if let Ok(resource) = app.path().resource_dir() {
        candidates.push(resource.join("omega-core.exe"));
        candidates.push(resource.join("omega-core-x86_64-pc-windows-msvc.exe"));
    }
    if let Ok(current) = std::env::current_dir() {
        candidates.push(current.join("src-tauri/binaries/omega-core-x86_64-pc-windows-msvc.exe"));
        candidates.push(current.join("apps/desktop/src-tauri/binaries/omega-core-x86_64-pc-windows-msvc.exe"));
    }
    candidates
        .into_iter()
        .find(|path| path.is_file())
        .ok_or_else(|| "OMEGA local core is missing from the installation".to_string())
}

fn launch_core(app: &AppHandle) -> Result<CoreState, String> {
    let listener = TcpListener::bind("127.0.0.1:0").map_err(|error| error.to_string())?;
    let port = listener.local_addr().map_err(|error| error.to_string())?.port();
    drop(listener);
    let token = Uuid::new_v4().to_string();
    let binary = sidecar_path(app)?;
    let mut command = Command::new(binary);
    command
        .args(["--host", "127.0.0.1", "--port", &port.to_string(), "--token", &token])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    #[cfg(windows)]
    command.creation_flags(CREATE_NO_WINDOW);
    let child = command.spawn().map_err(|error| format!("OMEGA local core could not start: {error}"))?;
    Ok(CoreState {
        base_url: format!("http://127.0.0.1:{port}"),
        token,
        client: reqwest::Client::builder().timeout(std::time::Duration::from_secs(7200)).build().map_err(|error| error.to_string())?,
        child: Mutex::new(child),
    })
}

#[tauri::command]
async fn api_request(
    method: String,
    path: String,
    body: Option<Value>,
    state: State<'_, CoreState>,
) -> Result<ApiResponse, String> {
    if !path.starts_with("/api/") || path.contains("..") {
        return Err("Invalid local API path".into());
    }
    let url = format!("{}{}", state.base_url, path);
    let request = match method.as_str() {
        "GET" => state.client.get(url),
        "POST" => state.client.post(url),
        _ => return Err("Unsupported local API method".into()),
    }
    .bearer_auth(&state.token);
    let request = if let Some(payload) = body { request.json(&payload) } else { request };
    let response = request.send().await.map_err(|error| format!("OMEGA local core is unavailable: {error}"))?;
    let status = response.status().as_u16();
    let body = response.text().await.map_err(|error| error.to_string())?;
    Ok(ApiResponse { status, body })
}

fn install_tray(app: &AppHandle) -> tauri::Result<()> {
    let show = MenuItem::with_id(app, "show", "Open OMEGA", true, None::<&str>)?;
    let quit = MenuItem::with_id(app, "quit", "Quit", true, None::<&str>)?;
    let menu = Menu::with_items(app, &[&show, &quit])?;
    let mut builder = TrayIconBuilder::with_id("omega-tray").menu(&menu).tooltip("OMEGA");
    if let Some(icon) = app.default_window_icon() {
        builder = builder.icon(icon.clone());
    }
    builder.on_menu_event(|app, event| match event.id.as_ref() {
        "show" => {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }
        "quit" => app.exit(0),
        _ => {}
    }).build(app)?;
    Ok(())
}

pub fn run() {
    let app = tauri::Builder::default()
        .setup(|app| {
            let state = launch_core(app.handle()).map_err(std::io::Error::other)?;
            app.manage(state);
            install_tray(app.handle())?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = window.hide();
            }
        })
        .invoke_handler(tauri::generate_handler![api_request])
        .build(tauri::generate_context!())
        .expect("OMEGA desktop could not initialize");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = handle.try_state::<CoreState>() {
                if let Ok(mut child) = state.child.lock() {
                    let _ = child.kill();
                    let _ = child.wait();
                }
            }
        }
    });
}
