use serde::{Deserialize, Serialize};
use std::{
    fs,
    io::{BufReader, BufWriter, Write},
    path::{Path, PathBuf},
    sync::Arc,
};

use crate::{
    Stage,
    inference::{self, Segmentation},
    param_mixer::{ExpressionPreset, RigParams},
    physics_engine::PhysicsConfig,
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

const SNAPSHOT_LIMIT: u64 = 32 * 1024 * 1024;

// Dense meshes contain several hundred thousand numbers. Buffer the JSON stream
// and reject oversize snapshots before replacing the last readable revision.
fn write_snapshot(path: &Path, snapshot: &Snapshot, limit: u64) -> Result<()> {
    let parent = path.parent().ok_or("项目目录无效")?;
    let mut file = tempfile::NamedTempFile::new_in(parent)?;
    {
        let mut buffer = BufWriter::with_capacity(128 * 1024, file.as_file_mut());
        serde_json::to_writer(&mut buffer, snapshot)?;
        buffer.flush()?;
    }
    if file.as_file().metadata()?.len() > limit {
        return Err("项目清单超过保存上限，已保留原项目".into());
    }
    file.as_file().sync_all()?;
    file.persist(path)?;
    Ok(())
}

#[derive(Clone, Default, Serialize, Deserialize)]
pub struct Identity {
    pub name: String,
    #[serde(default)]
    pub description: String,
}

#[derive(Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub identity: Option<Identity>,
    #[serde(default)]
    pub runtime_model: Option<PathBuf>,
    #[serde(default, skip_serializing)]
    pub motion: Option<serde_json::Value>,
    #[serde(default)]
    pub bindings: crate::live_preview::Bindings,
    pub stage: Stage,
    pub selected_layer: Option<usize>,
    pub show_source: bool,
    pub zoom: f32,
    pub checkerboard: bool,
    pub model_manifest: Option<PathBuf>,
    pub segmentation_mode: String,
    pub completion_mode: String,
    pub fit_video_pose: bool,
    /// Native 2.5D state is part of the project, rather than an application
    /// global. These fields were added with snapshot version 2 and default
    /// cleanly when opening version 1 projects.
    pub rig_params: Option<RigParams>,
    pub expression: ExpressionPreset,
    pub physics_config: PhysicsConfig,
    pub warp_keyforms: [[[f32; 2]; 9]; 9],
    pub rig_document: Option<serde_json::Value>,
    pub native_mesh_document: Option<serde_json::Value>,
    #[serde(default, skip_serializing)]
    pub motion_document: Option<serde_json::Value>,
    pub motion_playhead: f64,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            identity: None,
            runtime_model: None,
            motion: None,
            bindings: Default::default(),
            stage: Stage::Create,
            selected_layer: None,
            show_source: true,
            zoom: 1.0,
            checkerboard: true,
            model_manifest: None,
            segmentation_mode: "auto".into(),
            completion_mode: "auto".into(),
            fit_video_pose: false,
            rig_params: None,
            expression: ExpressionPreset::Neutral,
            physics_config: PhysicsConfig::default(),
            warp_keyforms: [[[0.0; 2]; 9]; 9],
            rig_document: None,
            native_mesh_document: None,
            motion_document: None,
            motion_playhead: 0.0,
        }
    }
}

#[derive(Serialize, Deserialize)]
struct Snapshot {
    #[serde(default = "project_id")]
    project_id: String,
    version: u32,
    source: bool,
    #[serde(default)]
    source_file: Option<PathBuf>,
    #[serde(default)]
    source_svg: bool,
    layers: Option<PathBuf>,
    settings: Settings,
}

pub struct Project {
    pub id: String,
    pub source: Option<PathBuf>,
    pub layers: Option<Segmentation>,
    pub settings: Settings,
}

fn project_id() -> String {
    uuid::Uuid::new_v4().to_string()
}

pub fn save(
    parent: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
    save_inner(parent, source, layers, settings, false)
}

pub fn export_portable(
    parent: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
    save_inner(parent, source, layers, settings, true)
}

