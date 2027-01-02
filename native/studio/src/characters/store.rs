//! A character points at an immutable v1 editor snapshot. Only a successful
//! transaction may change that pointer. No folder is ever named after a user.
use crate::{
    Stage, inference, project,
    workspace_store::{self, WorkspaceLayout},
};
use serde::{Deserialize, Serialize};
use std::{
    fs, io,
    path::{Path, PathBuf},
    sync::Arc,
    time::{SystemTime, UNIX_EPOCH},
};
use uuid::Uuid;
pub(super) type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;
fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}

#[derive(Clone, Copy, Debug, Serialize, Deserialize, PartialEq, Eq, Default)]
pub enum Shelf {
    #[default]
    Recent,
    Archived,
    Trash,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Version {
    pub at: u64,
    pub file: PathBuf,
    pub layers: usize,
    pub reason: String,
    #[serde(default)]
    pub model: Option<PathBuf>,
}
#[derive(Clone, Debug, Serialize, Deserialize, Default, PartialEq)]
#[serde(default)]
pub struct Options {
    pub generator: bool,
    pub mirror: Option<bool>,
    pub filter: Option<[f32; 3]>,
    pub link: Option<bool>,
    pub face_camera: Option<i32>,
    pub pan: Option<[f32; 2]>,
    pub selected: Option<usize>,
    pub show_source: bool,
    pub zoom: f32,
    pub checkerboard: bool,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Card {
    pub schema: u32,
    pub id: String,
    #[serde(default)]
    pub service_id: Option<String>,
    pub name: String,
    pub description: String,
    pub created: u64,
    pub updated: u64,
    pub revision: u64,
    pub shelf: Shelf,
    pub stage: Stage,
    pub cover: Option<PathBuf>,
    pub snapshot: Option<PathBuf>,
    pub model: Option<PathBuf>,
    #[serde(default)]
    pub custom_cover: bool,
    #[serde(default)]
    pub versions: Vec<Version>,
    #[serde(default)]
    pub options: Options,
}
pub fn valid_name(s: &str) -> bool {
    !s.trim().is_empty() && s.chars().count() <= 64 && !s.chars().any(char::is_control)
}
fn identity(id: &str) -> bool {
    Uuid::parse_str(id).is_ok_and(|v| v.to_string() == id)
}
pub fn child(root: &Path, path: &Path) -> Result<PathBuf> {
    if path.as_os_str().is_empty()
        || path
            .components()
            .any(|c| !matches!(c, std::path::Component::Normal(_)))
        || path.to_string_lossy().contains(':')
    {
        return Err("资源路径无效".into());
    }
    let base = root.canonicalize()?;
    let resolved = base.join(path).canonicalize()?;
    if !resolved.starts_with(&base) || !resolved.is_file() {
        return Err("素材不在当前角色的文件夹内".into());
    }
    Ok(resolved)
}
fn dir(ws: &WorkspaceLayout, id: &str) -> Result<PathBuf> {
    if !identity(id) {
        return Err("角色编号无效".into());
    }
    let path = ws.project_dir(id)?;
    let root = ws.root.join("projects").canonicalize()?;
    let resolved = path.canonicalize()?;
    if resolved.parent() != Some(root.as_path()) || resolved.file_name() != path.file_name() {
        return Err("角色目录位于工作区之外".into());
    }
    Ok(path)
}
impl Card {
    pub fn load(ws: &WorkspaceLayout, id: &str) -> Result<Self> {
        let folder = dir(ws, id)?;
        let path = child(&folder, Path::new("character.json"))?;
        if path.metadata()?.len() > 1024 * 1024 {
            return Err("角色索引异常，请恢复历史版本".into());
        }
        let card: Self = workspace_store::read_json(&path)?;
        if card.schema != 1
            || card.id != id
            || !valid_name(&card.name)
            || card.description.chars().count() > 2000
        {
            return Err("角色记录损坏或版本过新".into());
        }
        Ok(card)
    }
    pub fn folder(&self, ws: &WorkspaceLayout) -> Result<PathBuf> {
        dir(ws, &self.id)
    }
    pub fn list(ws: &WorkspaceLayout) -> Result<(Vec<Self>, Vec<String>)> {
        let mut cards = vec![];
        let mut errors = vec![];
        for f in fs::read_dir(ws.root.join("projects"))? {
            let f = f?;
            let id = f.file_name().to_string_lossy().into_owned();
            if !identity(&id) || !f.path().join("character.json").is_file() {
                continue;
            }
            match Self::load(ws, &id) {
                Ok(c) => cards.push(c),
                Err(err) => errors.push(format!("{} · {err}", &id[..8])),
            }
        }
        cards.sort_by_key(|c| std::cmp::Reverse((c.updated, c.created, c.id.clone())));
        Ok((cards, errors))
    }
    pub fn preview(&self, ws: &WorkspaceLayout) -> Option<PathBuf> {
        child(&self.folder(ws).ok()?, self.cover.as_ref()?).ok()
    }
    pub fn project_path(&self, ws: &WorkspaceLayout) -> Result<Option<PathBuf>> {
        self.snapshot
            .as_ref()
            .map(|s| child(&self.folder(ws)?, s))
            .transpose()
    }
    pub fn model_path(&self, ws: &WorkspaceLayout) -> Result<Option<PathBuf>> {
        self.model
            .as_ref()
            .map(|s| child(&self.folder(ws)?, s))
            .transpose()
    }
    pub fn initialize(ws: &WorkspaceLayout, name: &str, desc: &str) -> Result<Lease> {
        if !valid_name(name) || desc.chars().count() > 2000 {
            return Err("请填写 1 到 64 字的名称，描述最多 2000 字".into());
        }
        let id = Uuid::new_v4().to_string();
        let folder = ws.project_dir(&id)?;
        fs::create_dir(&folder)?;
        let at = now();
        let card = Card {
            schema: 1,
            service_id: None,
            id,
            name: name.trim().into(),
            description: desc.trim().into(),
            created: at,
            updated: at,
            revision: 0,
            shelf: Shelf::Recent,
            stage: Stage::Create,
            cover: None,
            snapshot: None,
            model: None,
            custom_cover: false,
            versions: vec![],
            options: Options {
                zoom: 1.,
                checkerboard: true,
                show_source: true,
                ..Default::default()
            },
        };
        Lease::lock(ws, card)
    }
    pub fn set_cover(&mut self, ws: &WorkspaceLayout, src: &Path, custom: bool) -> Result<()> {
        let img = inference::open_image(src)?.thumbnail(380, 440);
        let file = PathBuf::from(format!("cover-{}.png", Uuid::new_v4().simple()));
        img.save(self.folder(ws)?.join(&file))?;
        self.cover = Some(file);
        self.custom_cover = custom;
        Ok(())
    }
    pub fn append(
        &mut self,
        ws: &WorkspaceLayout,
        path: &Path,
        layers: usize,
        reason: &str,
    ) -> Result<()> {
        let root = self.folder(ws)?.canonicalize()?;
        let rel = path.canonicalize()?.strip_prefix(&root)?.to_path_buf();
        if !rel.ends_with("project.json") {
            return Err("项目快照不完整".into());
        }
        if !self.custom_cover && path.with_file_name("source.png").is_file() {
            self.set_cover(ws, &path.with_file_name("source.png"), false)?;
        }
        self.versions.insert(
            0,
            Version {
                at: now(),
                file: rel.clone(),
                layers,
                reason: reason.into(),
                model: self.model.clone(),
            },
        );
        self.versions.truncate(64);
        self.snapshot = Some(rel);
        Ok(())
    }
}
/// Windows releases this lock even on a crash. Cross-process writers cannot
/// replace a newer head or both believe that they own a role's task results.
#[derive(Clone)]
pub struct Lease {
    pub card: Card,
    _guard: Arc<fs::File>,
}
impl Lease {
    fn lock(ws: &WorkspaceLayout, card: Card) -> Result<Self> {
        let path = card.folder(ws)?.join("editing.lock");
        if path.is_symlink() {
            return Err("角色锁路径无效".into());
        }
        let file = fs::OpenOptions::new()
            .create(true)
            .truncate(false)
            .read(true)
            .write(true)
            .open(path)?;
        file.try_lock()
            .map_err(|_| "角色正在另一个窗口中编辑，请先关闭那个窗口")?;
        Ok(Self {
            card,
            _guard: Arc::new(file),
        })
    }
    pub fn acquire(ws: &WorkspaceLayout, id: &str) -> Result<Self> {
        let mut lease = Self::lock(ws, Card::load(ws, id)?)?;
        lease.card = Card::load(ws, id)?;
        Ok(lease)
    }
    pub fn commit(&mut self, ws: &WorkspaceLayout) -> Result<()> {
        let c = &self.card;
        if !valid_name(&c.name) || c.description.chars().count() > 2000 {
            return Err("角色名称或描述不符合长度要求".into());
        }
        let path = c.folder(ws)?.join("character.json");
        if (c.revision == 0 && path.exists())
            || (c.revision > 0 && Card::load(ws, &c.id)?.revision != c.revision)
        {
            return Err("此角色已有较新的进度，请重新打开或另存副本".into());
        }
        let mut next = c.clone();
        next.revision = next.revision.checked_add(1).ok_or("角色版本无效")?;
        next.updated = now().max(c.updated.saturating_add(1));
        workspace_store::write_json_atomic(&path, &next)?;
        self.card = next;
        Ok(())
    }
    pub fn duplicate(&self, ws: &WorkspaceLayout, name: &str) -> Result<Self> {
        let mut new = Card::initialize(ws, name, &self.card.description)?;
        let dst = new.card.folder(ws)?;
        new.card.stage = self.card.stage;
        new.card.options = self.card.options.clone();
        if let Some(model) = self.card.model_path(ws)? {
            new.card.model = Some(super::models::ingest(&model, &dst)?)
        }
        if let Some(path) = self.card.project_path(ws)? {
            let mut doc = project::open(&path)?;
            let n = doc.layers.as_ref().map_or(0, |s| s.layers.len());
            doc.settings.runtime_model = new.card.model_path(ws)?;
            doc.settings.identity = Some(project::Identity {
                name: new.card.name.clone(),
                description: new.card.description.clone(),
            });
            let path = project::save(
                &dst,
                doc.source.as_deref(),
                doc.layers.map(Arc::new),
                doc.settings,
            )?;
            new.card.append(ws, &path, n, "从角色复制")?;
        }
        if self.card.custom_cover
            && let Some(file) = self.card.preview(ws)
        {
            new.card.set_cover(ws, &file, true)?
        }
        new.commit(ws)?;
        Ok(new)
    }
}

pub fn workspace() -> Result<WorkspaceLayout> {
    let root =
        WorkspaceLayout::default_root().ok_or_else(|| io::Error::other("未找到本机项目库"))?;
    Ok(WorkspaceLayout::open(root)?)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample() -> Result<(tempfile::TempDir, WorkspaceLayout)> {
        let temp = tempfile::tempdir()?;
        let ws = WorkspaceLayout::open(temp.path().to_owned())?;
        Ok((temp, ws))
    }
    #[test]
    fn duplicate_keeps_pixels_edits_and_motion_without_shared_files() -> Result<()> {
        let (dir, ws) = sample()?;
        let mut a = Card::initialize(&ws, "重名", "测试")?;
        let folder = a.card.folder(&ws)?;
        let original = dir.path().join("original.png");
        image::RgbaImage::from_pixel(48, 64, image::Rgba([111, 32, 16, 125])).save(&original)?;
        let motion = serde_json::json!({"Curves":[{"Id":"ParamAngleX"}]});
        let state = project::Settings {
            identity: None,
            stage: Stage::Motion,
            selected_layer: Some(0),
            show_source: false,
            zoom: 1.,
            checkerboard: true,
            model_manifest: None,
            runtime_model: None,
            motion: Some(motion.clone()),
            bindings: Default::default(),
            ..Default::default()
        };
        let mut layers = inference::Segmentation::import_png_folder(dir.path())?;
        layers.layers[0].opacity = 131;
        let src = project::save(&folder, Some(&original), Some(Arc::new(layers)), state)?;
        a.card.append(&ws, &src, 1, "保存")?;
        a.commit(&ws)?;
        let b = a.duplicate(&ws, "重名")?;
        assert_ne!(a.card.id, b.card.id);
        let duplicate = b.card.project_path(&ws)?.unwrap();
        assert_ne!(duplicate, src);
        assert_ne!(a.card.preview(&ws), b.card.preview(&ws));
        let first = project::open(&src)?.source.unwrap();
        let doc = project::open(&duplicate)?;
        assert_eq!(doc.settings.motion, Some(motion));
        assert_eq!(doc.layers.unwrap().layers[0].opacity, 131);
        fs::write(first, b"broken")?;
        assert!(inference::open_image(&doc.source.unwrap()).is_ok());
        assert_eq!(Card::list(&ws)?.0.len(), 2);
        Ok(())
    }
    #[test]
    fn exclusive_author_and_late_completion_do_not_move_new_head() -> Result<()> {
        let (_dir, ws) = sample()?;
        let mut a = Card::initialize(&ws, "可编辑", "")?;
        a.commit(&ws)?;
        let id = a.card.id.clone();
        assert!(Lease::acquire(&ws, &id).is_err());
        let mut late = a.clone();
        a.card.name = "新进度".into();
        a.commit(&ws)?;
        assert!(late.commit(&ws).is_err());
        drop(late);
        drop(a);
        assert_eq!(Lease::acquire(&ws, &id)?.card.name, "新进度");
        Ok(())
    }
    #[test]
    fn blank_archive_restore_and_trash_preserve_other_roles() -> Result<()> {
        let (_dir, ws) = sample()?;
        let mut a = Card::initialize(&ws, "未命名", "")?;
        a.commit(&ws)?;
        let mut b = Card::initialize(&ws, "未命名", "")?;
        b.commit(&ws)?;
        let original = b.card.folder(&ws)?.join("character.json");
        let bytes = fs::read(&original)?;
        for shelf in [Shelf::Archived, Shelf::Recent, Shelf::Trash, Shelf::Recent] {
            a.card.shelf = shelf;
            a.commit(&ws)?;
            let reloaded = Card::load(&ws, &a.card.id)?;
            assert_eq!(reloaded.shelf, shelf);
            assert!(reloaded.project_path(&ws)?.is_none());
            assert_eq!(fs::read(&original)?, bytes);
        }
        Ok(())
    }
    #[test]
    fn invalid_sources_traversal_and_partial_writes_do_not_replace_card() -> Result<()> {
        let (_dir, ws) = sample()?;
        let mut a = Card::initialize(&ws, "原画", "")?;
        a.commit(&ws)?;
        let original = a.card.folder(&ws)?.join("character.json");
        let bytes = fs::read(&original)?;
        assert!(
            a.card
                .set_cover(&ws, Path::new("not-an-image"), true)
                .is_err()
        );
        a.card.name = String::new();
        assert!(a.commit(&ws).is_err());
        assert_eq!(fs::read(&original)?, bytes);
        assert!(Card::load(&ws, "../../test").is_err());
        assert!(child(&a.card.folder(&ws)?, Path::new("../character.json")).is_err());
        assert!(child(&a.card.folder(&ws)?, &original).is_err());
        Ok(())
    }
}
