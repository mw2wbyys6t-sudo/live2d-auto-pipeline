use std::{
    fs,
    path::{Path, PathBuf},
    sync::Mutex,
    time::{SystemTime, UNIX_EPOCH},
};

use serde::{Deserialize, Serialize};

static WRITE_LOCK: Mutex<()> = Mutex::new(());
const WINDOW_FILE: &str = "main-window-state.json";
const PET_KEEP_FILE: &str = "keep-pet.json";

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct SavedWindowState {
    pub width: f32,
    pub height: f32,
    pub x: Option<f32>,
    pub y: Option<f32>,
    pub maximized: bool,
}

impl Default for SavedWindowState {
    fn default() -> Self {
        Self {
            width: 1280.0,
            height: 800.0,
            x: None,
            y: None,
            maximized: false,
        }
    }
}

impl SavedWindowState {
    pub fn is_valid(&self) -> bool {
        self.width.is_finite()
            && self.height.is_finite()
            && self.width >= 800.0
            && self.height >= 540.0
            && self.width <= 7680.0
            && self.height <= 4320.0
            && self.x.is_none_or(|v| v.is_finite() && v.abs() <= 16384.0)
            && self.y.is_none_or(|v| v.is_finite() && v.abs() <= 16384.0)
    }
}

/// Multi-monitor safe axis clamping (migrated from legacy desktop/src/window_state.rs).
#[allow(dead_code)]
pub fn fit_axis(
    offset: f64,
    length: f64,
    scale: f64,
    origin: i32,
    available: u32,
    frame: u32,
) -> (i32, u32) {
    let available = available.max(1);
    let frame = frame.min(available - 1);
    let usable = (available - frame).max(1) as f64;
    let size = (length * scale).round().clamp(1.0, usable) as u32;
    let max_offset = (usable - size as f64).max(0.0);
    let clamped_offset = (offset * scale).round().clamp(0.0, max_offset);
    let position = (origin as f64 + clamped_offset).clamp(i32::MIN as f64, i32::MAX as f64) as i32;
    (position, size)
}

fn write_json_atomic(path: &Path, value: &impl Serialize) -> Result<(), String> {
    let _guard = WRITE_LOCK
        .lock()
        .map_err(|_| "窗口状态写入锁异常".to_owned())?;
    let data = serde_json::to_vec_pretty(value).map_err(|e| format!("序列化失败：{e}"))?;
    let parent = path.parent().ok_or_else(|| "状态文件目录无效".to_owned())?;
    fs::create_dir_all(parent).map_err(|e| format!("创建目录失败：{e}"))?;
    let tmp = path.with_extension("json.tmp");
    fs::write(&tmp, data).map_err(|e| format!("写入临时文件失败：{e}"))?;
    fs::rename(&tmp, path).map_err(|e| format!("原子落盘失败：{e}"))?;
    Ok(())
}

pub fn load_window_state() -> SavedWindowState {
    let Some(dir) = crate::recent::settings_dir() else {
        return SavedWindowState::default();
    };
    load_window_state_from(&dir.join(WINDOW_FILE))
}

pub fn load_window_state_from(path: &Path) -> SavedWindowState {
    let Ok(bytes) = fs::read(path) else {
        return SavedWindowState::default();
    };
    match serde_json::from_slice::<SavedWindowState>(&bytes) {
        Ok(state) if state.is_valid() => state,
        _ => SavedWindowState::default(),
    }
}

pub fn save_window_state(state: &SavedWindowState) {
    if !state.is_valid() {
        return;
    }
    if let Some(dir) = crate::recent::settings_dir() {
        let _ = write_json_atomic(&dir.join(WINDOW_FILE), state);
    }
}

#[cfg_attr(not(target_os = "windows"), allow(dead_code))]
pub fn load_keep_pet() -> bool {
    let Some(dir) = crate::recent::settings_dir() else {
        return true;
    };
    load_keep_pet_from(&dir.join(PET_KEEP_FILE))
}

pub fn load_keep_pet_from(path: &Path) -> bool {
    let Ok(bytes) = fs::read(path) else {
        return true;
    };
    serde_json::from_slice::<bool>(&bytes).unwrap_or(true)
}

#[cfg_attr(not(target_os = "windows"), allow(dead_code))]
pub fn save_keep_pet(keep: bool) {
    if let Some(dir) = crate::recent::settings_dir() {
        let _ = write_json_atomic(&dir.join(PET_KEEP_FILE), &keep);
    }
}

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct WindowSurface {
    pub left: i32,
    pub right: i32,
    pub top: i32,
}

#[cfg(target_os = "windows")]
mod win_surfaces {
    use super::WindowSurface;
    use std::ffi::c_void;

    type Hwnd = *mut c_void;