fn save_inner(
    parent: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    mut settings: Settings,
    portable: bool,
) -> Result<PathBuf> {
    settings.validate()?;
    if source.is_none()
        && layers.is_none()
        && settings.identity.is_none()
        && settings.motion.is_none()
        && settings.motion_document.is_none()
        && settings.runtime_model.is_none()
        && settings.model_manifest.is_none()
    {
        return Err("请先打开作品或图层".into());
    }
    let dir = tempfile::Builder::new()
        .prefix("pygmalion-project-")
        .tempdir_in(parent)?;
    if portable {
        settings.model_manifest = None;
        if let Some(file) = settings.runtime_model.take() {
            settings.runtime_model = Some(crate::characters::models::ingest(&file, dir.path())?);
        }
    }
    let mut source_svg = false;
    if let Some(source) = source {
        let prepared = if inference::vector::is_svg(source) {
            Some(inference::vector::prepare(source)?)
        } else {
            None
        };
        let pixels = if let Some(art) = &prepared {
            image::load_from_memory_with_format(&art.png, image::ImageFormat::Png)?.into_rgba8()
        } else {
            inference::open_image(source)?.into_rgba8()
        };
        if let Some(art) = prepared {
            fs::write(dir.path().join("source.svg"), &art.svg)?;
            pixels.save(dir.path().join("source.png"))?;
            source_svg = true;
        } else {
            pixels.save(dir.path().join("source.png"))?;
        }
    }
    let layers = layers
        .map(|layers| {
            let folder = layers.export(dir.path())?;
            let name = folder.file_name().ok_or("图层目录无效")?;
            Ok::<_, Box<dyn std::error::Error>>(PathBuf::from(name).join("layers.json"))
        })
        .transpose()?;
    let motion_doc = settings
        .motion
        .clone()
        .or_else(|| settings.motion_document.clone());
    if let Some(doc) = &motion_doc {
        let payload = serde_json::to_vec(doc)?;
        if payload.len() > 32 * 1024 * 1024 {
            return Err("动作文档超过 32 MiB，未更新项目".into());
        }
        fs::write(dir.path().join("timeline.motion3.json"), payload)?;
    }
    let snapshot = Snapshot {
        project_id: project_id(),
        version: 2,
        source: source.is_some(),
        source_file: None,
        source_svg,
        layers,
        settings,
    };
    write_snapshot(&dir.path().join("project.json"), &snapshot, SNAPSHOT_LIMIT)?;
    Ok(dir.keep().join("project.json"))
}

pub fn open(path: &Path) -> Result<Project> {
    let path = path.canonicalize()?;
    let root = path.parent().ok_or("项目目录无效")?;
    if path.metadata()?.len() > SNAPSHOT_LIMIT {
        return Err("项目清单超过 32 MiB".into());
    }
    let data: Snapshot = serde_json::from_reader(BufReader::new(fs::File::open(&path)?))?;
    if !(1..=2).contains(&data.version) {
        return Err("不支持的项目版本".into());
    }
    data.settings.validate()?;
    if !data.settings.bindings.valid() {
        return Err("项目中的变形数据超出范围".into());
    }
    let inside = |relative: &Path| -> Result<PathBuf> {
        if !relative
            .components()
            .all(|part| matches!(part, std::path::Component::Normal(_)))
        {
            return Err("项目素材路径无效".into());
        }
        let file = root.join(relative).canonicalize()?;
        if !file.starts_with(root) {
            return Err("项目素材位于项目目录之外".into());
        }
        Ok(file)
    };
    let mut data = data;
    let timeline = Path::new("timeline.motion3.json");
    if root.join(timeline).is_file() {
        let file = inside(timeline)?;
        if file.metadata()?.len() > 32 * 1024 * 1024 {
            return Err("动作文件超过 32 MiB".into());
        }
        data.settings.motion = Some(serde_json::from_reader(fs::File::open(file)?)?);
    }
    if data.settings.motion.is_none() && data.settings.motion_document.is_some() {
        data.settings.motion = data.settings.motion_document.clone();
    }
    if data.settings.motion_document.is_none() && data.settings.motion.is_some() {
        data.settings.motion_document = data.settings.motion.clone();
    }
    let default_source = PathBuf::from(if data.source_svg { "source.svg" } else { "source.png" });
    let source = data
        .source
        .then(|| inside(data.source_file.as_deref().unwrap_or(&default_source)))
        .transpose()?;
    let layers = data
        .layers
        .as_deref()
        .map(|path| inside(path).and_then(|file| Segmentation::reopen(&file)))
        .transpose()?;
    if let Some(id) = &data.settings.identity {
        if id.name.trim().is_empty() || id.name.chars().count() > 100 || id.description.chars().count() > 2000 {
            return Err("项目中的角色资料无效".into());
        }
    }
    if let Some(file) = data.settings.runtime_model.as_deref() && file.is_relative() {
        if !file.to_string_lossy().ends_with(".model3.json") {
            return Err("关联的模型格式无效".into());
        }
        data.settings.runtime_model = Some(inside(file)?);
    }
    if source.is_none()
        && layers.is_none()
        && data.settings.identity.is_none()
        && data.settings.motion.is_none()
        && data.settings.runtime_model.is_none()
        && data.settings.model_manifest.is_none()
    {
        return Err("项目没有可恢复的素材".into());
    }
    Ok(Project {
        id: data.project_id,
        source,
        layers,
        settings: data.settings,
    })
}

