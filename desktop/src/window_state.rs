use serde::{Deserialize, Serialize};
use std::{fs, path::Path, sync::Mutex};
use tauri::{Manager, PhysicalPosition, PhysicalSize};

static WRITE_LOCK: Mutex<()> = Mutex::new(());
const WINDOW_FILE: &str = "main-window-state.json";
const PET_FILE: &str = "keep-pet.json";

#[derive(Serialize, Deserialize)]
struct WindowState {
    width: f64,
    height: f64,
    x: f64,
    y: f64,
    monitor_name: Option<String>,
    monitor_x: i32,
    monitor_y: i32,
    maximized: bool,
}

impl WindowState {
    fn valid(&self) -> bool {
        self.width.is_finite()
            && self.height.is_finite()
            && self.width > 0.0
            && self.height > 0.0
            && self.x.is_finite()
            && self.y.is_finite()
    }
}

fn read_state(path: &Path) -> Option<WindowState> {
    let state: WindowState = serde_json::from_slice(&fs::read(path).ok()?).ok()?;
    state.valid().then_some(state)
}

fn write_json(path: &Path, value: &impl Serialize) -> Result<(), String> {
    let _guard = WRITE_LOCK.lock().map_err(|e| e.to_string())?;
    let data = serde_json::to_vec(value).map_err(|e| e.to_string())?;
    let parent = path.parent().ok_or("状态文件目录不存在")?;
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    let temporary = path.with_extension("json.tmp");
    fs::write(&temporary, data).map_err(|e| e.to_string())?;
    fs::rename(&temporary, path).map_err(|e| e.to_string())
}

fn fit_axis(
    offset: f64,
    length: f64,
    scale: f64,
    origin: i32,
    available: u32,
    frame: u32,
) -> (i32, u32) {
    let available = available.max(1);
    let frame = frame.min(available - 1);
    let size = (length * scale)
        .round()
        .clamp(1.0, (available - frame) as f64) as u32;
    let offset = (offset * scale)
        .round()
        .clamp(0.0, (available - size - frame) as f64);
    let position = (origin as f64 + offset).clamp(i32::MIN as f64, i32::MAX as f64) as i32;
    (position, size)
}

pub fn restore(window: &tauri::WebviewWindow) {
    if window.label() != "main" {
        return;
    }
    let Ok(directory) = window.app_handle().path().app_data_dir() else {
        return;
    };
    let Some(state) = read_state(&directory.join(WINDOW_FILE)) else {
        return;
    };
    let Ok(monitors) = window.available_monitors() else {
        return;
    };
    let monitor = monitors
        .iter()
        .find(|monitor| {
            monitor.name() == state.monitor_name.as_ref()
                && monitor.position().x == state.monitor_x
                && monitor.position().y == state.monitor_y
        })
        .or_else(|| {
            state
                .monitor_name
                .as_ref()
                .and_then(|name| monitors.iter().find(|monitor| monitor.name() == Some(name)))
        });
    let fallback = window
        .current_monitor()
        .ok()
        .flatten()
        .or_else(|| window.primary_monitor().ok().flatten());
    let Some(monitor) = monitor.or(fallback.as_ref()).or(monitors.first()) else {
        return;
    };
    let scale = monitor.scale_factor();
    if !scale.is_finite() || scale <= 0.0 {
        return;
    }
    let area = monitor.work_area();
    let current_scale = window.scale_factor().unwrap_or(scale);
    let (frame_width, frame_height) = match (window.outer_size(), window.inner_size()) {
        (Ok(outer), Ok(inner)) if current_scale.is_finite() && current_scale > 0.0 => (
            (outer.width.saturating_sub(inner.width) as f64 * scale / current_scale).ceil() as u32,
            (outer.height.saturating_sub(inner.height) as f64 * scale / current_scale).ceil()
                as u32,
        ),
        _ => (0, 0),
    };
    let (x, width) = fit_axis(
        state.x,
        state.width.max(800.0),
        scale,
        area.position.x,
        area.size.width,
        frame_width,
    );
    let (y, height) = fit_axis(
        state.y,
        state.height.max(600.0),
        scale,
        area.position.y,
        area.size.height,
        frame_height,
    );
    // Small work areas can be below the main window's configured 800 × 600 logical minimum.
    let minimum = tauri::LogicalSize::new(
        800.0_f64.min(area.size.width.saturating_sub(frame_width).max(1) as f64 / scale),
        600.0_f64.min(area.size.height.saturating_sub(frame_height).max(1) as f64 / scale),
    );
    if window.unmaximize().is_err()
        || window.set_min_size(Some(minimum)).is_err()
        || window.set_position(PhysicalPosition::new(x, y)).is_err()
        || window.set_size(PhysicalSize::new(width, height)).is_err()
    {
        return;
    }
    if state.maximized {
        let _ = window.maximize();
    }
}

