use std::{
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
};

use serde::{de::DeserializeOwned, Serialize};

use crate::{compliance::ConsentState, i18n::Lang, recent, theme::ThemeMode};

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
#[serde(default)]
pub struct AppSettings {
    pub lang: Lang,
    pub panels: crate::panel_layout::Preferences,
    pub atelier:crate::atelier::Preferences,
    pub theme: ThemeMode,
    pub consent: ConsentState,
    pub show_left_panel: bool,
    pub show_right_panel: bool,
    pub show_log_drawer: bool,
    pub expert_mode: bool,
    pub max_concurrent_pets: usize,
    pub pet_cpu_budget_pct: u8,
}

impl Default for AppSettings {
    fn default() -> Self {
        Self {
            lang: Lang::Zh,
            panels: Default::default(),
            atelier: Default::default(),
            theme: ThemeMode::Dark,
            consent: ConsentState::default(),
            show_left_panel: true,
            show_right_panel: true,
            show_log_drawer: false,
            expert_mode: false,
            max_concurrent_pets: 2,
            pet_cpu_budget_pct: 10,
        }
    }
}

pub fn load_settings() -> AppSettings {
    let Some(path) = recent::settings_dir().map(|d| d.join("settings.json")) else {
        return AppSettings::default();
    };
    let Ok(bytes) = fs::read(path) else {
        return AppSettings::default();
    };
    serde_json::from_slice(&bytes).unwrap_or_default()
}

pub fn save_settings(settings: &AppSettings) -> io::Result<PathBuf> {
    let dir = recent::settings_dir()
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "无法确定本地配置目录"))?;
    let path = dir.join("settings.json");
    write_json_atomic(&path, settings)?;
    Ok(path)
}

/// Validates a project/model/pet ID against path traversal and Windows reserved names.
pub fn validate_id(id: &str) -> Result<String, String> {
    let trimmed = id.trim();
    if trimmed.is_empty() || trimmed.len() > 64 {
        return Err("ID 长度必须为 1–64 个字符".into());
    }
    if !trimmed
        .chars()
        .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    {
        return Err("ID 仅允许 ASCII 字母、数字、连字符 (-) 和下划线 (_)".into());
    }
    let upper = trimmed.to_ascii_uppercase();
    let reserved = matches!(
        upper.as_str(),
        "CON"
            | "PRN"
            | "AUX"
            | "NUL"
            | "COM1"
            | "COM2"
            | "COM3"
            | "COM4"
            | "COM5"
            | "COM6"
            | "COM7"
            | "COM8"
            | "COM9"
            | "LPT1"
            | "LPT2"
            | "LPT3"
            | "LPT4"
            | "LPT5"
            | "LPT6"
            | "LPT7"
            | "LPT8"
            | "LPT9"
    );
    if reserved {
        return Err(format!("ID 不能使用系统保留名称：{trimmed}"));
    }
    Ok(trimmed.to_owned())
}

#[derive(Clone, Debug)]
pub struct WorkspaceLayout {
    pub root: PathBuf,
}

impl WorkspaceLayout {
    pub fn default_root() -> Option<PathBuf> {
        recent::settings_dir().map(|d| d.join("workspace"))
    }

    pub fn open(root: PathBuf) -> io::Result<Self> {
        for sub in ["projects", "models", "pets", "voices", "cache"] {
            fs::create_dir_all(root.join(sub))?;
        }
        Ok(Self { root })
    }

    pub fn project_dir(&self, id: &str) -> Result<PathBuf, String> {
        let safe = validate_id(id)?;
        Ok(self.root.join("projects").join(safe))
    }

    #[allow(dead_code)]
    pub fn model_dir(&self, id: &str) -> Result<PathBuf, String> {
        let safe = validate_id(id)?;
        Ok(self.root.join("models").join(safe))
    }

    #[allow(dead_code)]
    pub fn pet_dir(&self, id: &str) -> Result<PathBuf, String> {
        let safe = validate_id(id)?;
        Ok(self.root.join("pets").join(safe))
    }

    #[allow(dead_code)]
    pub fn voices_dir(&self) -> PathBuf {
        self.root.join("voices")
    }
}

pub fn write_json_atomic<T: Serialize>(path: &Path, value: &T) -> io::Result<()> {
    let parent = path
        .parent()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "目标路径缺少父目录"))?;
    fs::create_dir_all(parent)?;
    let mut temp = tempfile::NamedTempFile::new_in(parent)?;
    let payload = serde_json::to_vec_pretty(value)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))?;
    temp.write_all(&payload)?;
    temp.as_file().sync_all()?;
    temp.persist(path).map_err(|e| e.error)?;
    Ok(())
}

#[allow(dead_code)]
pub fn read_json<T: DeserializeOwned>(path: &Path) -> io::Result<T> {
    let bytes = fs::read(path)?;
    serde_json::from_slice(&bytes).map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_traversal_and_reserved_ids() {
        for bad in ["", "../etc", "a/b", "a\\b", "CON", "nul", "中文", "a b"] {
            assert!(validate_id(bad).is_err(), "expected reject for {bad:?}");
        }
        assert!(validate_id(&"a".repeat(65)).is_err());
        assert_eq!(validate_id("char_01-demo").unwrap(), "char_01-demo");
    }

    #[test]
    fn workspace_layout_and_atomic_json_roundtrip() {
        let tmp = tempfile::tempdir().unwrap();
        let ws = WorkspaceLayout::open(tmp.path().join("ws")).unwrap();
        let proj = ws.project_dir("demo_01").unwrap();
        assert!(ws.root.join("projects").is_dir());
        assert!(ws.root.join("models").is_dir());
        assert!(ws.root.join("pets").is_dir());
        assert!(ws.voices_dir().is_dir());
        assert!(ws.model_dir("m1").unwrap().ends_with("models/m1"));
        assert!(ws.pet_dir("p1").unwrap().ends_with("pets/p1"));

        let s = AppSettings {
            lang: Lang::En,
            theme: ThemeMode::Light,
            max_concurrent_pets: 3,
            ..Default::default()
        };
        let path = proj.join("settings.json");
        write_json_atomic(&path, &s).unwrap();
        let loaded: AppSettings = read_json(&path).unwrap();
        assert_eq!(loaded.lang, Lang::En);
        assert_eq!(loaded.theme, ThemeMode::Light);
        assert_eq!(loaded.max_concurrent_pets, 3);
    }
}