/// Commit a new immutable revision before atomically replacing the project
/// pointer. A crash during image export leaves the previous project readable.
/// Old revisions are intentionally retained for explicit user recovery.
pub fn save_revision(
    project_file: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
    let root = project_file.parent().ok_or("项目路径缺少目录")?.canonicalize()?;
    if !project_file.is_file() || project_file.file_name() != Some(std::ffi::OsStr::new("project.json")) {
        return Err("更新项目需要已有的 project.json".into());
    }
    // Refuse to overwrite a damaged or unrelated file.
    let previous = open(project_file)?;
    let history = root.join("revisions");
    fs::create_dir_all(&history)?;
    let revision = save(&history, source, layers, settings)?;
    let mut snapshot: Snapshot = serde_json::from_reader(BufReader::new(fs::File::open(&revision)?))?;
    snapshot.project_id = previous.id;
    let relative = revision.parent().ok_or("项目修订目录无效")?.strip_prefix(&root)?;
    snapshot.source_file = snapshot.source.then(|| {
        relative.join(if snapshot.source_svg { "source.svg" } else { "source.png" })
    });
    snapshot.layers = snapshot.layers.map(|path| relative.join(path));
    let rev_dir = revision.parent().ok_or("项目修订目录无效")?;
    let root_motion = root.join("timeline.motion3.json");
    let rev_motion = rev_dir.join("timeline.motion3.json");
    if rev_motion.is_file() {
        let tmp = tempfile::NamedTempFile::new_in(&root)?;
        fs::copy(&rev_motion, tmp.path())?;
        tmp.persist(&root_motion)?;
    } else if root_motion.is_file() {
        fs::remove_file(&root_motion)?;
    }
    write_snapshot(project_file, &snapshot, SNAPSHOT_LIMIT)?;
    Ok(project_file.to_owned())
}

pub fn save_recovery(
    root: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
    fs::create_dir_all(root)?;
    let path = save(root, source, layers, settings)?;
    let relative = path.strip_prefix(root)?.to_path_buf();
    crate::workspace_store::write_json_atomic(&root.join("latest.json"), &relative)?;
    Ok(path)
}

pub fn latest_recovery(root: &Path) -> Option<PathBuf> {
    let relative: PathBuf = crate::workspace_store::read_json(&root.join("latest.json")).ok()?;
    if !relative.components().all(|part| matches!(part, std::path::Component::Normal(_))) {
        return None;
    }
    let root = root.canonicalize().ok()?;
    let path = root.join(relative).canonicalize().ok()?;
    if !path.starts_with(&root) {
        return None;
    }
    open(&path).ok()?;
    Some(path)
}

