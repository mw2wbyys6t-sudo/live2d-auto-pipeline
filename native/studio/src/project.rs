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

#[derive(Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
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
    pub motion_document: Option<serde_json::Value>,
    pub motion_playhead: f64,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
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
    settings.validate()?;
    if source.is_none() && layers.is_none() {
        return Err("请先打开作品或图层".into());
    }
    let dir = tempfile::Builder::new()
        .prefix("pygmalion-project-")
        .tempdir_in(parent)?;
    if let Some(source) = source {
        inference::open_image(source)?
            .into_rgba8()
            .save(dir.path().join("source.png"))?;
    }
    let layers = layers
        .map(|layers| {
            let folder = layers.export(dir.path())?;
            let name = folder.file_name().ok_or("图层目录无效")?;
            Ok::<_, Box<dyn std::error::Error>>(PathBuf::from(name).join("layers.json"))
        })
        .transpose()?;
    let snapshot = Snapshot {
        project_id: project_id(),
        version: 2,
        source: source.is_some(),
        source_file: None,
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
    let source = data
        .source
        .then(|| inside(data.source_file.as_deref().unwrap_or(Path::new("source.png"))))
        .transpose()?;
    let layers = data
        .layers
        .as_deref()
        .map(|path| inside(path).and_then(|file| Segmentation::reopen(&file)))
        .transpose()?;
    if source.is_none() && layers.is_none() {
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
    snapshot.source_file = snapshot.source.then(|| relative.join("source.png"));
    snapshot.layers = snapshot.layers.map(|path| relative.join(path));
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
        if let Some(doc) = &self.motion_document {
            crate::motion::validate(doc)?;
        }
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
            source_file: None, layers: None, settings: Settings::default() };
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
