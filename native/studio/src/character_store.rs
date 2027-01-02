//! Local Multi-Character Lifecycle & Strict Data Isolation Store.
//!
//! Each character lives under `<workspace>/characters/<char_id>/` with its own
//! isolated `source.png`, `layers/`, `model/`, `motions/`, `project.json`, and
//! metadata entry in `characters/index.json` (written atomically). Switching,
//! creating, duplicating, renaming, archiving, or deleting a character never
//! touches another character's files or state.

use std::{
    fs,
    path::{Path, PathBuf},
    time::{SystemTime, UNIX_EPOCH},
};

use serde::{Deserialize, Serialize};

use crate::{
    Stage,
    inference::Segmentation,
    project,
    workspace_store::{WorkspaceLayout, validate_id, write_json_atomic},
};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CreationSource {
    #[default]
    Prompt,
    LocalImage,
    AssetLibrary,
    Duplicate,
    Blank,
    ImportModel,
}

impl CreationSource {
    #[allow(dead_code)]
    pub fn label(self) -> &'static str {
        self.label_lang(crate::i18n::Lang::Zh)
    }

    pub fn label_lang(self, lang: crate::i18n::Lang) -> &'static str {
        match self {
            Self::Prompt => lang.pick3("文字创作", "Text Prompt", "テキスト作成"),
            Self::LocalImage => lang.pick3("本地图片", "Local Image", "ローカル画像"),
            Self::AssetLibrary => lang.pick3("素材库", "Asset Library", "素材ライブラリ"),
            Self::Duplicate => lang.pick3("复制已有角色", "Duplicate", "既存から複製"),
            Self::Blank => lang.pick3("空白角色", "Blank", "新規空白"),
            Self::ImportModel => lang.pick3("导入模型包", "Import Model", "モデル読込"),
        }
    }

    pub const ALL: [Self; 6] = [
        Self::Prompt,
        Self::LocalImage,
        Self::AssetLibrary,
        Self::Duplicate,
        Self::Blank,
        Self::ImportModel,
    ];
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct CharacterRecord {
    pub id: String,
    pub name: String,
    pub description: String,
    pub creation_source: CreationSource,
    pub stage: Stage,
    pub layer_count: usize,
    pub has_source: bool,
    pub has_model: bool,
    pub voice_preset: String,
    pub archived: bool,
    pub created_at: u64,
    pub updated_at: u64,
}

impl Default for CharacterRecord {
    fn default() -> Self {
        Self {
            id: String::new(),
            name: "未命名角色".into(),
            description: String::new(),
            creation_source: CreationSource::Blank,
            stage: Stage::Create,
            layer_count: 0,
            has_source: false,
            has_model: false,
            voice_preset: "软萌萝莉".into(),
            archived: false,
            created_at: now_unix(),
            updated_at: now_unix(),
        }
    }
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
struct CharacterIndex {
    version: u32,
    active_id: Option<String>,
    characters: Vec<CharacterRecord>,
}

/// Interactive state for the "新建角色" modal + character switcher.
#[derive(Clone, Debug)]
pub struct CharacterStore {
    root: Option<PathBuf>,
    pub characters: Vec<CharacterRecord>,
    pub active_id: Option<String>,
    pub generation: u64,
    // New-character modal fields
    pub new_dialog_open: bool,
    pub new_name: String,
    pub new_desc: String,
    pub new_source: CreationSource,
    pub duplicate_from_id: Option<String>,
    // Manager UI search/rename state
    pub search: String,
    pub show_archived: bool,
    pub renaming_id: Option<String>,
    pub rename_buf: String,
}

impl Default for CharacterStore {
    fn default() -> Self {
        Self::open_default()
    }
}

fn now_unix() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn generate_character_id(existing: &[CharacterRecord]) -> String {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(1);
    let mut seq = (nanos as u64) ^ 0x5A17_9C3D_1102_4481;
    for attempt in 0..1024_u64 {
        let candidate = format!("char-{:012x}", (seq.wrapping_add(attempt * 2654435761)) & 0xFFFF_FFFF_FFFF);
        if !existing.iter().any(|c| c.id == candidate) {
            return candidate;
        }
        seq = seq.rotate_left(7).wrapping_mul(6364136223846793005);
    }
    format!("char-{}", existing.len() + 1)
}

impl CharacterStore {
    pub fn open_default() -> Self {
        let root = WorkspaceLayout::default_root().map(|r| r.join("characters"));
        Self::open_at(root)
    }