    #[repr(C)]
    #[derive(Default)]
    struct Rect {
        left: i32,
        top: i32,
        right: i32,
        bottom: i32,
    }

    #[link(name = "user32")]
    unsafe extern "system" {
        fn EnumWindows(callback: unsafe extern "system" fn(Hwnd, isize) -> i32, data: isize) -> i32;
        fn IsWindowVisible(window: Hwnd) -> i32;
        fn IsIconic(window: Hwnd) -> i32;
        fn GetWindowRect(window: Hwnd, rect: *mut Rect) -> i32;
        fn GetWindowThreadProcessId(window: Hwnd, process: *mut u32) -> u32;
        fn GetWindowLongW(window: Hwnd, index: i32) -> i32;
    }

    #[link(name = "dwmapi")]
    unsafe extern "system" {
        fn DwmGetWindowAttribute(
            window: Hwnd,
            attribute: u32,
            value: *mut c_void,
            size: u32,
        ) -> i32;
    }

    unsafe extern "system" fn collect(window: Hwnd, data: isize) -> i32 {
        let mut process = 0_u32;
        unsafe {
            GetWindowThreadProcessId(window, &mut process);
            if process == std::process::id()
                || IsWindowVisible(window) == 0
                || IsIconic(window) != 0
                || (GetWindowLongW(window, -20) & 0x80) != 0
            {
                return 1;
            }
            let mut cloaked: u32 = 0;
            DwmGetWindowAttribute(window, 14, &mut cloaked as *mut _ as *mut c_void, 4);
            if cloaked != 0 {
                return 1;
            }
            let mut rect = Rect::default();
            if DwmGetWindowAttribute(
                window,
                9,
                &mut rect as *mut _ as *mut c_void,
                std::mem::size_of::<Rect>() as u32,
            ) != 0
                && GetWindowRect(window, &mut rect) == 0
            {
                return 1;
            }
            if rect.right > rect.left && rect.bottom > rect.top {
                (*(data as *mut Vec<WindowSurface>)).push(WindowSurface {
                    left: rect.left,
                    right: rect.right,
                    top: rect.top,
                });
            }
        }
        1
    }

    pub fn query() -> Result<Vec<WindowSurface>, String> {
        let mut surfaces = Vec::new();
        let ok = unsafe { EnumWindows(collect, &mut surfaces as *mut _ as isize) };
        if ok == 0 {
            return Err(std::io::Error::last_os_error().to_string());
        }
        Ok(surfaces)
    }
}

/// Query visible foreground window top edges for desktop pet window-docking.
#[allow(dead_code)]
pub fn query_window_surfaces() -> Result<Vec<WindowSurface>, String> {
    #[cfg(target_os = "windows")]
    {
        win_surfaces::query()
    }
    #[cfg(not(target_os = "windows"))]
    {
        Ok(Vec::new())
    }
}

fn copy_model_reference(root: &Path, dest: &Path, value: &serde_json::Value) -> Result<usize, String> {
    match value {
        serde_json::Value::String(name) => {
            if name.contains(['\\', ':', '?', '#'])
                || name.split('/').any(|p| p.is_empty() || p == "." || p == "..")
            {
                return Err(format!("模型资源路径不安全：{name}"));
            }
            let source = root
                .join(name)
                .canonicalize()
                .map_err(|e| format!("模型引用文件不存在（{name}）：{e}"))?;
            if !source.starts_with(root) {
                return Err(format!("模型资源越界：{name}"));
            }
            let target = dest.join(name);
            let parent = target
                .parent()
                .ok_or_else(|| format!("目标路径无效：{name}"))?;
            fs::create_dir_all(parent).map_err(|e| format!("创建资源目录失败：{e}"))?;
            fs::copy(&source, &target).map_err(|e| format!("复制模型资源失败（{name}）：{e}"))?;
            Ok(1)
        }
        serde_json::Value::Array(items) => {
            let mut count = 0;
            for item in items {
                count += copy_model_reference(root, dest, item)?;
            }
            Ok(count)
        }
        serde_json::Value::Object(map) => {
            let mut count = 0;
            for (key, item) in map {
                if matches!(
                    key.as_str(),
                    "File"
                        | "Moc"
                        | "Textures"
                        | "Physics"
                        | "Bindings"
                        | "Pose"
                        | "UserData"
                        | "DisplayInfo"
                        | "Expressions"
                        | "Motions"
                ) || item.is_array()
                    || item.is_object()
                {
                    count += copy_model_reference(root, dest, item)?;
                }
            }
            Ok(count)
        }
        _ => Ok(0),
    }
}