pub fn save(window: &tauri::Window) {
    if window.label() != "main"
        || window.is_minimized().unwrap_or(true)
        || window.is_fullscreen().unwrap_or(true)
    {
        return;
    }
    let Ok(directory) = window.app_handle().path().app_data_dir() else {
        return;
    };
    let path = directory.join(WINDOW_FILE);
    let Ok(maximized) = window.is_maximized() else {
        return;
    };
    if maximized {
        if let Some(mut state) = read_state(&path) {
            state.maximized = true;
            let _ = write_json(&path, &state);
            return;
        }
    }
    let (Ok(position), Ok(size), Ok(Some(monitor)), Ok(scale)) = (
        window.outer_position(),
        window.inner_size(),
        window.current_monitor(),
        window.scale_factor(),
    ) else {
        return;
    };
    if !scale.is_finite() || scale <= 0.0 || size.width == 0 || size.height == 0 {
        return;
    }
    let area = monitor.work_area();
    let state = WindowState {
        width: if maximized {
            1280.0
        } else {
            size.width as f64 / scale
        },
        height: if maximized {
            800.0
        } else {
            size.height as f64 / scale
        },
        x: if maximized {
            0.0
        } else {
            (position.x as f64 - area.position.x as f64) / scale
        },
        y: if maximized {
            0.0
        } else {
            (position.y as f64 - area.position.y as f64) / scale
        },
        monitor_name: monitor.name().cloned(),
        monitor_x: monitor.position().x,
        monitor_y: monitor.position().y,
        maximized,
    };
    let _ = write_json(&path, &state);
}

pub fn keep_pet(app: &tauri::AppHandle) -> bool {
    app.path()
        .app_data_dir()
        .ok()
        .and_then(|directory| fs::read(directory.join(PET_FILE)).ok())
        .and_then(|data| serde_json::from_slice::<bool>(&data).ok())
        .unwrap_or(true)
}

pub fn set_keep_pet(app: &tauri::AppHandle, enabled: bool) -> Result<(), String> {
    let directory = app.path().app_data_dir().map_err(|e| e.to_string())?;
    write_json(&directory.join(PET_FILE), &enabled)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn scales_logical_geometry_on_negative_origin_monitor() {
        assert_eq!(fit_axis(100.0, 800.0, 1.5, -1920, 1920, 16), (-1770, 1200));
    }

    #[test]
    fn clamps_offscreen_position_and_oversized_window() {
        assert_eq!(fit_axis(5000.0, 800.0, 1.0, 0, 1000, 16), (184, 800));
        assert_eq!(
            fit_axis(-5000.0, 3000.0, 2.0, -1280, 1280, 16),
            (-1280, 1264)
        );
    }

    #[test]
    fn rejects_invalid_geometry() {
        let mut state = WindowState {
            width: 1280.0,
            height: 800.0,
            x: 0.0,
            y: 0.0,
            monitor_name: None,
            monitor_x: 0,
            monitor_y: 0,
            maximized: false,
        };
        assert!(state.valid());
        state.width = 0.0;
        assert!(!state.valid());
        state.width = 1280.0;
        state.x = f64::NAN;
        assert!(!state.valid());
    }
}
