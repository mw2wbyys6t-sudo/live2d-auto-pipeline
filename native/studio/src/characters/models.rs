//! Materialize just the model's declared resources. Never copy the user's folder.
use super::store::{Result, child};
use serde_json::Value;
use std::{
    collections::BTreeSet,
    fs,
    io::Read,
    path::{Path, PathBuf},
};
pub fn ingest(path: &Path, destination: &Path) -> Result<PathBuf> {
    let path = path.canonicalize()?;
    let root = path.parent().ok_or("未找到模型目录")?;
    let name = path
        .file_name()
        .and_then(|s| s.to_str())
        .ok_or("模型名称无效")?;
    let stem = name
        .strip_suffix(".model3.json")
        .ok_or("请选择 .model3.json 文件")?;
    if path.metadata()?.len() > 16 * 1024 * 1024 {
        return Err("模型索引过大".into());
    }
    let raw = fs::read(&path)?;
    let value: Value = serde_json::from_slice(raw.strip_prefix(&[239, 187, 191]).unwrap_or(&raw))?;
    let refs = &value["FileReferences"];
    let moc = refs["Moc"]
        .as_str()
        .filter(|s| s.to_ascii_lowercase().ends_with(".moc3"))
        .ok_or("模型没有可用的形体文件")?;
    let textures = refs["Textures"]
        .as_array()
        .filter(|a| !a.is_empty())
        .ok_or("模型缺少纹理")?;
    let mut files = BTreeSet::<String>::new();
    files.insert(moc.to_string());
    for item in textures {
        let texture = item
            .as_str()
            .filter(|s| s.to_ascii_lowercase().ends_with(".png"))
            .ok_or("纹理路径无效")?;
        files.insert(texture.to_string());
    }
    for key in ["Physics", "Pose", "UserData", "DisplayInfo", "MotionSync"] {
        if let Some(file) = refs[key].as_str().filter(|s| !s.is_empty()) {
            files.insert(file.into());
        }
    }
    for item in refs["Expressions"].as_array().into_iter().flatten().chain(
        refs["Motions"]
            .as_object()
            .into_iter()
            .flat_map(|v| v.values())
            .filter_map(Value::as_array)
            .flatten(),
    ) {
        files.insert(
            item["File"]
                .as_str()
                .ok_or("动作或表情引用无效")?
                .to_string(),
        );
        if let Some(file) = item["Sound"].as_str().filter(|s| !s.is_empty()) {
            files.insert(file.into());
        }
    }
    for p in value["PreviewLayers"].as_array().into_iter().flatten() {
        if let Some(file) = p["Texture"].as_str() {
            files.insert(file.into());
        }
    }
    for suffix in [".bindings.json", ".vtube.json", ".cdi3.json", ".png"] {
        let file = format!("{stem}{suffix}");
        if root.join(&file).is_file() {
            files.insert(file);
        }
    }
    if files.len() > 4096 {
        return Err("模型资源数量过多".into());
    }
    let temp = tempfile::Builder::new()
        .prefix("model-")
        .tempdir_in(destination)?;
    let mut bytes = 0u64;
    for file in &files {
        let rel = Path::new(file);
        let ext = rel
            .extension()
            .and_then(|s| s.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        if !matches!(
            ext.as_str(),
            "moc3" | "png" | "json" | "wav" | "mp3" | "ogg"
        ) || file.eq_ignore_ascii_case(name)
            || file.contains(':')
        {
            return Err("不支持该模型资源类型".into());
        }
        let source = child(root, rel).map_err(|_| format!("模型资源丢失或越界 · {file}"))?;
        let length = source.metadata()?.len();
        bytes = bytes.saturating_add(length);
        if length == 0 || length > 512 * 1024 * 1024 || bytes > 2 * 1024 * 1024 * 1024 {
            return Err("模型资源大小异常".into());
        }
        if file == moc {
            let mut magic = [0u8; 4];
            fs::File::open(&source)?.read_exact(&mut magic)?;
            if &magic != b"MOC3" || length < 64 {
                return Err("无法识别模型形体文件".into());
            }
        }
        if ext == "png" {
            let (w, h) = image::image_dimensions(&source)?;
            if w == 0 || h == 0 || w > 16384 || h > 16384 {
                return Err("模型纹理尺寸无效".into());
            }
        }
        let out = temp.path().join(rel);
        fs::create_dir_all(out.parent().ok_or("模型保存目录无效")?)?;
        if !out.exists() {
            fs::copy(source, out)?;
        }
    }
    fs::write(temp.path().join(name), raw)?;
    Ok(PathBuf::from(temp.keep().file_name().ok_or("模型保存失败")?).join(name))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn model_rejects_escaping_and_missing_assets_and_skips_siblings() -> Result<()> {
        let src = tempfile::tempdir()?;
        let dest = tempfile::tempdir()?;
        let root = src.path().join("pack");
        fs::create_dir(&root)?;
        let mut moc = vec![0; 128];
        moc[..4].copy_from_slice(b"MOC3");
        fs::write(root.join("art.moc3"), moc)?;
        image::RgbaImage::new(6, 4).save(src.path().join("private.png"))?;
        image::RgbaImage::new(7, 9).save(root.join("tile.png"))?;
        fs::write(root.join("personal.json"), "{}")?;
        let doc = root.join("art.model3.json");
        for texture in ["../private.png", "missing.png", "tile.png"] {
            fs::write(
                &doc,
                serde_json::to_vec(
                    &serde_json::json!({"FileReferences":{"Moc":"art.moc3","Textures":[texture]}}),
                )?,
            )?;
            let result = ingest(&doc, dest.path());
            if texture == "tile.png" {
                let path = dest.path().join(result?);
                assert!(path.with_file_name("tile.png").is_file());
                assert!(!path.with_file_name("personal.json").exists());
            } else {
                assert!(result.is_err());
            }
        }
        Ok(())
    }
    #[test]
    #[ignore = "requires a local user-supplied model and will never distribute its files"]
    fn real_model_import() -> Result<()> {
        let dest = tempfile::tempdir()?;
        let file =
            PathBuf::from(std::env::var_os("STUDIO_REFERENCE_MODEL").ok_or("model unavailable")?);
        let saved = dest.path().join(ingest(&file, dest.path())?);
        assert_eq!(fs::read(file)?, fs::read(&saved)?);
        let second = tempfile::tempdir()?;
        assert!(second.path().join(ingest(&saved, second.path())?).is_file());
        Ok(())
    }
}