/// Build a self-contained standalone desktop pet package (`pet.json` + referenced model files),
/// migrated from legacy `desktop/src/pet.rs::pet_package` with strict canonical path containment.
pub fn build_pet_package(
    model_file: &Path,
    settings: serde_json::Value,
    out_root: &Path,
) -> Result<(PathBuf, usize), String> {
    let source = model_file
        .canonicalize()
        .map_err(|e| format!("无法打开模型文件：{e}"))?;
    let file_name = source
        .file_name()
        .and_then(|n| n.to_str())
        .ok_or_else(|| "模型文件名无效".to_owned())?;
    if !file_name.ends_with(".model3.json") && !file_name.ends_with("model3.json") {
        return Err("请选择有效的 .model3.json 模型文件".to_owned());
    }
    let bytes = fs::read(&source).map_err(|e| format!("读取模型清单失败：{e}"))?;
    let doc: serde_json::Value =
        serde_json::from_slice(&bytes).map_err(|e| format!("model3.json 解析失败：{e}"))?;
    let refs = doc
        .get("FileReferences")
        .ok_or_else(|| "model3.json 缺少 FileReferences 字段".to_owned())?;
    let root = source
        .parent()
        .ok_or_else(|| "模型所在目录不存在".to_owned())?;
    let stamp = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_err(|e| format!("系统时间异常：{e}"))?
        .as_millis();
    let dest = out_root.join("pet-packages").join(format!("pet-{stamp}"));
    if dest.starts_with(root) {
        return Err("输出目录不能位于模型源目录内部".to_owned());
    }
    let model_dest = dest.join("model");
    fs::create_dir_all(&model_dest).map_err(|e| format!("创建打包目录失败：{e}"))?;
    let copied = copy_model_reference(root, &model_dest, refs)?;
    fs::copy(&source, model_dest.join(file_name))
        .map_err(|e| format!("复制 model3.json 失败：{e}"))?;
    let manifest = serde_json::json!({
        "schema_version": 1,
        "runtime": "pygmalion-native-studio",
        "model": format!("model/{file_name}"),
        "referenced_files": copied,
        "settings": settings,
    });
    write_json_atomic(&dest.join("pet.json"), &manifest)?;
    Ok((dest, copied + 1))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fit_axis_clamps_within_monitor_work_area() {
        assert_eq!(fit_axis(100.0, 1280.0, 1.0, 0, 1920, 16), (100, 1280));
        assert_eq!(fit_axis(-500.0, 1280.0, 1.0, 0, 1920, 16), (0, 1280));
        assert_eq!(fit_axis(9000.0, 1280.0, 1.0, 0, 1920, 16), (624, 1280));
        assert_eq!(fit_axis(0.0, 3000.0, 1.0, -1920, 1920, 16), (-1920, 1904));
    }

    #[test]
    fn window_state_and_keep_pet_roundtrip() {
        let dir = tempfile::tempdir().expect("tempdir");
        let wpath = dir.path().join(WINDOW_FILE);
        let state = SavedWindowState {
            width: 1440.0,
            height: 900.0,
            x: Some(120.0),
            y: Some(80.0),
            maximized: true,
        };
        write_json_atomic(&wpath, &state).expect("write window state");
        assert_eq!(load_window_state_from(&wpath), state);

        let kpath = dir.path().join(PET_KEEP_FILE);
        write_json_atomic(&kpath, &false).expect("write keep_pet");
        assert!(!load_keep_pet_from(&kpath));
    }

    #[test]
    fn build_pet_package_copies_only_referenced_files_and_blocks_traversal() {
        let dir = tempfile::tempdir().expect("tempdir");
        let src = dir.path().join("model_src");
        fs::create_dir_all(src.join("textures")).expect("mkdir");
        fs::write(src.join("char.moc3"), b"mock-moc").expect("moc");
        fs::write(src.join("textures/tex0.png"), b"mock-png").expect("tex");
        fs::write(src.join("unused_secret.txt"), b"must-not-copy").expect("secret");
        let manifest = src.join("char.model3.json");
        fs::write(
            &manifest,
            r#"{"Version":3,"FileReferences":{"Moc":"char.moc3","Textures":["textures/tex0.png"]}}"#,
        )
        .expect("manifest");

        let out = dir.path().join("exports");
        let (pkg, count) =
            build_pet_package(&manifest, serde_json::json!({"topmost": true}), &out)
                .expect("package");
        assert_eq!(count, 3);
        assert!(pkg.join("pet.json").is_file());
        assert!(pkg.join("model/char.model3.json").is_file());
        assert!(pkg.join("model/textures/tex0.png").is_file());
        assert!(!pkg.join("model/unused_secret.txt").exists());

        // Traversal attempt must fail closed
        let evil = src.join("evil.model3.json");
        fs::write(
            &evil,
            r#"{"Version":3,"FileReferences":{"Moc":"../escape.moc3"}}"#,
        )
        .expect("evil");
        assert!(build_pet_package(&evil, serde_json::json!({}), &out).is_err());
    }
}