impl Settings {
    pub fn apply_preview(&self, preview:&mut crate::live_preview::LivePreview) -> std::result::Result<(),String> {
        self.validate().map_err(|e| e.to_string())?;
        preview.params = self.rig_params.clone().unwrap_or_default();
        preview.resolved = preview.params.clone();
        preview.mixer.expression = self.expression;
        preview.physics.config = self.physics_config.clone();
        preview.warp_lattice.keyform_deltas = self.warp_keyforms;
        preview.auto_showcase = false;
        preview.fit_video_pose = self.fit_video_pose;
        if let Some(doc) = &self.native_mesh_document {
            preview.install_native_mesh_document(doc.clone())?;
        }
        Ok(())
    }
    fn validate(&self) -> Result<()> {
        if !["auto", "fast", "standard", "professional", "professional_lined"].contains(&self.segmentation_mode.as_str())
            || !["auto", "lama", "classical", "sd15", "sd15_materials"].contains(&self.completion_mode.as_str()) {
            return Err("项目分层或补画模式无效".into());
        }
        if let Some(document) = &self.native_mesh_document {
            crate::live_preview::LivePreview::validate_native_document(document)?;
        }
        if !self.zoom.is_finite() || !self.motion_playhead.is_finite() {
            return Err("项目视图或播放位置无效".into());
        }
        if self.warp_keyforms.iter().flatten().flatten().any(|v| !v.is_finite() || v.abs() > 8.0) {
            return Err("项目变形控制点超出安全范围".into());
        }
        let cfg = &self.physics_config;
        if !cfg.gravity.is_finite() || !cfg.wind_strength.is_finite()
            || !cfg.wind_freq.is_finite() || !cfg.global_scale.is_finite()
            || !(1..=16).contains(&cfg.substeps)
            || !(0.0..=100.0).contains(&cfg.gravity)
            || cfg.wind_strength.abs() > 100.0 || !(0.0..=100.0).contains(&cfg.wind_freq)
            || !(0.0..=20.0).contains(&cfg.global_scale)
        {
            return Err("项目物理配置超出安全范围".into());
        }
        if self.motion.is_none()
            && let Some(doc) = &self.motion_document
        {
            crate::motion::validate(doc)?;
        }
        Ok(())
    }
}

type Rev=(u64,u64);
type Completion=std::sync::mpsc::Receiver<std::result::Result<(Rev,PathBuf),String>>;
#[derive(Default)]
pub(crate) struct Recovery {
    pub path:Option<PathBuf>,
    pub notice:String,
    pending:Option<Completion>,
    pub saved:Option<Rev>,
    pub manual:Option<Rev>,
    pub motion_rev:u64,
    due:Option<(Rev,f64)>,
    last_attempt:f64,
    checked:bool,
    // Only rotate private drafts created by this process, never user projects.
    owned:std::collections::VecDeque<PathBuf>,
}

fn recovery_dir()->Option<PathBuf>{
    crate::workspace_store::WorkspaceLayout::default_root().map(|p|p.join("cache").join("recovery"))
}

fn read_pointer(dir:&Path)->Option<PathBuf>{
    let name:String=crate::workspace_store::read_json(&dir.join("latest.json")).ok()?;
    if !name.starts_with("draft-")||!name.chars().all(|c|c.is_ascii_alphanumeric()||c=='-'){return None;}
    let path=dir.join(name).join("project.json");
    if path.is_file()&&path.canonicalize().ok()?.starts_with(dir.canonicalize().ok()?){Some(path)}else{None}
}

fn store_draft(root:&Path,src:Option<&Path>,layers:Option<Arc<Segmentation>>,settings:Settings)->Result<PathBuf>{
    fs::create_dir_all(root)?;
    let temp=tempfile::Builder::new().prefix("draft-").tempdir_in(root)?;
    let path=save(temp.path(),src,layers,settings)?;
    let folder=path.parent().ok_or("恢复目录无效")?;
    for f in fs::read_dir(folder)?{
        let item=f?;
        fs::rename(item.path(),temp.path().join(item.file_name()))?;
    }
    fs::remove_dir(folder)?;
    let name=temp.path().file_name().ok_or("无恢复文件")?.to_string_lossy().into_owned();
    let dest=temp.keep();
    crate::workspace_store::write_json_atomic(&root.join("latest.json"),&name)?;
    Ok(dest.join("project.json"))
}

