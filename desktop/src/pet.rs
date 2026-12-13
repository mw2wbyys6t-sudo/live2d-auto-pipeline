use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder, PhysicalPosition};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

#[derive(Serialize, Deserialize)]
struct Position { x: i32, y: i32 }
fn position_file(app: &AppHandle, label: &str) -> Result<PathBuf, String> {
    let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    Ok(dir.join(format!("{label}-position.json")))
}
fn pet(window: &tauri::WebviewWindow) -> Result<(), String> {
    if window.label().starts_with("pet-") { Ok(()) } else { Err("仅桌宠窗口可调用".into()) }
}
#[tauri::command]
pub fn pet_launch(app: AppHandle, model_url: String, instance: u8) -> Result<String, String> {
    if instance > 7 { return Err("最多运行八个角色".into()); }
    let base = app.state::<super::Runtime>().origin()?;
    let allowed = base.origin();
    let model = base.join(&model_url).map_err(|e| e.to_string())?;
    if model.origin() != base.origin() { return Err("模型必须来自本机后端".into()); }
    let label = format!("pet-{instance}");
    if let Some(window) = app.get_webview_window(&label) { window.close().map_err(|e| e.to_string())?; }
    let mut url = base.join("/pet?runtime=1").unwrap();
    url.query_pairs_mut().append_pair("model", model.as_str());
    let window = WebviewWindowBuilder::new(&app, &label, WebviewUrl::External(url))
        .title("Pygmalion 桌宠").inner_size(360., 480.).decorations(false).transparent(true)
        .always_on_top(true).skip_taskbar(true).resizable(false)
        .on_navigation(move |url| url.origin() == allowed)
        .on_new_window(|_, _| tauri::webview::NewWindowResponse::Deny)
        .build().map_err(|e| e.to_string())?;
    if let Ok(path) = position_file(&app, &label) {
        if let Ok(data) = std::fs::read(path) {
            if let Ok(pos) = serde_json::from_slice::<Position>(&data) {
                let monitors = window.available_monitors().map_err(|e| e.to_string())?;
                if monitors.iter().any(|m| { let p = m.position(); let s = m.size(); pos.x >= p.x && pos.x < p.x + s.width as i32 && pos.y >= p.y && pos.y < p.y + s.height as i32 }) {
                    window.set_position(PhysicalPosition::new(pos.x, pos.y)).map_err(|e| e.to_string())?;
                }
            }
        }
    }
    Ok(label)
}
#[tauri::command]
pub fn pet_stop(app: AppHandle) -> Result<(), String> {
    for (label, window) in app.webview_windows() { if label.starts_with("pet-") { window.close().map_err(|e| e.to_string())?; } }
    Ok(())
}
#[tauri::command]
pub fn pet_cursor(window: tauri::WebviewWindow) -> Result<serde_json::Value, String> {
    pet(&window)?;
    let cursor = window.cursor_position().map_err(|e| e.to_string())?;
    let position = window.outer_position().map_err(|e| e.to_string())?;
    let size = window.outer_size().map_err(|e| e.to_string())?;
    let monitor = window.current_monitor().map_err(|e| e.to_string())?.ok_or("没有显示器")?;
    let mp = monitor.position(); let ms = monitor.size();
    Ok(serde_json::json!({"x": cursor.x-position.x as f64,"y":cursor.y-position.y as f64,"width":size.width,"height":size.height,"windowX":position.x,"windowY":position.y,"left":mp.x,"top":mp.y,"right":mp.x+ms.width as i32-size.width as i32,"bottom":mp.y+ms.height as i32-size.height as i32}))
}
#[derive(Serialize)]
pub struct Surface { left: i32, right: i32, top: i32 }

#[cfg(target_os = "windows")]
mod window_surfaces {
    use super::Surface;
    use std::ffi::c_void;
    type Hwnd = *mut c_void;
    #[repr(C)]
    #[derive(Default)]
    struct Rect { left: i32, top: i32, right: i32, bottom: i32 }
    #[link(name = "user32")]
    extern "system" {
        fn EnumWindows(callback: unsafe extern "system" fn(Hwnd, isize) -> i32, data: isize) -> i32;
        fn IsWindowVisible(window: Hwnd) -> i32;
        fn IsIconic(window: Hwnd) -> i32;
        fn GetWindowRect(window: Hwnd, rect: *mut Rect) -> i32;
        fn GetWindowThreadProcessId(window: Hwnd, process: *mut u32) -> u32;
        fn GetWindowLongW(window: Hwnd, index: i32) -> i32;
    }
    #[link(name = "dwmapi")]
    extern "system" {
        fn DwmGetWindowAttribute(window: Hwnd, attribute: u32, value: *mut c_void, size: u32) -> i32;
    }
    unsafe extern "system" fn collect(window: Hwnd, data: isize) -> i32 {
        let mut process = 0;
        GetWindowThreadProcessId(window, &mut process);
        if process == std::process::id() || IsWindowVisible(window) == 0 || IsIconic(window) != 0 || GetWindowLongW(window, -20) & 0x80 != 0 { return 1; }
        let mut cloaked: u32 = 0;
        DwmGetWindowAttribute(window, 14, &mut cloaked as *mut _ as *mut c_void, 4);
        if cloaked != 0 { return 1; }
        let mut rect = Rect::default();
        if DwmGetWindowAttribute(window, 9, &mut rect as *mut _ as *mut c_void, std::mem::size_of::<Rect>() as u32) != 0 && GetWindowRect(window, &mut rect) == 0 { return 1; }
        if rect.right > rect.left && rect.bottom > rect.top {
            (*(data as *mut Vec<Surface>)).push(Surface { left: rect.left, right: rect.right, top: rect.top });
        }
        1
    }
    pub fn query() -> Result<Vec<Surface>, String> {
        let mut surfaces = Vec::new();
        if unsafe { EnumWindows(collect, &mut surfaces as *mut _ as isize) } == 0 { return Err(std::io::Error::last_os_error().to_string()); }
        Ok(surfaces)
    }
}

