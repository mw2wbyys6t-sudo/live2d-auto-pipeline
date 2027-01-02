//! Self-contained native model delivery, alongside the existing PSD workflow.
#[cfg(test)]
#[path = "model_pack_tests.rs"]
mod tests;

use crate::{inference::Segmentation, layer_ir, live_preview::LivePreview, project, psd, workspace_store};
use serde_json::json;
use std::{fs, path::{Path,PathBuf}, sync::Arc};

pub fn export(parent:&Path, source:Option<&Path>, seg:Arc<Segmentation>, mut settings:project::Settings) -> Result<PathBuf,String> {
    let ir = layer_ir::build_layer_ir(&seg);
    layer_ir::validate_layer_ir(&ir).map_err(|errors| errors.join(" / "))?;
    if settings.native_mesh_document.is_none() {
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        settings.native_mesh_document = Some(preview.native_mesh_document());
    }
    let mut preview = LivePreview::default();
    preview.load_segmentation_headless(&seg);
    settings.apply_preview(&mut preview)?;
    // Resolve and validate the native mesh against the actual packaged images.
    let native_mesh = preview.native_mesh_document();
    LivePreview::validate_native_document(&native_mesh)?;
    settings.native_mesh_document = Some(native_mesh.clone());
    let bindings = settings.bindings.clone();
    let staged = tempfile::Builder::new().prefix(".pygmalion-pack-").tempdir_in(parent).map_err(|e| e.to_string())?;
    let root = staged.path();
    let project = project::save(root,source,Some(seg.clone()),settings).map_err(|e| e.to_string())?;
    if let Some(layers_rel) = serde_json::from_slice::<serde_json::Value>(&fs::read(&project).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?.get("layers").and_then(|v| v.as_str()).map(PathBuf::from)
        && let Some(folder) = root.join(layers_rel).parent() {
        bindings.save_for(folder, &seg)?;
    }
    let relative = project.strip_prefix(root).map_err(|e| e.to_string())?;
    psd::export(&seg,root).map_err(|e| e.to_string())?;
    workspace_store::write_json_atomic(&root.join("layer_ir.json"),&ir).map_err(|e| e.to_string())?;
    workspace_store::write_json_atomic(&root.join("rig_manifest.json"),&layer_ir::build_rig_manifest(&ir)).map_err(|e| e.to_string())?;
    workspace_store::write_json_atomic(&root.join("native_mesh.json"),&native_mesh).map_err(|e| e.to_string())?;
    workspace_store::write_json_atomic(&root.join("native_model.json"),&json!({
        "format":"pygmalion-native-model","version":1,"project":relative,
        "runtime":"Pygmalion Studio","official_cubism_runtime_ready":false,
        "open_command":["pygmalion-studio.exe","--open-project",relative]
    })).map_err(|e| e.to_string())?;
    // Read the exported package before promoting it. No original input is used here.
    let restored = project::open(&project).map_err(|e| e.to_string())?;
    if restored.layers.as_ref().map(|s| s.layers.len()) != Some(seg.layers.len()) {
        return Err("导出项目回读图层数量不一致".into());
    }
    let final_dir = parent.join(format!("pygmalion_model_pack-{}",uuid::Uuid::new_v4()));
    fs::rename(root,&final_dir).map_err(|e| e.to_string())?;
    Ok(final_dir)
}

pub fn resolve_project(path:&Path) -> Result<PathBuf,String> {
    let path = path.canonicalize().map_err(|e| e.to_string())?;
    if path.file_name().is_some_and(|n| n == "native_model.json") {
        if fs::metadata(&path).map_err(|e| e.to_string())?.len() > 1024*1024 {
            return Err("模型清单过大".into());
        }
        let d:serde_json::Value = serde_json::from_reader(fs::File::open(&path).map_err(|e|e.to_string())?).map_err(|e|e.to_string())?;
        if d["format"] != "pygmalion-native-model" || d["version"] != 1 {
            return Err("本地模型格式无效".into());
        }
        let rel = Path::new(d["project"].as_str().ok_or("模型缺少项目入口")?);
        if !rel.components().all(|c| matches!(c,std::path::Component::Normal(_))) {
            return Err("模型项目路径无效".into());
        }
        let root = path.parent().ok_or("清单目录无效")?;
        let project = root.join(rel).canonicalize().map_err(|e|e.to_string())?;
        if !project.starts_with(root) { return Err("项目位于模型包之外".into()); }
        Ok(project)
    } else { Ok(path) }
}