impl crate::Studio {
    pub(crate) fn snapshot_settings(&self)->Settings{
        let runtime=PathBuf::from(&self.tools.model);
        let linked=runtime.to_string_lossy().ends_with(".model3.json")&&runtime.is_file()
            &&self.pipeline.delivery_ready()&&self.pipeline.active_model3_json.as_deref()==Some(runtime.as_path());
        let linked=linked || self.characters.active().is_some_and(|c|c.model.is_some()) && self.pipeline.last_build.is_none()
            &&runtime.to_string_lossy().ends_with(".model3.json") && runtime.is_file();
        let identity=self.characters.active().map(|c|Identity{name:c.name.clone(),description:c.description.clone()});
        let native_mesh_document = (!self.live_preview.native_layer_ids().is_empty())
            .then(|| self.live_preview.native_mesh_document());
        Settings{identity,stage:self.stage,selected_layer:self.selected_layer,show_source:self.show_source,
            zoom:self.zoom,checkerboard:self.checkerboard,model_manifest:self.manifest.clone(),
            runtime_model:linked.then_some(runtime),motion:self.motion.snapshot(),bindings:self.live_preview.bindings.clone(),
            fit_video_pose:self.live_preview.fit_video_pose,rig_params:Some(self.live_preview.params.clone()),
            expression:self.live_preview.mixer.expression,physics_config:self.live_preview.physics.config.clone(),
            warp_keyforms:self.live_preview.warp_lattice.keyform_deltas,native_mesh_document,
            ..Settings::default()}
    }
    pub(crate) fn edit_revision(&self)->Rev{(self.pipeline.layer_revision,self.motion.revision())}
    pub(crate) fn draft_tick(&mut self,ctx:&eframe::egui::Context){
        if !self.recovery.checked{
            self.recovery.checked=true;
            self.recovery.path=recovery_dir().and_then(|d|read_pointer(&d));
        }
        let rev=self.edit_revision();
        if self.recovery.motion_rev!=rev.1 {
            self.recovery.motion_rev=rev.1;
            if self.motion.has_document()&&(self.image.is_some()||self.segmentation.is_some()){self.has_unsaved_edits=true;}
        }
        if let Some(rx)=&self.recovery.pending{
            let result=match rx.try_recv(){
                Ok(v)=>v,Err(std::sync::mpsc::TryRecvError::Empty)=>return,
                Err(_)=>Err("恢复副本未写完，原工程仍保留".into()),
            };
            self.recovery.pending=None;
            match result {
                Ok((v,path))=>{
                    self.recovery.owned.push_back(path.clone());
                    if self.recovery.owned.len()>2 && let Some(old)=self.recovery.owned.pop_front()
                        && let Some(dir)=old.parent() && dir.parent()==recovery_dir().as_deref()
                        && old.file_name().is_some_and(|n|n=="project.json")
                        && dir.file_name().is_some_and(|n|n.to_string_lossy().starts_with("draft-"))
                        && !self.image.as_ref().is_some_and(|p|p.starts_with(dir))
                        && let (Ok(base),Ok(real))=(dir.parent().unwrap_or(dir).canonicalize(),dir.canonicalize())
                        && real.parent()==Some(base.as_path())&&real.file_name()==dir.file_name(){
                            std::thread::spawn(move||{let _=fs::remove_dir_all(real);});
                    }
                    self.recovery.path=Some(path);
                    self.recovery.saved=Some(v);
                    self.recovery.notice="已存本地恢复副本".into();
                }
                Err(e)=>self.recovery.notice=format!("恢复副本写入失败，请另存。{e}"),
            }
        }
        if !self.has_unsaved_edits||self.recovery.saved==Some(rev)||self.job.is_some()||self.pipeline.is_building()||
            (self.image.is_none()&&self.segmentation.is_none()){return;}
        let now=ctx.input(|i|i.time);
        if self.recovery.due.is_none_or(|(v,_)|v!=rev){
            self.recovery.due=Some((rev,now+5.));
        }
        let due=self.recovery.due.map_or(now,|(_,t)|t);
        let next=if self.recovery.last_attempt>0.{due.max(self.recovery.last_attempt+45.)}else{due};
        if now<next {
            ctx.request_repaint_after(std::time::Duration::from_secs_f64((next-now).min(45.)));return;
        }
        let Some(folder)=recovery_dir() else{return;};
        self.recovery.last_attempt=now;
        let (tx,rx)=std::sync::mpsc::channel();
        self.recovery.pending=Some(rx);
        self.recovery.notice="正在保存恢复副本".into();
        let settings=self.snapshot_settings();let layers=self.segmentation.clone();let source=self.image.clone();let cx=ctx.clone();
        std::thread::spawn(move||{
            let result=store_draft(&folder,source.as_deref(),layers,settings).map(|p|(rev,p)).map_err(|e|e.to_string());
            let _=tx.send(result);cx.request_repaint();
        });
    }
}

