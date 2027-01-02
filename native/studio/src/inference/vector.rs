//! Local vector intake. Keep the safe paths for another split, and a PNG
//! reference for covers and readers which only understand snapshot v1.
use super::{LayerPixels, Result, Segmentation};
use ring::digest::{SHA256, digest};
use std::{
    fs,
    io::Read,
    path::Path,
    sync::{Arc, Mutex},
};

pub(crate) fn is_svg(path: &Path) -> bool {
    path.extension()
        .is_some_and(|e| e.eq_ignore_ascii_case("svg"))
}

pub(crate) struct Preview {
    pub png: Vec<u8>,
    pub svg: Vec<u8>,
    original: [u8; 32],
    canonical: [u8; 32],
}

fn fingerprint(bytes: &[u8]) -> [u8; 32] {
    let mut out = [0; 32];
    out.copy_from_slice(digest(&SHA256, bytes).as_ref());
    out
}

pub(crate) fn prepare(path: &Path) -> Result<Arc<Preview>> {
    static LAST: Mutex<Option<Arc<Preview>>> = Mutex::new(None);
    const LIMIT: u64 = 4 * 1024 * 1024;
    let mut data = Vec::new();
    let file = fs::File::open(path)?;
    if !file.metadata()?.is_file() {
        return Err("请选择普通 SVG 文件".into());
    }
    file.take(LIMIT + 1).read_to_end(&mut data)?;
    if data.len() as u64 > LIMIT {
        return Err("SVG 文件超过 4 MiB，请简化路径".into());
    }
    let hash = fingerprint(&data);
    if let Ok(guard) = LAST.lock()
        && let Some(hit) = guard.as_ref()
        && (hit.original == hash || hit.canonical == hash)
    {
        return Ok(hit.clone());
    }
    let tools = crate::runtime_tools::Tools::default();
    let root = tools.repo_root();
    let script = root.join("core/segment_engine/svg_source.py");
    if !script.is_file() {
        return Err("没有找到 SVG 读取组件，请检查本机运行环境".into());
    }
    let work = tempfile::Builder::new()
        .prefix("pygmalion-svg-")
        .tempdir()?;
    let (input, png, svg) = (
        work.path().join("input.svg"),
        work.path().join("portrait.png"),
        work.path().join("source.svg"),
    );
    fs::write(&input, &data)?;
    let mut cmd = std::process::Command::new(tools.python_executable());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    let output = cmd
        .arg("-B")
        .arg(script)
        .arg(&input)
        .arg(&png)
        .arg(&svg)
        .env("PYTHONIOENCODING", "utf-8")
        .output()?;
    if !output.status.success() {
        let msg = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "无法读取 SVG。{}",
            msg.trim().chars().take(300).collect::<String>()
        )
        .into());
    }
    fs::remove_file(input)?;
    let svg = fs::read(&svg)?;
    let canonical = fingerprint(&svg);
    let result = Arc::new(Preview {
        png: fs::read(&png)?,
        svg,
        original: hash,
        canonical,
    });
    if let Ok(mut guard) = LAST.lock() {
        *guard = Some(result.clone());
    }
    Ok(result)
}

/// Send one indexed ownership image to the same worker that reads the
/// portrait. The configured decoder supplies evidence, never file names.
pub(super) fn export_guides(doc: &Segmentation, dir: &Path) -> Result<()> {
    let (w, h) = doc.image.dimensions();
    if doc.layers.is_empty() || doc.layers.len() > 128 {
        return Err("模型标签数量超出范围".into());
    }
    let mut pixels = vec![0u8; w as usize * h as usize];
    let mut labels = Vec::new();
    for (i, layer) in doc.layers.iter().enumerate() {
        let LayerPixels::Mask(mask) = layer.pixels.as_ref() else {
            return Err("自定义模型未返回索引掩码".into());
        };
        if mask.len() != pixels.len() {
            return Err("模型掩码尺寸不一致".into());
        }
        labels.push(layer.name.chars().take(96).collect::<String>());
        for (dst, enabled) in pixels.iter_mut().zip(mask) {
            if *enabled != 0 {
                *dst = (i + 1) as u8;
            }
        }
    }
    fs::create_dir(dir)?;
    image::GrayImage::from_raw(w, h, pixels)
        .ok_or("模型掩码无效")?
        .save(dir.join("owners.png"))?;
    fs::write(dir.join("labels.json"), serde_json::to_vec(&labels)?)?;
    Ok(())
}

/// Re-trace the actual exported PNGs so manual edits and layer order are
/// reflected in the review map. Do not run this on every auto-save.
pub(crate) fn trace_export(folder: &Path) -> Result<()> {
    let tools = crate::runtime_tools::Tools::default();
    let script = tools.repo_root().join("core/segment_engine/vector_scan.py");
    let mut cmd = std::process::Command::new(tools.python_executable());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000);
    }
    let output = cmd
        .arg("-B")
        .arg(script)
        .arg(folder)
        .env("PYTHONIOENCODING", "utf-8")
        .output()?;
    if !output.status.success() || !folder.join("review/contours.svg").is_file() {
        return Err("轮廓图未生成，请检查本机图像处理组件".into());
    }
    Ok(())
}
