use serde::{Deserialize, Serialize};
use std::{
    fs,
    path::{Path, PathBuf},
    sync::Arc,
};

use crate::{
    Stage,
    inference::{self, Segmentation},
};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Serialize, Deserialize)]
pub struct Settings {
    pub stage: Stage,
    pub selected_layer: Option<usize>,
    pub show_source: bool,
    pub zoom: f32,
    pub checkerboard: bool,
    pub model_manifest: Option<PathBuf>,
}

#[derive(Serialize, Deserialize)]
struct Snapshot {
    version: u32,
    source: bool,
    layers: Option<PathBuf>,
    settings: Settings,
}

pub struct Project {
    pub source: Option<PathBuf>,
    pub layers: Option<Segmentation>,
    pub settings: Settings,
}

pub fn save(
    parent: &Path,
    source: Option<&Path>,
    layers: Option<Arc<Segmentation>>,
    settings: Settings,
) -> Result<PathBuf> {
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
        version: 1,
        source: source.is_some(),
        layers,
        settings,
    };
    serde_json::to_writer_pretty(
        fs::File::create(dir.path().join("project.json"))?,
        &snapshot,
    )?;
    Ok(dir.keep().join("project.json"))
}

pub fn open(path: &Path) -> Result<Project> {
    let path = path.canonicalize()?;
    let root = path.parent().ok_or("项目目录无效")?;
    if path.metadata()?.len() > 1024 * 1024 {
        return Err("项目清单超过 1 MiB".into());
    }
    let data: Snapshot = serde_json::from_reader(fs::File::open(&path)?)?;
    if data.version != 1 {
        return Err("不支持的项目版本".into());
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
    let source = data
        .source
        .then(|| inside(Path::new("source.png")))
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
        source,
        layers,
        settings: data.settings,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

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
}
