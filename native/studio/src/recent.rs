use std::{fs, path::PathBuf};

use crate::PathAction;

const LIMIT: usize = 6;

#[derive(Clone, serde::Deserialize, serde::Serialize)]
pub struct Entry {
    pub path: PathBuf,
    pub action: PathAction,
}

pub(crate) fn settings_dir() -> Option<PathBuf> {
    let base = if cfg!(windows) {
        std::env::var_os("LOCALAPPDATA").map(PathBuf::from)
    } else {
        std::env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .or_else(|| {
                std::env::var_os("HOME").map(|home| {
                    PathBuf::from(home).join(if cfg!(target_os = "macos") {
                        "Library/Application Support"
                    } else {
                        ".config"
                    })
                })
            })
    };
    // v0.10.13 起使用全新 profile 子树，忽略旧版本留下的 recent/settings/workspace。
    Some(base?.join("Pygmalion Studio").join("profile"))
}

pub fn load() -> Vec<Entry> {
    let Some(path) = settings_dir().map(|path| path.join("recent.json")) else {
        return Vec::new();
    };
    let Ok(file) = fs::File::open(path) else {
        return Vec::new();
    };
    let mut entries: Vec<Entry> = serde_json::from_reader(file).unwrap_or_default();
    entries.retain(|entry| {
        matches!(
            entry.action,
            PathAction::Image
                | PathAction::Reopen
                | PathAction::ImportPng
                | PathAction::ImportPsd
                | PathAction::ImportComplexPsd
                | PathAction::OpenProject
        )
    });
    entries.truncate(LIMIT);
    entries
}

pub fn remember(entries: &mut Vec<Entry>, mut entry: Entry) -> std::io::Result<()> {
    entry.path = entry.path.canonicalize()?;
    entries.retain(|item| item.path != entry.path || item.action != entry.action);
    entries.insert(0, entry);
    entries.truncate(LIMIT);
    if let Some(path) = settings_dir().map(|path| path.join("recent.json")) {
        let parent = path.parent().expect("recent storage has a parent");
        fs::create_dir_all(parent)?;
        let mut temp = tempfile::NamedTempFile::new_in(parent)?;
        serde_json::to_writer(&mut temp, entries)?;
        temp.persist(path)?;
    }
    Ok(())
}