    pub fn open_at(root: Option<PathBuf>) -> Self {
        let mut store = Self {
            root,
            characters: Vec::new(),
            active_id: None,
            generation: 1,
            new_dialog_open: false,
            new_name: String::new(),
            new_desc: String::new(),
            new_source: CreationSource::Prompt,
            duplicate_from_id: None,
            search: String::new(),
            show_archived: false,
            renaming_id: None,
            rename_buf: String::new(),
        };
        store.reload();
        store
    }

    #[allow(dead_code)]
    pub fn root_dir(&self) -> Option<&Path> {
        self.root.as_deref()
    }

    pub fn character_dir(&self, id: &str) -> Result<PathBuf, String> {
        let safe = validate_id(id)?;
        let root = self
            .root
            .as_ref()
            .ok_or_else(|| "无法确定角色本地存储目录".to_owned())?;
        Ok(root.join(safe))
    }

    pub fn project_path(&self, id: &str) -> Result<PathBuf, String> {
        Ok(self.character_dir(id)?.join("project.json"))
    }

    pub fn thumbnail_path(&self, id: &str) -> Option<PathBuf> {
        let dir = self.character_dir(id).ok()?;
        for rel in ["source.png", "preview.png", "layers/face.png", "layers/hair_front.png"] {
            let candidate = dir.join(rel);
            if candidate.is_file() {
                return Some(candidate);
            }
        }
        None
    }

    pub fn active_record(&self) -> Option<&CharacterRecord> {
        let id = self.active_id.as_deref()?;
        self.characters.iter().find(|c| c.id == id)
    }

    pub fn active_name(&self) -> Option<&str> {
        self.active_record().map(|c| c.name.as_str())
    }

    pub fn reload(&mut self) {
        let Some(root) = &self.root else {
            return;
        };
        let index_path = root.join("index.json");
        let Ok(bytes) = fs::read(&index_path) else {
            return;
        };
        if let Ok(idx) = serde_json::from_slice::<CharacterIndex>(&bytes) {
            self.characters = idx.characters;
            self.active_id = idx
                .active_id
                .filter(|id| self.characters.iter().any(|c| &c.id == id));
        }
    }

    fn persist_index(&self) -> Result<(), String> {
        let root = self
            .root
            .as_ref()
            .ok_or_else(|| "无法确定角色本地存储目录".to_owned())?;
        fs::create_dir_all(root).map_err(|e| format!("无法创建角色目录：{e}"))?;
        let idx = CharacterIndex {
            version: 1,
            active_id: self.active_id.clone(),
            characters: self.characters.clone(),
        };
        write_json_atomic(&root.join("index.json"), &idx)
            .map_err(|e| format!("写入角色索引失败：{e}"))?;
        Ok(())
    }

    /// Create a new strictly isolated character folder + metadata record.
    pub fn create_character(
        &mut self,
        name: &str,
        description: &str,
        source: CreationSource,
    ) -> Result<CharacterRecord, String> {
        let trimmed = name.trim();
        let final_name = if trimmed.is_empty() {
            format!("新角色 {}", self.characters.len() + 1)
        } else {
            trimmed.chars().take(48).collect()
        };
        let id = generate_character_id(&self.characters);
        let dir = self.character_dir(&id)?;
        for sub in ["layers", "model", "motions"] {
            fs::create_dir_all(dir.join(sub))
                .map_err(|e| format!("创建角色隔离目录失败：{e}"))?;
        }
        let now = now_unix();
        let record = CharacterRecord {
            id: id.clone(),
            name: final_name,
            description: description.trim().chars().take(400).collect(),
            creation_source: source,
            stage: Stage::Create,
            layer_count: 0,
            has_source: false,
            has_model: false,
            voice_preset: "软萌萝莉".into(),
            archived: false,
            created_at: now,
            updated_at: now,
        };
        write_json_atomic(&dir.join("meta.json"), &record)
            .map_err(|e| format!("保存角色档案失败：{e}"))?;
        self.characters.insert(0, record.clone());
        self.active_id = Some(id);
        self.generation = self.generation.wrapping_add(1);
        self.persist_index()?;
        Ok(record)
    }