#[tauri::command]
pub fn pet_surfaces(window: tauri::WebviewWindow) -> Result<Vec<Surface>, String> {
    pet(&window)?;
    #[cfg(target_os = "windows")]
    { window_surfaces::query() }
    #[cfg(not(target_os = "windows"))]
    { Ok(Vec::new()) }
}

#[tauri::command]
pub fn pet_passthrough(window: tauri::WebviewWindow, enabled: bool) -> Result<(), String> { pet(&window)?; window.set_ignore_cursor_events(enabled).map_err(|e| e.to_string()) }
#[tauri::command]
pub fn pet_drag(window: tauri::WebviewWindow) -> Result<(), String> { pet(&window)?; window.start_dragging().map_err(|e| e.to_string()) }
#[tauri::command]
pub fn pet_move(window: tauri::WebviewWindow, x: i32, y: i32) -> Result<(), String> { pet(&window)?; window.set_position(PhysicalPosition::new(x,y)).map_err(|e| e.to_string()) }
pub fn save_position(window: &tauri::Window) {
    if !window.label().starts_with("pet-") { return; }
    if let (Ok(pos), Ok(path)) = (window.outer_position(), position_file(window.app_handle(), window.label())) {
        if let Ok(data) = serde_json::to_vec(&Position { x:pos.x, y:pos.y }) { let _ = std::fs::write(path, data); }
    }
}
fn copy_reference(root: &Path, dest: &Path, value: &serde_json::Value) -> Result<(), String> {
    match value {
        serde_json::Value::String(name) => {
            if name.contains(['\\', ':', '?', '#']) || name.split('/').any(|p| p.is_empty() || p == "." || p == "..") { return Err("模型资源路径不安全".into()); }
            let source = root.join(name).canonicalize().map_err(|e| e.to_string())?;
            if !source.starts_with(root) { return Err("模型资源超出模型目录".into()); }
            let target = dest.join(name);
            std::fs::create_dir_all(target.parent().unwrap()).map_err(|e| e.to_string())?;
            std::fs::copy(source, target).map_err(|e| e.to_string())?;
        }
        serde_json::Value::Array(items) => for item in items { copy_reference(root, dest, item)?; },
        serde_json::Value::Object(items) => for (key, item) in items { if key == "File" || key == "Moc" || key == "Textures" || key == "Physics" || key == "Bindings" || key == "Pose" || key == "UserData" || key == "DisplayInfo" || key == "Expressions" || key == "Motions" { copy_reference(root, dest, item)?; } else if item.is_array() || item.is_object() { copy_reference(root, dest, item)?; } },
        _ => {}
    }
    Ok(())
}
#[tauri::command]
pub fn pet_package(app: AppHandle, model_file: String, settings: serde_json::Value) -> Result<String, String> {
    let source = PathBuf::from(model_file).canonicalize().map_err(|e| e.to_string())?;
    let doc: serde_json::Value = serde_json::from_slice(&std::fs::read(&source).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    if !source.to_string_lossy().ends_with("model3.json") || doc.get("FileReferences").is_none() { return Err("请选择 model3.json".into()); }
    let root = source.parent().ok_or("模型目录不存在")?;
    let stamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_err(|e| e.to_string())?.as_millis();
    let dest = app.path().app_data_dir().map_err(|e| e.to_string())?.join("pet-packages").join(stamp.to_string());
    if dest.starts_with(root) { return Err("输出目录不能在模型目录内".into()); }
    std::fs::create_dir_all(dest.join("model")).map_err(|e| e.to_string())?;
    copy_reference(root, &dest.join("model"), &doc["FileReferences"])?;
    std::fs::copy(&source, dest.join("model").join(source.file_name().unwrap())).map_err(|e| e.to_string())?;
    let manifest = serde_json::json!({"schema_version":1,"model":format!("model/{}",source.file_name().unwrap().to_string_lossy()),"settings":settings});
    std::fs::write(dest.join("pet.json"), serde_json::to_vec_pretty(&manifest).unwrap()).map_err(|e| e.to_string())?;
    Ok(dest.to_string_lossy().into_owned())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(target_os = "windows")]
    #[test]
    fn desktop_surface_query_returns_valid_rectangles() {
        let surfaces = window_surfaces::query().expect("Windows window enumeration failed");
        assert!(surfaces.iter().all(|surface| surface.right > surface.left));
    }
    #[test]
    fn package_copies_only_referenced_assets_and_rejects_escape() {
        let root = std::env::temp_dir().join(format!("pet-package-test-{}", std::process::id()));
        let source = root.join("source"); let output = root.join("output");
        std::fs::create_dir_all(&source).unwrap();
        std::fs::write(source.join("texture.png"), b"asset").unwrap();
        std::fs::write(source.join("private.txt"), b"private").unwrap();
        copy_reference(&source.canonicalize().unwrap(), &output, &serde_json::json!({"Textures":["texture.png"]})).unwrap();
        assert_eq!(std::fs::read(output.join("texture.png")).unwrap(), b"asset");
        assert!(!output.join("private.txt").exists());
        assert!(copy_reference(&source, &output, &serde_json::json!({"Moc":"../private.txt"})).is_err());
    }
}