#[cfg(test)]
mod recovery_tests{
    use super::*;
    #[test]
    fn interrupted_draft_keeps_previous_and_roundtrips_motion()->Result<()>{
        let temp=tempfile::tempdir()?;let root=temp.path();
        let src=root.join("original.png");
        image::RgbaImage::from_pixel(32,24,image::Rgba([16,27,31,255])).save(&src)?;
        let sample=||Settings{stage:Stage::Motion,show_source:true,zoom:1.,checkerboard:true,
            motion:Some(crate::motion::performance_document("dance",1.).expect("valid built-in dance")),
            ..Settings::default()};
        let path=store_draft(root,Some(&src),None,sample())?;
        assert_eq!(read_pointer(root),Some(path.clone()));
        assert!(store_draft(root,Some(&root.join("absent.png")),None,sample()).is_err());
        assert_eq!(read_pointer(root),Some(path.clone()));
        let project=open(&path)?;
        assert_eq!(project.settings.motion,sample().motion);
        let mut legacy:serde_json::Value=serde_json::from_slice(&fs::read(&path)?)?;
        legacy["settings"].as_object_mut().ok_or("settings")?.remove("runtime_model");
        fs::write(&path,serde_json::to_vec(&legacy)?)?;
        assert!(open(&path)?.settings.runtime_model.is_none());
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn oversized_save_preserves_last_readable_snapshot() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("project.json");
        let snapshot = Snapshot { project_id: project_id(), version: 2, source: true,
            source_file: None, source_svg: false, layers: None, settings: Settings::default() };
        image::RgbaImage::new(2, 2).save(dir.path().join("source.png"))?;
        write_snapshot(&path, &snapshot, SNAPSHOT_LIMIT)?;
        let previous = fs::read(&path)?;
        assert!(write_snapshot(&path, &snapshot, 10).is_err());
        assert_eq!(previous, fs::read(&path)?);
        assert_eq!(open(&path)?.id, snapshot.project_id);
        assert_eq!(fs::read_dir(dir.path())?.count(), 2);
        Ok(())
    }

    #[test]
    fn completion_profiles_default_for_old_projects() {
        let settings: Settings = serde_json::from_value(serde_json::json!({})).unwrap();
        assert_eq!(settings.segmentation_mode, "auto");
        assert_eq!(settings.completion_mode, "auto");
        settings.validate().unwrap();
        let configured = Settings { segmentation_mode:"professional".into(),
            completion_mode:"sd15".into(), ..Settings::default() };
        let restored: Settings = serde_json::from_slice(&serde_json::to_vec(&configured).unwrap()).unwrap();
        assert_eq!(restored.completion_mode, "sd15");
        assert_eq!(restored.segmentation_mode, "professional");
        restored.validate().unwrap();
        let lined = Settings {segmentation_mode: "professional_lined".into(), ..restored};
        let copy: Settings = serde_json::from_value(serde_json::to_value(&lined).unwrap()).unwrap();
        copy.validate().unwrap();
        assert_eq!(copy.segmentation_mode, "professional_lined");
    }

    #[test]
    fn unknown_completion_profile_rejected() {
        let settings = Settings { completion_mode:"silent-fallback".into(), ..Settings::default() };
        assert!(settings.validate().is_err());
    }