    /// Duplicate an existing character's isolated folder into a brand-new UUID directory.
    pub fn duplicate_character(
        &mut self,
        source_id: &str,
        new_name: Option<&str>,
    ) -> Result<CharacterRecord, String> {
        let src_rec = self
            .characters
            .iter()
            .find(|c| c.id == source_id)
            .cloned()
            .ok_or_else(|| "找不到要复制的原角色".to_owned())?;
        let name = new_name
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(ToOwned::to_owned)
            .unwrap_or_else(|| format!("{} 副本", src_rec.name));
        let mut created = self.create_character(&name, &src_rec.description, CreationSource::Duplicate)?;
        let src_dir = self.character_dir(source_id)?;
        let dst_dir = self.character_dir(&created.id)?;
        if src_dir.is_dir() {
            copy_dir_recursive(&src_dir, &dst_dir)?;
        }
        created.layer_count = src_rec.layer_count;
        created.has_source = src_rec.has_source;
        created.has_model = src_rec.has_model;
        created.voice_preset = src_rec.voice_preset;
        write_json_atomic(&dst_dir.join("meta.json"), &created)
            .map_err(|e| format!("更新副本档案失败：{e}"))?;
        if let Some(slot) = self.characters.iter_mut().find(|c| c.id == created.id) {
            *slot = created.clone();
        }
        self.persist_index()?;
        Ok(created)
    }

    /// Persist the active character's workspace snapshot strictly into its own isolated directory.
    pub fn save_snapshot_for(
        &mut self,
        id: &str,
        source: Option<&Path>,
        layers: Option<std::sync::Arc<Segmentation>>,
        settings: project::Settings,
        has_model: bool,
    ) -> Result<Option<PathBuf>, String> {
        let dir = self.character_dir(id)?;
        fs::create_dir_all(&dir).map_err(|e| format!("无法准备角色目录：{e}"))?;
        let layer_count = layers.as_ref().map_or(0, |s| s.layers.len());
        let saved = if source.is_some() || layers.is_some() {
            let tmp_parent = dir.join(".staging");
            fs::create_dir_all(&tmp_parent).map_err(|e| e.to_string())?;
            let saved_proj = project::save(&tmp_parent, source, layers, settings)
                .map_err(|e| format!("保存角色快照失败：{e}"))?;
            let saved_dir = saved_proj
                .parent()
                .ok_or_else(|| "快照目录无效".to_owned())?;
            // Atomically replace character snapshot files inside characters/<id>/
            for entry in fs::read_dir(saved_dir).map_err(|e| e.to_string())? {
                let entry = entry.map_err(|e| e.to_string())?;
                let dst = dir.join(entry.file_name());
                if dst.is_dir() {
                    let _ = fs::remove_dir_all(&dst);
                } else if dst.is_file() {
                    let _ = fs::remove_file(&dst);
                }
                fs::rename(entry.path(), &dst).map_err(|e| e.to_string())?;
            }
            let _ = fs::remove_dir_all(&tmp_parent);
            Some(dir.join("project.json"))
        } else {
            None
        };

        if let Some(rec) = self.characters.iter_mut().find(|c| c.id == id) {
            rec.layer_count = layer_count;
            rec.has_source = source.is_some() || dir.join("source.png").is_file();
            rec.has_model = has_model;
            rec.updated_at = now_unix();
            let _ = write_json_atomic(&dir.join("meta.json"), rec);
        }
        self.persist_index()?;
        Ok(saved)
    }

    pub fn rename(&mut self, id: &str, new_name: &str) -> Result<(), String> {
        let trimmed = new_name.trim();
        if trimmed.is_empty() {
            return Err("角色名称不能为空".into());
        }
        let rec = self
            .characters
            .iter_mut()
            .find(|c| c.id == id)
            .ok_or_else(|| "找不到该角色".to_owned())?;
        rec.name = trimmed.chars().take(48).collect();
        rec.updated_at = now_unix();
        let rec_clone = rec.clone();
        if let Ok(dir) = self.character_dir(id) {
            let _ = write_json_atomic(&dir.join("meta.json"), &rec_clone);
        }
        self.persist_index()
    }

    pub fn toggle_archive(&mut self, id: &str) -> Result<bool, String> {
        let rec = self
            .characters
            .iter_mut()
            .find(|c| c.id == id)
            .ok_or_else(|| "找不到该角色".to_owned())?;
        rec.archived = !rec.archived;
        rec.updated_at = now_unix();
        let archived = rec.archived;
        let rec_clone = rec.clone();
        if let Ok(dir) = self.character_dir(id) {
            let _ = write_json_atomic(&dir.join("meta.json"), &rec_clone);
        }
        self.persist_index()?;
        Ok(archived)
    }

    /// Delete ONLY this character's isolated folder; never affects any sibling character.
    pub fn delete(&mut self, id: &str) -> Result<(), String> {
        let dir = self.character_dir(id)?;
        let root = self
            .root
            .as_ref()
            .ok_or_else(|| "角色目录不可用".to_owned())?;
        if dir.exists() && dir.parent() == Some(root.as_path()) {
            fs::remove_dir_all(&dir).map_err(|e| format!("删除角色目录失败：{e}"))?;
        }
        self.characters.retain(|c| c.id != id);
        if self.active_id.as_deref() == Some(id) {
            self.active_id = self.characters.first().map(|c| c.id.clone());
            self.generation = self.generation.wrapping_add(1);
        }
        self.persist_index()
    }

    pub fn open_new_dialog(&mut self, default_source: CreationSource) {
        self.new_dialog_open = true;
        self.new_name = format!("新角色 {}", self.characters.len() + 1);
        self.new_desc.clear();
        self.new_source = default_source;
        self.duplicate_from_id = self.active_id.clone().or_else(|| self.characters.first().map(|c| c.id.clone()));
    }
}

fn copy_dir_recursive(src: &Path, dst: &Path) -> Result<(), String> {
    fs::create_dir_all(dst).map_err(|e| e.to_string())?;
    for entry in fs::read_dir(src).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let name = entry.file_name();
        if name == "meta.json" || name == ".staging" {
            continue;
        }
        let s = entry.path();
        let d = dst.join(&name);
        if s.is_dir() {
            copy_dir_recursive(&s, &d)?;
        } else if s.is_file() {
            fs::copy(&s, &d).map_err(|e| e.to_string())?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn multiple_characters_stay_strictly_isolated_across_crud() -> Result<(), Box<dyn std::error::Error>> {
        let temp = tempfile::tempdir()?;
        let mut store = CharacterStore::open_at(Some(temp.path().join("characters")));

        let c1 = store.create_character("星野", "蓝发少女", CreationSource::Prompt)?;
        let c2 = store.create_character("白露", "银发猫耳", CreationSource::LocalImage)?;
        assert_ne!(c1.id, c2.id);
        assert_eq!(store.characters.len(), 2);

        // Write distinct source images into c1 and c2
        let img1_path = temp.path().join("src1.png");
        let img2_path = temp.path().join("src2.png");
        image::RgbaImage::from_pixel(4, 4, image::Rgba([220, 40, 60, 255])).save(&img1_path)?;
        image::RgbaImage::from_pixel(4, 4, image::Rgba([30, 180, 240, 255])).save(&img2_path)?;

        let make_settings = || project::Settings {
            stage: Stage::Create,
            selected_layer: None,
            show_source: true,
            zoom: 1.0,
            checkerboard: true,
            model_manifest: None,
            runtime_model: None,
            motion: None,
            bindings: Default::default(),
        };

        store.save_snapshot_for(&c1.id, Some(&img1_path), None, make_settings(), false)?;
        store.save_snapshot_for(&c2.id, Some(&img2_path), None, make_settings(), false)?;

        // Duplicate c1 and delete c1 — c2 and c1_copy must remain completely intact!
        let c1_copy = store.duplicate_character(&c1.id, Some("星野-改"))?;
        store.delete(&c1.id)?;

        assert!(!store.character_dir(&c1.id)?.exists());
        assert!(store.project_path(&c2.id)?.is_file());
        assert!(store.project_path(&c1_copy.id)?.is_file());

        let reopened_c2 = project::open(&store.project_path(&c2.id)?)?;
        let px2 = crate::inference::open_image(&reopened_c2.source.expect("c2 source"))?.into_rgba8();
        assert_eq!(px2.get_pixel(0, 0).0, [30, 180, 240, 255]);

        let reopened_copy = project::open(&store.project_path(&c1_copy.id)?)?;
        let px1 = crate::inference::open_image(&reopened_copy.source.expect("copy source"))?.into_rgba8();
        assert_eq!(px1.get_pixel(0, 0).0, [220, 40, 60, 255]);

        store.rename(&c2.id, "白露·正式版")?;
        assert_eq!(store.toggle_archive(&c1_copy.id)?, true);

        // Reload fresh store from disk to verify persistence
        let reloaded = CharacterStore::open_at(Some(temp.path().join("characters")));
        assert_eq!(reloaded.characters.len(), 2);
        assert!(reloaded.characters.iter().any(|c| c.name == "白露·正式版" && !c.archived));
        assert!(reloaded.characters.iter().any(|c| c.name == "星野-改" && c.archived));
        Ok(())
    }
}