    #[test]
    fn saves_and_reopens_self_contained_project() -> Result<()> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        let source = input.path().join("a.png");
        let image = image::RgbaImage::from_pixel(2, 2, image::Rgba([44, 55, 66, 255]));
        image.save(&source)?;
        let mut layers = Segmentation::import_png_folder(input.path())?;
        layers.layers[0].opacity = 77;
        let saved = save(
            output.path(),
            Some(&source),
            Some(Arc::new(layers)),
            Settings {
                stage: Stage::Layers,
                selected_layer: Some(0),
                show_source: false,
                zoom: 2.0,
                checkerboard: false,
                model_manifest: None,
                ..Settings::default()
            },
        )?;
        input.close()?;
        let restored = open(&saved)?;
        assert_eq!(
            inference::open_image(&restored.source.unwrap())?.into_rgba8(),
            image
        );
        let layers = restored.layers.unwrap();
        assert_eq!(layers.layer_image(0), image);
        assert_eq!(layers.layers[0].opacity, 77);
        assert_eq!(restored.settings.selected_layer, Some(0));
        assert_eq!(restored.settings.zoom, 2.0);
        Ok(())
    }

    #[test]
    fn roundtrips_native_rig_motion_physics_and_deformer() -> Result<()> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        let source = input.path().join("art.png");
        image::RgbaImage::new(4, 4).save(&source)?;
        let mut settings = Settings::default();
        let mut params = RigParams::default();
        params.angle_x = 24.0;
        params.eye_l_open = 0.3;
        settings.rig_params = Some(params);
        settings.expression = ExpressionPreset::Shy;
        settings.physics_config.wind_strength = 0.8;
        settings.warp_keyforms[5][4] = [0.1, -0.2];
        settings.motion_document = Some(crate::motion::performance_document("dance", 0.6)?);
        settings.motion_playhead = 1.7;
        settings.fit_video_pose = true;
        let path = save(output.path(), Some(&source), None, settings)?;
        input.close()?;
        let restored = open(&path)?;
        let params = restored.settings.rig_params.ok_or("missing parameters")?;
        assert_eq!(params.angle_x, 24.0);
        assert_eq!(params.eye_l_open, 0.3);
        assert_eq!(restored.settings.expression, ExpressionPreset::Shy);
        assert_eq!(restored.settings.physics_config.wind_strength, 0.8);
        assert_eq!(restored.settings.warp_keyforms[5][4], [0.1, -0.2]);
        assert!(restored.settings.motion_document.is_some());
        assert_eq!(restored.settings.motion_playhead, 1.7);
        assert!(restored.settings.fit_video_pose);
        Ok(())
    }

    #[test]
    fn rejects_invalid_physics_and_damaged_motion_before_commit() {
        let mut settings = Settings::default();
        settings.physics_config.substeps = 0;
        assert!(settings.validate().is_err());
        settings.physics_config = PhysicsConfig::default();
        settings.motion_document = Some(serde_json::json!({"Curves": []}));
        assert!(settings.validate().is_err());
    }

    #[test]
    fn opens_v1_with_missing_native_fields_and_rejects_traversal() -> Result<()> {
        let dir = tempfile::tempdir()?;
        image::RgbaImage::new(2, 2).save(dir.path().join("source.png"))?;
        let path = dir.path().join("project.json");
        let mut doc = serde_json::json!({
            "version": 1, "source": true, "layers": null,
            "settings": {"stage": "Layers", "zoom": 1.5}
        });
        fs::write(&path, serde_json::to_vec(&doc)?)?;
        assert_eq!(open(&path)?.settings.zoom, 1.5);
        doc["layers"] = "../outside.json".into();
        fs::write(&path, serde_json::to_vec(&doc)?)?;
        assert!(open(&path).is_err());
        Ok(())
    }

    #[test]
    fn revision_commit_keeps_old_assets_and_reopens_after_source_deleted() -> Result<()> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        let source = input.path().join("art.png");
        image::RgbaImage::from_pixel(3, 3, image::Rgba([10, 20, 30, 255])).save(&source)?;
        let file = save(output.path(), Some(&source), None, Settings::default())?;
        let first = fs::read(&file)?;
        let initial_id = open(&file)?.id;
        let mut next = Settings::default();
        next.zoom = 2.5;
        save_revision(&file, Some(&source), None, next)?;
        input.close()?;
        assert_eq!(open(&file)?.settings.zoom, 2.5);
        assert_eq!(open(&file)?.id, initial_id);
        assert!(file.parent().ok_or("missing root")?.join("source.png").is_file());
        assert_ne!(fs::read(&file)?, first);
        let before = fs::read(&file)?;
        let invalid = Path::new("missing-input.png");
        assert!(save_revision(&file, Some(invalid), None, Settings::default()).is_err());
        assert_eq!(fs::read(&file)?, before);
        assert!(open(&file).is_ok());
        Ok(())
    }

    #[test]
    fn recovery_pointer_opens_only_valid_snapshots_inside_recovery_root() -> Result<()> {
        let input = tempfile::tempdir()?;
        let root = tempfile::tempdir()?;
        let image = input.path().join("art.png");
        image::RgbaImage::new(3, 3).save(&image)?;
        let file = save_recovery(root.path(), Some(&image), None, Settings::default())?;
        assert_eq!(latest_recovery(root.path()), Some(file.canonicalize()?));
        fs::write(root.path().join("latest.json"), b"\"../outside/project.json\"")?;
        assert!(latest_recovery(root.path()).is_none());
        Ok(())
    }
}
