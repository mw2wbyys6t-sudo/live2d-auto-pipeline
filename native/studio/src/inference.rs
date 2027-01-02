use std::{
    collections::{BTreeMap, HashSet},
    fs,
    path::{Path, PathBuf},
    sync::Mutex,
};

use image::{DynamicImage, ImageReader, RgbaImage, imageops::FilterType};
use ort::{environment::Environment, session::Session, value::Tensor};
use serde::{Deserialize, Serialize};

type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

const MAX_SIDE: u32 = 8192;
const MASK_BUDGET: usize = 128 * 1024 * 1024;
const PSD_IMPORT_BUDGET: u64 = 512 * 1024 * 1024;
static RUNTIME: Mutex<Option<(PathBuf, Environment)>> = Mutex::new(None);

#[derive(Deserialize)]
struct ModelManifest {
    schema_version: String,
    name: String,
    task: String,
    format: Option<String>,
    file: PathBuf,
    input: ImageInput,
    output: OutputSpec,
}

#[derive(Deserialize)]
struct ImageInput {
    shape: [usize; 4],
    color_order: Option<String>,
    scale: Option<f32>,
    mean: Option<Vec<f32>>,
    std: Option<Vec<f32>>,
}

#[derive(Deserialize)]
struct OutputSpec {
    name: Option<String>,
    kind: OutputKind,
    labels: BTreeMap<usize, String>,
}

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
enum OutputKind {
    Masks,
    LabelMap,
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum BlendMode {
    #[default]
    Normal,
    Multiply,
    Screen,
    Overlay,
    Add,
}

impl BlendMode {
    pub const ALL: [Self; 5] = [
        Self::Normal,
        Self::Multiply,
        Self::Screen,
        Self::Overlay,
        Self::Add,
    ];

    pub fn label(self) -> &'static str {
        match self {
            Self::Normal => "正常 Normal",
            Self::Multiply => "正片叠底 Multiply",
            Self::Screen => "滤色 Screen",
            Self::Overlay => "叠加 Overlay",
            Self::Add => "发光 Add",
        }
    }

    pub fn short_tag(self) -> &'static str {
        match self {
            Self::Normal => "",
            Self::Multiply => "正片",
            Self::Screen => "滤色",
            Self::Overlay => "叠加",
            Self::Add => "发光",
        }
    }

    pub fn psd_key(self) -> &'static [u8; 4] {
        match self {
            Self::Normal => b"norm",
            Self::Multiply => b"mul ",
            Self::Screen => b"scrn",
            Self::Overlay => b"over",
            Self::Add => b"lddg",
        }
    }
}

#[derive(Clone)]
pub struct Layer {
    pub id: String,
    pub name: String,
    pub groups: Vec<LayerGroup>,
    pixels: std::sync::Arc<LayerPixels>,
    pixel_origin: [u32; 2],
    // Preserves source artwork outside the canvas for lossless PSD round-trips.
    offcanvas: Option<([i32; 2], std::sync::Arc<RgbaImage>)>,
    pub visible: bool,
    pub opacity: u8,
    pub evidence: Evidence,
    pub blend_mode: BlendMode,
    pub clipping_mask: bool,
    pub locked: bool,
    pub hue_shift: f32,
    pub sat_scale: f32,
    pub val_scale: f32,
    pub draw_order_offset: i16,
    pub multiply_color: [f32; 3],
    pub screen_color: [f32; 3],
}

/// File order is bottom-to-top. Group ancestry is root-to-leaf, and the
/// source ID distinguishes adjacent groups that happen to share a name.
#[derive(Clone, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct LayerGroup {
    pub id: u32,
    pub name: String,
    pub visible: bool,
    pub opacity: u8,
    pub expanded: bool,
    pub pass_through: bool,
}

impl LayerGroup {
    pub fn from_path(path: &str) -> Vec<Self> {
        path.split('/').filter(|name| !name.is_empty()).map(|name| Self {
            id: 0,
            name: name.to_owned(),
            visible: true,
            opacity: 255,
            expanded: true,
            pass_through: true,
        }).collect()
    }

    // Keep sibling folders with the same name separate. A path change joins
    // the longest contiguous matching prefix without reordering other art.
    pub fn for_path(layers: &[Layer], index: usize, path: &str) -> Vec<Self> {
        let mut result = Self::from_path(path);
        let mut shared = 0;
        for sibling in [index, index.saturating_sub(1), index + 1] {
            let Some(layer) = layers.get(sibling) else { continue };
            let common = layer.groups.iter().zip(&result)
                .take_while(|(a,b)| a.name == b.name).count();
            if common > shared {
                result[..common].clone_from_slice(&layer.groups[..common]);
                shared = common;
            }
        }
        result
    }

    pub fn siblings(layers: &[Layer], index: usize, depth: usize) -> std::ops::Range<usize> {
        let prefix = &layers[index].groups[..=depth];
        let left = layers[..index].iter().rev().take_while(|l| l.groups.starts_with(prefix)).count();
        let right = layers[index..].iter().take_while(|l| l.groups.starts_with(prefix)).count();
        index-left..index+right
    }
}

impl Layer {
    fn from_pixels(name: String, pixels: LayerPixels, visible: bool, opacity: u8) -> Self {
        let (pixel_origin, pixels) = tiles::pack(pixels);
        Self {
            id: new_layer_id(),
            name,
            groups: Vec::new(),
            pixels,
            pixel_origin,
            offcanvas: None,
            visible,
            opacity,
            evidence: Evidence::new(),
            blend_mode: BlendMode::Normal,
            clipping_mask: false,
            locked: false,
            hue_shift: 0.0,
            sat_scale: 1.0,
            val_scale: 1.0,
            draw_order_offset: 0,
            multiply_color: [1.0, 1.0, 1.0],
            screen_color: [0.0, 0.0, 0.0],
        }
    }

    fn from_region(
        name: String,
        origin: [i32; 2],
        region: RgbaImage,
        visible: bool,
        opacity: u8,
        width: u32,
        height: u32,
    ) -> Self {
        let mut canvas = RgbaImage::new(width, height);
        image::imageops::replace(
            &mut canvas,
            &region,
            i64::from(origin[0]),
            i64::from(origin[1]),
        );
        let bounds = [origin[0], origin[1], region.width() as i32, region.height() as i32];
        let extends = crate::psd::extends_canvas(bounds, &canvas);
        let mut layer = Self::from_pixels(name, LayerPixels::Rgba(canvas), visible, opacity);
        if extends && !region.is_empty() {
            layer.offcanvas = Some((origin, std::sync::Arc::new(region)));
        }
        layer
    }

    pub fn group_path(&self) -> String {
        self.groups.iter().map(|group| group.name.as_str()).collect::<Vec<_>>().join("/")
    }

    pub fn group_visible(&self) -> bool {
        self.groups.iter().all(|group| group.visible && group.opacity != 0)
    }

    pub fn preview_opacity(&self) -> u8 {
        self.groups.iter().fold(self.opacity, |opacity, group| scale_alpha(opacity, group.opacity))
    }

    pub(crate) fn image_key(&self) -> usize {
        std::sync::Arc::as_ptr(&self.pixels) as usize
    }

    // Hold the immutable Arc in the cache. Mask pixels additionally depend on the
    // current canvas, so only fully materialized layers may reuse a texture.
    pub(crate) fn same_art(&self, other: &Self) -> bool {
        matches!(&*self.pixels, LayerPixels::Rgba(_))
            && std::sync::Arc::ptr_eq(&self.pixels, &other.pixels)
            && self.name == other.name
            && self.hue_shift == other.hue_shift
            && self.sat_scale == other.sat_scale
            && self.val_scale == other.val_scale
            && self.multiply_color == other.multiply_color
            && self.screen_color == other.screen_color
    }

    pub fn has_color_grade(&self) -> bool {
        self.hue_shift.abs() > 0.25
            || (self.sat_scale - 1.0).abs() > 0.005
            || (self.val_scale - 1.0).abs() > 0.005
            || (self.multiply_color[0] - 1.0).abs() > 0.005
            || (self.multiply_color[1] - 1.0).abs() > 0.005
            || (self.multiply_color[2] - 1.0).abs() > 0.005
            || self.screen_color[0].abs() > 0.005
            || self.screen_color[1].abs() > 0.005
            || self.screen_color[2].abs() > 0.005
    }

    pub fn reset_color_grade(&mut self) {
        self.hue_shift = 0.0;
        self.sat_scale = 1.0;
        self.val_scale = 1.0;
        self.multiply_color = [1.0, 1.0, 1.0];
        self.screen_color = [0.0, 0.0, 0.0];
    }
}

enum LayerPixels {
    Mask(Vec<u8>),
    Rgba(RgbaImage),
}

/// Foreground QA belongs to the artwork, including after a project round trip.
/// A half portrait can be edited even when it cannot pass full-body delivery.
#[derive(Clone, Default, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct ForegroundReview {
    pub method: String,
    pub review_required: bool,
    pub clipped_edges: Vec<String>,
    pub reason: String,
    #[serde(flatten)]
    details: BTreeMap<String, serde_json::Value>,
}

impl ForegroundReview {
    pub fn reference(&self)->Option<&str>{
        self.details.get("qa_reference")?.as_str().filter(|t|matches!(*t,"estimated_input_silhouette"|"source_alpha"))
    }
    pub fn scan(&self)->Option<&serde_json::Value>{self.details.get("vector")}
    pub fn split_details(&self,name:&str)->Option<&serde_json::Value>{
        self.details.get("split_parts")?.get(name)
    }
}

#[derive(Clone)]
pub struct Segmentation {
    pub foreground: Option<ForegroundReview>,
    pub image: RgbaImage,
    pub model_name: String,
    pub layers: Vec<Layer>,
    pub evidence: Evidence,
}

pub type Evidence = BTreeMap<String, serde_json::Value>;

fn evidence_key(key: &str, document: bool) -> bool {
    key.starts_with("completion_") || if document {
        matches!(key, "parsing" | "standard_profile" | "generated_part_count" | "review_required")
    } else {
        matches!(key, "completed" | "completed_pixels" | "filled_pixels" | "filled_count"
            | "synthesized" | "status" | "provenance" | "mouth_fit" | "split_limited" | "split_warnings"
            | "review_required")
    }
}

fn checked_evidence(mut evidence: Evidence, document: bool) -> Result<Evidence> {
    evidence.retain(|key, _| evidence_key(key, document));
    fn bounded(value: &serde_json::Value, depth: usize, nodes: &mut usize) -> bool {
        *nodes += 1;
        if depth > 12 || *nodes > 8192 { return false; }
        match value {
            serde_json::Value::String(s) => s.len() <= 16384,
            serde_json::Value::Array(values) => values.len() <= 2048
                && values.iter().all(|v| bounded(v, depth + 1, nodes)),
            serde_json::Value::Object(values) => values.len() <= 256
                && values.iter().all(|(k,v)| k.len() <= 128 && bounded(v, depth + 1, nodes)),
            _ => true,
        }
    }
    let mut nodes = 0;
    if evidence.len() > 128 || evidence.iter().any(|(key, value)|
        key.len() > 128 || !bounded(value, 0, &mut nodes))
        || serde_json::to_vec(&evidence)?.len() > if document { 256 * 1024 } else { 64 * 1024 }
    {
        return Err("图层来源证据超过结构或大小限制".into());
    }
    Ok(evidence)
}

fn changed_evidence(mut evidence: Evidence, status: &str, scope: &str) -> Evidence {
    evidence.insert("completion_evidence_status".into(), status.into());
    evidence.insert("completion_evidence_scope".into(), scope.into());
    evidence.insert("review_required".into(), true.into());
    evidence
}

pub fn open_image(path: &Path) -> Result<DynamicImage> {
    if vector::is_svg(path){
        let prepared=vector::prepare(path)?;
        return Ok(image::load_from_memory_with_format(&prepared.png,image::ImageFormat::Png)?);
    }
    let mut reader = ImageReader::open(path)?.with_guessed_format()?;
    let mut limits = image::Limits::default();
    limits.max_image_width = Some(MAX_SIDE);
    limits.max_image_height = Some(MAX_SIDE);
    limits.max_alloc = Some(256 * 1024 * 1024);
    reader.limits(limits);
    use image::ImageDecoder;
    let mut decoder=reader.into_decoder()?;
    let (w,h)=decoder.dimensions();
    if w==0||h==0||w>MAX_SIDE||h>MAX_SIDE||decoder.total_bytes()>256*1024*1024{
        return Err("图片尺寸超出安全范围，请先缩小图片".into())
    }
    let orientation=decoder.orientation().unwrap_or(image::metadata::Orientation::NoTransforms);
    let mut img=DynamicImage::from_decoder(decoder)?;
    img.apply_orientation(orientation);
    img.apply_color_space(image::metadata::Cicp::SRGB, Default::default())?;
    Ok(img)
}

impl ImageInput {
    fn prepare(&self, image: &DynamicImage) -> Result<Vec<f32>> {
        let [batch, channels, height, width] = self.shape;
        if batch != 1
            || !matches!(channels, 1 | 3)
            || !(1..=4096).contains(&height)
            || !(1..=4096).contains(&width)
        {
            return Err("模型输入应为 [1,1,H,W] 或 [1,3,H,W]，H/W 应在 1–4096 内".into());
        }
        let order = self.color_order.as_deref().unwrap_or("RGB");
        let bgr = order.eq_ignore_ascii_case("BGR");
        if !bgr && !order.eq_ignore_ascii_case("RGB") {
            return Err("input.color_order 应为 RGB 或 BGR".into());
        }
        let scale = self.scale.unwrap_or(1.0 / 255.0);
        let mean = self.mean.as_deref().unwrap_or(&[0.0, 0.0, 0.0]);
        let std = self.std.as_deref().unwrap_or(&[1.0, 1.0, 1.0]);
        let valid_length = |v: &[f32]| v.len() == 3 || (channels == 1 && v.len() == 1);
        if !scale.is_finite()
            || !valid_length(mean)
            || !valid_length(std)
            || mean.iter().any(|v| !v.is_finite())
            || std.iter().any(|v| !v.is_finite() || *v == 0.0)
        {
            return Err("input 的 scale、mean 或 std 无效".into());
        }
        let pixels = width * height;
        let mut tensor = vec![0.0; channels * pixels];
        if channels == 1 {
            let resized = image::imageops::resize(
                &image.to_luma8(),
                width as u32,
                height as u32,
                FilterType::Triangle,
            );
            for (value, pixel) in tensor.iter_mut().zip(resized.into_raw()) {
                *value = (f32::from(pixel) * scale - mean[0]) / std[0];
            }
        } else {
            let resized = image::imageops::resize(
                &image.to_rgb8(),
                width as u32,
                height as u32,
                FilterType::Triangle,
            );
            for (index, pixel) in resized.pixels().enumerate() {
                for channel in 0..3 {
                    let source = if bgr { 2 - channel } else { channel };
                    tensor[channel * pixels + index] =
                        (f32::from(pixel[source]) * scale - mean[channel]) / std[channel];
                }
            }
        }
        if tensor.iter().any(|value| !value.is_finite()) {
            return Err("模型输入归一化产生了非有限值".into());
        }
        Ok(tensor)
    }
}

pub fn default_runtime() -> PathBuf {
    if let Some(path) = std::env::var_os("ORT_DYLIB_PATH").filter(|p| !p.is_empty()) {
        return path.into();
    }
    let library = if cfg!(windows) {
        "onnxruntime.dll"
    } else if cfg!(target_os = "macos") {
        "libonnxruntime.dylib"
    } else {
        "libonnxruntime.so"
    };
    std::env::current_exe()
        .ok()
        .and_then(|path| path.parent().map(|dir| dir.join(library)))
        .unwrap_or_else(|| PathBuf::from(library))
}

fn environment(path: &Path) -> Result<Environment> {
    let path = path
        .canonicalize()
        .map_err(|e| format!("找不到 ONNX Runtime（{}）：{e}", path.display()))?;
    let mut loaded = RUNTIME.lock().map_err(|_| "ONNX Runtime 初始化异常")?;
    if let Some((loaded_path, environment)) = loaded.as_ref() {
        if loaded_path != &path {
            return Err("ONNX Runtime 已加载，请重新启动工作台后切换运行时库".into());
        }
        return Ok(environment.clone());
    }
    let environment = ort::init_from(&path)
        .map_err(|e| format!("无法加载 ONNX Runtime（{}）：{e}", path.display()))?
        .with_name("Pygmalion Native Studio")
        .build()?;
    *loaded = Some((path, environment.clone()));
    Ok(environment)
}

pub fn segment(
    image_path: &Path,
    manifest_path: &Path,
    runtime_path: &Path,
) -> Result<Segmentation> {
    let manifest_path = manifest_path.canonicalize()?;
    if manifest_path.metadata()?.len() > 1024 * 1024 {
        return Err("model.json 超过 1 MiB".into());
    }
    let manifest: ModelManifest = serde_json::from_reader(fs::File::open(&manifest_path)?)?;
    if manifest.schema_version != "1.0"
        || manifest.task != "segmentation"
        || manifest.format.as_deref().unwrap_or("onnx") != "onnx"
        || manifest.name.trim().is_empty()
    {
        return Err("需要 schema_version=1.0 的 ONNX segmentation 模型清单".into());
    }
    let mut names = HashSet::new();
    if manifest.output.labels.is_empty()
        || manifest.output.labels.len() > 128
        || manifest
            .output
            .labels
            .values()
            .any(|name| name.trim().is_empty() || !names.insert(name))
    {
        return Err("output.labels 必须包含 1–128 个互不重复的部件名称".into());
    }
    let model_dir = manifest_path.parent().ok_or("模型清单缺少目录")?;
    let weights = model_dir.join(&manifest.file).canonicalize()?;
    if manifest.file.is_absolute() || !weights.starts_with(model_dir) || !weights.is_file() {
        return Err("权重文件必须位于 model.json 所在目录内".into());
    }

    let original = open_image(image_path)?;
    let tensor = manifest.input.prepare(&original)?;
    let image = original.into_rgba8();
    let pixels = image.width() as usize * image.height() as usize;
    if pixels > MASK_BUDGET / manifest.output.labels.len() {
        return Err("图像尺寸和部件数量超出 128 MiB 的遮罩预算，请缩小图像".into());
    }

    let environment = environment(runtime_path)?;
    let mut session = Session::builder(&environment)?.commit_from_file(weights)?;
    if session.inputs().len() != 1 || session.outputs().is_empty() {
        return Err("目前需要单输入 ONNX 模型和至少一个输出张量".into());
    }
    let output_name = match manifest.output.name.as_deref() {
        Some(name) if session.outputs().iter().any(|output| output.name() == name) => name,
        _ if session.outputs().len() == 1 => session.outputs()[0].name(),
        _ => return Err("模型有多个输出，请在 output.name 指定要使用的张量".into()),
    }
    .to_owned();
    let input = Tensor::from_array((manifest.input.shape, tensor))?;
    let outputs = session.run(ort::inputs![input])?;
    let value = outputs.get(&output_name).ok_or("模型未返回所选张量")?;
    let mut layers = Vec::new();
    match manifest.output.kind {
        OutputKind::Masks => {
            let (shape, values) = value.try_extract_tensor::<f32>()?;
            let (channels, height, width) = match shape.as_ref() {
                &[1, c, h, w] | &[c, h, w] if c > 0 && h > 0 && w > 0 => {
                    (c as usize, h as usize, w as usize)
                }
                _ => return Err("masks 输出应为 [C,H,W] 或 [1,C,H,W]".into()),
            };
            for (&channel, name) in &manifest.output.labels {
                if channel >= channels {
                    return Err(format!("部件 {name} 对应的通道 {channel} 超出模型输出").into());
                }
                let plane = width * height;
                let scores = &values[channel * plane..(channel + 1) * plane];
                if scores.iter().any(|score| !score.is_finite()) {
                    return Err(format!("部件 {name} 的输出存在非有限值").into());
                }
                add_layer(&mut layers, &image, name, width, height, |i| {
                    scores[i] > 0.5
                });
            }
        }
        OutputKind::LabelMap => {
            if let Ok((shape, values)) = value.try_extract_tensor::<i64>() {
                let (width, height) = label_dimensions(shape.as_ref())?;
                for (&label, name) in &manifest.output.labels {
                    let label = i64::try_from(label)?;
                    add_layer(&mut layers, &image, name, width, height, |i| {
                        values[i] == label
                    });
                }
            } else if let Ok((shape, values)) = value.try_extract_tensor::<i32>() {
                let (width, height) = label_dimensions(shape.as_ref())?;
                for (&label, name) in &manifest.output.labels {
                    let label = i32::try_from(label)?;
                    add_layer(&mut layers, &image, name, width, height, |i| {
                        values[i] == label
                    });
                }
            } else if let Ok((shape, values)) = value.try_extract_tensor::<u8>() {
                let (width, height) = label_dimensions(shape.as_ref())?;
                for (&label, name) in &manifest.output.labels {
                    let label = u8::try_from(label)?;
                    add_layer(&mut layers, &image, name, width, height, |i| {
                        values[i] == label
                    });
                }
            } else {
                let (shape, values) = value.try_extract_tensor::<f32>()?;
                let (width, height) = label_dimensions(shape.as_ref())?;
                if values.iter().any(|v| !v.is_finite()) {
                    return Err("label_map 存在非有限值".into());
                }
                for (&label, name) in &manifest.output.labels {
                    if label > 16_777_216 {
                        return Err("float32 label_map 不能精确表示该标签".into());
                    }
                    add_layer(&mut layers, &image, name, width, height, |i| {
                        values[i] == label as f32
                    });
                }
            }
        }
    }
    if layers.is_empty() {
        return Err("模型未识别出可用部件".into());
    }
    Ok(Segmentation {
        image,
        foreground: None,
        model_name: manifest.name,
        layers,
        evidence: Evidence::new(),
    })
}

fn label_dimensions(shape: &[i64]) -> Result<(usize, usize)> {
    match *shape {
        [h, w] | [1, h, w] | [1, 1, h, w] if h > 0 && w > 0 => Ok((w as usize, h as usize)),
        _ => Err("label_map 应为 [H,W]、[1,H,W] 或 [1,1,H,W]".into()),
    }
}

fn add_layer(
    layers: &mut Vec<Layer>,
    image: &RgbaImage,
    name: &str,
    width: usize,
    height: usize,
    contains: impl Fn(usize) -> bool,
) {
    let source_width = image.width() as usize;
    let source_height = image.height() as usize;
    let mut mask = Vec::with_capacity(source_width * source_height);
    for (x, y, pixel) in image.enumerate_pixels() {
        let mask_x = ((2 * x as usize + 1) * width) / (2 * source_width);
        let mask_y = ((2 * y as usize + 1) * height) / (2 * source_height);
        mask.push(u8::from(
            pixel.0[3] > 0 && contains(mask_y * width + mask_x),
        ));
    }
    if mask.contains(&1) {
        layers.push(Layer::from_pixels(
            name.to_owned(),
            LayerPixels::Mask(mask),
            true,
            255,
        ));
    }
}

#[derive(Serialize, Deserialize)]
struct ExportManifest {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    foreground: Option<ForegroundReview>,
    model: String,
    canvas: [u32; 2],
    layers: Vec<ExportLayer>,
    #[serde(flatten)]
    evidence: Evidence,
}

#[derive(Serialize, Deserialize)]
struct ExportLayer {
    #[serde(default = "new_layer_id")]
    id: String,
    name: String,
    file: String,
    #[serde(default, skip_serializing_if = "String::is_empty")]
    group_path: String,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    groups: Vec<LayerGroup>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    psd_bounds: Option<[i32; 4]>,
    #[serde(default = "visible_default")]
    visible: bool,
    #[serde(default = "opacity_default")]
    opacity: u8,
    #[serde(default)]
    blend_mode: BlendMode,
    #[serde(default)]
    clipping_mask: bool,
    #[serde(default)]
    locked: bool,
    #[serde(default)]
    hue_shift: f32,
    #[serde(default = "one_f32")]
    sat_scale: f32,
    #[serde(default = "one_f32")]
    val_scale: f32,
    #[serde(default)]
    draw_order_offset: i16,
    #[serde(default = "white_rgb")]
    multiply_color: [f32; 3],
    #[serde(default)]
    screen_color: [f32; 3],
    #[serde(flatten)]
    evidence: Evidence,
}

fn new_layer_id() -> String {
    uuid::Uuid::new_v4().to_string()
}

fn visible_default() -> bool {
    true
}
fn opacity_default() -> u8 {
    255
}
fn one_f32() -> f32 {
    1.0
}
fn white_rgb() -> [f32; 3] {
    [1.0, 1.0, 1.0]
}

fn scale_alpha(alpha: u8, opacity: u8) -> u8 {
    ((u16::from(alpha) * u16::from(opacity) + 127) / 255) as u8
}

fn rgb_to_hsv(r: f32, g: f32, b: f32) -> (f32, f32, f32) {
    let max = r.max(g).max(b);
    let min = r.min(g).min(b);
    let d = max - min;
    let h = if d < 1e-6 {
        0.0
    } else if (max - r).abs() < 1e-6 {
        60.0 * (((g - b) / d).rem_euclid(6.0))
    } else if (max - g).abs() < 1e-6 {
        60.0 * (((b - r) / d) + 2.0)
    } else {
        60.0 * (((r - g) / d) + 4.0)
    };
    let s = if max < 1e-6 { 0.0 } else { d / max };
    (h, s, max)
}

fn hsv_to_rgb(h: f32, s: f32, v: f32) -> (f32, f32, f32) {
    let h = h.rem_euclid(360.0);
    let c = v * s;
    let x = c * (1.0 - ((h / 60.0).rem_euclid(2.0) - 1.0).abs());
    let m = v - c;
    let (r1, g1, b1) = if h < 60.0 {
        (c, x, 0.0)
    } else if h < 120.0 {
        (x, c, 0.0)
    } else if h < 180.0 {
        (0.0, c, x)
    } else if h < 240.0 {
        (0.0, x, c)
    } else if h < 300.0 {
        (x, 0.0, c)
    } else {
        (c, 0.0, x)
    };
    (
        (r1 + m).clamp(0.0, 1.0),
        (g1 + m).clamp(0.0, 1.0),
        (b1 + m).clamp(0.0, 1.0),
    )
}

fn apply_layer_color_grade(layer: &Layer, img: &mut RgbaImage) {
    if !layer.has_color_grade() {
        return;
    }
    let do_hsv = layer.hue_shift.abs() > 0.25
        || (layer.sat_scale - 1.0).abs() > 0.005
        || (layer.val_scale - 1.0).abs() > 0.005;
    let [mr, mg, mb] = layer.multiply_color;
    let [sr, sg, sb] = layer.screen_color;
    for px in img.pixels_mut() {
        if px.0[3] == 0 {
            continue;
        }
        let mut r = f32::from(px.0[0]) / 255.0;
        let mut g = f32::from(px.0[1]) / 255.0;
        let mut b = f32::from(px.0[2]) / 255.0;
        if do_hsv {
            let (h, s, v) = rgb_to_hsv(r, g, b);
            let (nr, ng, nb) = hsv_to_rgb(
                h + layer.hue_shift,
                (s * layer.sat_scale).clamp(0.0, 1.0),
                (v * layer.val_scale).clamp(0.0, 1.0),
            );
            r = nr;
            g = ng;
            b = nb;
        }
        // Cubism 5.0+ Multiply Color then Screen Color: out = 1 - (1 - c*m)*(1 - s)
        r = (1.0 - (1.0 - (r * mr).clamp(0.0, 1.0)) * (1.0 - sr.clamp(0.0, 1.0))).clamp(0.0, 1.0);
        g = (1.0 - (1.0 - (g * mg).clamp(0.0, 1.0)) * (1.0 - sg.clamp(0.0, 1.0))).clamp(0.0, 1.0);
        b = (1.0 - (1.0 - (b * mb).clamp(0.0, 1.0)) * (1.0 - sb.clamp(0.0, 1.0))).clamp(0.0, 1.0);
        px.0[0] = (r * 255.0).round() as u8;
        px.0[1] = (g * 255.0).round() as u8;
        px.0[2] = (b * 255.0).round() as u8;
    }
}

#[inline]
fn blend_channel(cb: f32, cs: f32, mode: BlendMode) -> f32 {
    match mode {
        BlendMode::Normal => cs,
        BlendMode::Multiply => cb * cs,
        BlendMode::Screen => 1.0 - (1.0 - cb) * (1.0 - cs),
        BlendMode::Overlay => {
            if cb < 0.5 {
                2.0 * cb * cs
            } else {
                1.0 - 2.0 * (1.0 - cb) * (1.0 - cs)
            }
        }
        BlendMode::Add => (cb + cs).min(1.0),
    }
}

fn blend_rgba_pixel(base: &mut image::Rgba<u8>, top: image::Rgba<u8>, mode: BlendMode) {
    if mode == BlendMode::Normal {
        use image::Pixel;
        base.blend(&top);
        return;
    }
    let sa = f32::from(top.0[3]) / 255.0;
    if sa <= 0.0 {
        return;
    }
    let da = f32::from(base.0[3]) / 255.0;
    let out_a = sa + da * (1.0 - sa);
    if out_a <= 1e-6 {
        *base = image::Rgba([0, 0, 0, 0]);
        return;
    }
    for ch in 0..3 {
        let cb = f32::from(base.0[ch]) / 255.0;
        let cs = f32::from(top.0[ch]) / 255.0;
        let blended = blend_channel(cb, cs, mode);
        // Standard W3C Compositing & Blending Level 1 formula
        let premul = (1.0 - sa) * da * cb + (1.0 - da) * sa * cs + sa * da * blended;
        base.0[ch] = ((premul / out_a).clamp(0.0, 1.0) * 255.0).round() as u8;
    }
    base.0[3] = (out_a.clamp(0.0, 1.0) * 255.0).round() as u8;
}


mod split;
mod tiles;
pub(crate) mod vector;
pub(crate) mod local;

impl Segmentation {
    pub fn layer_thumbnail(&self, index: usize, thumb_size: u32) -> RgbaImage {
        let (_, full) = self.layer_region(index);
        let (w, h) = full.dimensions();
        if w == 0 || h == 0 {
            return RgbaImage::new(thumb_size, thumb_size);
        }
        let (mut x0, mut y0, mut x1, mut y1) = (w, h, 0u32, 0u32);
        let mut y = 0;
        while y < h {
            let mut x = 0;
            while x < w {
                if full.get_pixel(x, y).0[3] > 10 {
                    x0 = x0.min(x);
                    y0 = y0.min(y);
                    x1 = x1.max(x);
                    y1 = y1.max(y);
                }
                x += 1;
            }
            y += 1;
        }
        if x1 < x0 || y1 < y0 {
            return RgbaImage::new(thumb_size, thumb_size);
        }
        let pad = 4_u32;
        let cx0 = x0.saturating_sub(pad);
        let cy0 = y0.saturating_sub(pad);
        let cw = (x1.saturating_add(pad).min(w - 1) - cx0 + 1).max(1);
        let ch = (y1.saturating_add(pad).min(h - 1) - cy0 + 1).max(1);
        let cropped = image::imageops::crop_imm(full.as_ref(), cx0, cy0, cw, ch).to_image();
        let side = cw.max(ch);
        let mut square = RgbaImage::new(side, side);
        let ox = (side - cw) / 2;
        let oy = (side - ch) / 2;
        image::imageops::overlay(&mut square, &cropped, i64::from(ox), i64::from(oy));
        image::imageops::resize(&square, thumb_size, thumb_size, FilterType::Triangle)
    }

    pub fn replace_layer_image(&mut self, index: usize, image: RgbaImage) -> bool {
        if image.dimensions() != self.image.dimensions() || index >= self.layers.len() {
            return false;
        }
        if self.layers[index].locked {
            return false;
        }
        let changed = self.layer_image(index) != image;
        let layer = &mut self.layers[index];
        if let Some((origin, original)) = &layer.offcanvas {
            let (new_origin, merged) = crate::psd::update_region(*origin, original, &image);
            layer.offcanvas = Some((new_origin, std::sync::Arc::new(merged)));
        }
        (layer.pixel_origin, layer.pixels) = tiles::pack(LayerPixels::Rgba(image));
        // The retouch canvas is the graded image shown in the editor.
        layer.reset_color_grade();
        if changed {
            layer.evidence = changed_evidence(
                std::mem::take(&mut layer.evidence),
                "source_pixels_changed",
                "source_pixels",
            );
        }
        true
    }

    pub fn insert_layer_image(&mut self, index: usize, name: String, image: RgbaImage) -> bool {
        if image.dimensions() != self.image.dimensions() || self.layers.len() >= 128 {
            return false;
        }
        let index = index.min(self.layers.len());
        let groups = self
            .layers
            .get(index.saturating_sub(1))
            .map(|layer| layer.groups.clone())
            .unwrap_or_default();
        let mut layer = Layer::from_pixels(name, LayerPixels::Rgba(image), true, 255);
        layer.groups = groups;
        layer.evidence = changed_evidence(Evidence::new(), "added", "unassessed_pixels");
        self.layers.insert(index, layer);
        true
    }

    pub fn merge_visible_pair(&self, top: usize) -> Option<Layer> {
        let lower = top.checked_sub(1)?;
        let top_layer = self.layers.get(top)?;
        let lower_layer = self.layers.get(lower)?;
        if !top_layer.visible
            || !lower_layer.visible
            || top_layer.locked
            || lower_layer.locked
            || !top_layer.group_visible()
            || !lower_layer.group_visible()
            || top_layer.groups != lower_layer.groups
        {
            return None;
        }
        let mut base = self.layer_image(lower);
        let foreground = self.layer_image(top);
        for (bottom, mut top_px) in base.pixels_mut().zip(foreground.pixels().copied()) {
            bottom.0[3] = scale_alpha(bottom.0[3], lower_layer.opacity);
            top_px.0[3] = scale_alpha(top_px.0[3], top_layer.opacity);
            if top_layer.clipping_mask {
                top_px.0[3] = scale_alpha(top_px.0[3], bottom.0[3]);
            }
            blend_rgba_pixel(bottom, top_px, top_layer.blend_mode);
        }
        let mut sources = Vec::new();
        let mut source_ids = std::collections::BTreeSet::new();
        for layer in [lower_layer, top_layer] {
            if let Some(previous) = layer
                .evidence
                .get("completion_source_evidence")
                .and_then(|value| value.as_array())
            {
                for source in previous {
                    if let Some(id) = source.get("layer_id").and_then(|id| id.as_str()) {
                        if source_ids.insert(id.to_owned()) {
                            sources.push(source.clone());
                        }
                    }
                }
            }
            let mut evidence = layer.evidence.clone();
            // Flatten the source catalogue so repeated merges retain measurements
            // without increasing JSON nesting depth.
            evidence.remove("completion_source_evidence");
            let source = serde_json::json!({"layer_id": layer.id, "metadata": evidence});
            if source_ids.insert(layer.id.clone()) {
                sources.push(source);
            } else if let Some(existing) = sources.iter_mut().find(|source| {
                source.get("layer_id").and_then(|id| id.as_str()) == Some(layer.id.as_str())
            }) {
                *existing = source;
            }
        }
        let mut evidence = changed_evidence(Evidence::new(), "derived", "source_layers");
        evidence.insert(
            "completion_source_layer_ids".into(),
            serde_json::json!([lower_layer.id, top_layer.id]),
        );
        evidence.insert("completion_source_evidence".into(), sources.into());
        let evidence = checked_evidence(evidence, false).ok()?;
        let mut merged = Layer::from_pixels(
            format!("{} + {}", lower_layer.name, top_layer.name),
            LayerPixels::Rgba(base),
            true,
            255,
        );
        merged.groups = lower_layer.groups.clone();
        merged.evidence = evidence;
        merged.offcanvas = lower_layer.offcanvas.clone();
        Some(merged)
    }

    pub fn composite(&self) -> RgbaImage {
        let mut composite = RgbaImage::new(self.image.width(), self.image.height());
        self.paint_stack(0, self.layers.len(), 0, &mut composite);
        composite
    }

    fn paint_stack(&self, mut first: usize, end: usize, depth: usize, target: &mut RgbaImage) {
        use image::Pixel;
        let mut clip_base: Option<usize> = None;
        while first < end {
            let layer = &self.layers[first];
            if let Some(group) = layer.groups.get(depth) {
                let next = first
                    + self.layers[first..end]
                        .iter()
                        .take_while(|sibling| sibling.groups.get(depth) == Some(group))
                        .count();
                let start = first;
                first = next;
                if !group.visible || group.opacity == 0 {
                    continue;
                }
                if group.opacity == 255 {
                    self.paint_stack(start, next, depth + 1, target);
                } else {
                    // Attenuate the aggregate once so overlapping children cannot
                    // make a partially transparent group more opaque than intended.
                    let mut buffer = RgbaImage::new(target.width(), target.height());
                    self.paint_stack(start, next, depth + 1, &mut buffer);
                    for (base, mut top) in target.pixels_mut().zip(buffer.pixels().copied()) {
                        top.0[3] = scale_alpha(top.0[3], group.opacity);
                        base.blend(&top);
                    }
                }
                clip_base = None;
            } else {
                let index = first;
                first += 1;
                if !layer.clipping_mask {
                    clip_base = Some(index);
                }
                if !layer.visible || layer.opacity == 0 {
                    continue;
                }
                let ([left, top], pixels) = self.layer_region(index);
                let (w, h) = (target.width() as i64, target.height() as i64);
                let clip = if layer.clipping_mask { clip_base } else { None };
                for (x, y, src) in pixels.enumerate_pixels() {
                    let nx = i64::from(left) + i64::from(x);
                    let ny = i64::from(top) + i64::from(y);
                    if nx < 0 || ny < 0 || nx >= w || ny >= h {
                        continue;
                    }
                    let (nx, ny) = (nx as u32, ny as u32);
                    let mut pixel = *src;
                    pixel.0[3] = scale_alpha(pixel.0[3], layer.opacity);
                    if pixel.0[3] == 0 {
                        continue;
                    }
                    if let Some(base_index) = clip {
                        let mask_alpha = self.layers[base_index].alpha_at(&self.image, nx, ny);
                        pixel.0[3] = scale_alpha(pixel.0[3], mask_alpha);
                    }
                    if pixel.0[3] > 0 {
                        blend_rgba_pixel(target.get_pixel_mut(nx, ny), pixel, layer.blend_mode);
                    }
                }
            }
        }
    }

    /// Composite respecting PS BlendMode, Clipping Masks, HSV/Cubism tint,
    /// group visibility/opacity, and optional Peel-Test / 2.5D explode offsets.
    pub fn composite_with_peel(
        &self,
        selected_layer: Option<usize>,
        peel_px: f32,
        explode_25d: bool,
    ) -> RgbaImage {
        if peel_px.abs() < 0.25 {
            return self.composite();
        }
        let (w, h) = self.image.dimensions();
        let mut composite = RgbaImage::new(w, h);
        let mut clip_base: Option<&Layer> = None;
        let total_layers = self.layers.len().max(1);
        let mut order: Vec<usize> = (0..self.layers.len()).collect();
        if self.layers.iter().any(|l| l.draw_order_offset != 0) {
            order.sort_by_key(|&i| (i as i32) * 10 + i32::from(self.layers[i].draw_order_offset));
        }

        for index in order {
            let layer = &self.layers[index];
            if !layer.clipping_mask {
                clip_base = Some(layer);
            }
            if !layer.visible || layer.opacity == 0 || !layer.group_visible() {
                continue;
            }
            let ([left, top], pixels) = self.layer_region(index);
            let (dx, dy) = if explode_25d {
                let centered = (index as f32 / total_layers as f32) - 0.5;
                (
                    (centered * peel_px * 2.4).round() as i32,
                    (-centered * peel_px * 0.65).round() as i32,
                )
            } else if selected_layer == Some(index) {
                (peel_px.round() as i32, (-peel_px * 0.25).round() as i32)
            } else {
                (0, 0)
            };
            let group_alpha = layer
                .groups
                .iter()
                .fold(255u8, |acc, group| scale_alpha(acc, group.opacity));
            let clip = if layer.clipping_mask { clip_base } else { None };
            for (x, y, src) in pixels.enumerate_pixels() {
                if src[3] == 0 {
                    continue;
                }
                let nx = (left + x) as i64 + i64::from(dx);
                let ny = (top + y) as i64 + i64::from(dy);
                if nx < 0 || ny < 0 || nx >= i64::from(w) || ny >= i64::from(h) {
                    continue;
                }
                let (nx, ny) = (nx as u32, ny as u32);
                let mut pixel = *src;
                pixel[3] = scale_alpha(scale_alpha(pixel[3], layer.opacity), group_alpha);
                if let Some(mask) = clip {
                    pixel[3] = scale_alpha(pixel[3], mask.alpha_at(&self.image, nx, ny));
                }
                if pixel[3] > 0 {
                    blend_rgba_pixel(composite.get_pixel_mut(nx, ny), pixel, layer.blend_mode);
                }
            }
        }
        composite
    }

    pub(crate) fn psd_region(
        &self,
        index: usize,
    ) -> ([i32; 2], std::borrow::Cow<'_, RgbaImage>) {
        use std::borrow::Cow;
        if let Some((origin, original)) = &self.layers[index].offcanvas {
            let canvas = self.layer_image(index);
            let (merged_origin, merged) = crate::psd::update_region(*origin, original, &canvas);
            return (merged_origin, Cow::Owned(merged));
        }
        let image = self.layer_image(index);
        let [x, y, w, h] = crate::psd::pixel_rect(&image);
        (
            [x as i32, y as i32],
            Cow::Owned(image::imageops::crop_imm(&image, x, y, w, h).to_image()),
        )
    }

    pub fn import_psd(path: &Path) -> Result<Self> {
        use std::io::Read;
        let mut bytes = Vec::new();
        fs::File::open(path)?
            .take(PSD_IMPORT_BUDGET + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() as u64 > PSD_IMPORT_BUDGET {
            return Err("PSD 文件超过 512 MiB".into());
        }
        let (width, height, records) = crate::psd::read(&bytes, PSD_IMPORT_BUDGET)?;
        let mut layers = Vec::with_capacity(records.len());
        for record in records {
            let mut layer = Layer::from_region(
                record.name,
                record.origin,
                record.image,
                record.visible,
                record.opacity,
                width,
                height,
            );
            layer.groups = record.groups;
            layer.blend_mode = match &record.blend_key {
                b"mul " => BlendMode::Multiply,
                b"scrn" => BlendMode::Screen,
                b"over" => BlendMode::Overlay,
                b"lddg" => BlendMode::Add,
                _ => BlendMode::Normal,
            };
            layer.clipping_mask = record.clipping_mask;
            layers.push(layer);
        }
        let mut document = Self {
            image: RgbaImage::new(width, height),
            foreground: None,
            model_name: path
                .file_stem()
                .unwrap_or_default()
                .to_string_lossy()
                .into_owned(),
            layers,
            evidence: Evidence::new(),
        };
        document.image = document.composite();
        Ok(document)
    }

    pub fn import_png_folder(folder: &Path) -> Result<Self> {
        let mut files = Vec::new();
        for entry in fs::read_dir(folder)? {
            let path = entry?.path();
            if path
                .extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("png"))
                && path.is_file()
            {
                files.push(path);
                if files.len() > 128 {
                    return Err("一次最多导入 128 个图层".into());
                }
            }
        }
        files.sort();
        if files.is_empty() {
            return Err("目录中没有 PNG 图层".into());
        }
        let mut dimensions = None;
        let mut layers = Vec::new();
        for file in &files {
            let image = open_image(file)?.into_rgba8();
            let (width, height) = image.dimensions();
            if u64::from(width) * u64::from(height) * 4 * (files.len() as u64 + 1)
                > MASK_BUDGET as u64
            {
                return Err("图层大小超出内存预算".into());
            }
            if *dimensions.get_or_insert((width, height)) != (width, height) {
                return Err("批量导入需要画布尺寸一致的 PNG".into());
            }
            layers.push(Layer::from_pixels(
                file.file_stem()
                    .unwrap_or_default()
                    .to_string_lossy()
                    .into_owned(),
                LayerPixels::Rgba(image),
                true,
                255,
            ));
        }
        let (width, height) = dimensions.ok_or("目录中没有 PNG 图层")?;
        Ok(Self {
            image: RgbaImage::new(width, height),
            foreground: None,
            model_name: folder
                .file_name()
                .unwrap_or_default()
                .to_string_lossy()
                .into_owned(),
            layers,
            evidence: Evidence::new(),
        })
    }

    pub fn reopen(path: &Path) -> Result<Self> {
        let path = path.canonicalize()?;
        if path.metadata()?.len() > 1024 * 1024 {
            return Err("图层清单超过 1 MiB".into());
        }
        let manifest: ExportManifest =
            serde_json::from_reader(std::io::BufReader::new(fs::File::open(&path)?))?;
        let mut evidence = checked_evidence(manifest.evidence, true)?;
        let mut ids = std::collections::BTreeSet::new();
        for layer in &manifest.layers {
            if layer.id.is_empty() || layer.id.len() > 128 || !ids.insert(&layer.id) {
                return Err("图层 ID 为空、过长或重复".into());
            }
        }
        if !evidence.is_empty()
            || manifest
                .layers
                .iter()
                .any(|layer| layer.evidence.keys().any(|key| evidence_key(key, false)))
        {
            evidence
                .entry("completion_source_layer_ids".into())
                .or_insert_with(|| {
                    serde_json::json!(manifest.layers.iter().map(|layer| &layer.id).collect::<Vec<_>>())
                });
            evidence
                .entry("completion_evidence_scope".into())
                .or_insert_with(|| "source_manifest".into());
        }
        let evidence = checked_evidence(evidence, true)?;
        let [width, height] = manifest.canvas;
        let size = u64::from(width) * u64::from(height);
        if manifest.layers.is_empty()
            || manifest.layers.len() > 128
            || width == 0
            || height == 0
            || width > MAX_SIDE
            || height > MAX_SIDE
            || size * 4 * (manifest.layers.len() as u64 + 1) > PSD_IMPORT_BUDGET
        {
            return Err("图层数量或画布尺寸超出工作台内存预算".into());
        }
        let root = path.parent().ok_or("清单缺少目录")?;
        let mut remaining = PSD_IMPORT_BUDGET - size * 4;
        let mut layers = Vec::with_capacity(manifest.layers.len());
        for layer in manifest.layers {
            let mut layer_evidence = checked_evidence(layer.evidence, false)?;
            if !layer_evidence.is_empty() {
                layer_evidence
                    .entry("completion_evidence_scope".into())
                    .or_insert_with(|| "source_pixels".into());
                layer_evidence
                    .entry("completion_source_layer_id".into())
                    .or_insert_with(|| layer.id.clone().into());
            }
            let layer_evidence = checked_evidence(layer_evidence, false)?;
            let relative = Path::new(&layer.file);
            if relative.file_name() != Some(relative.as_os_str()) {
                return Err("图层文件名必须是清单同目录中的 PNG".into());
            }
            let file = root.join(relative).canonicalize()?;
            if file.parent() != Some(root) {
                return Err("图层文件不在清单目录内".into());
            }
            let rgba = open_image(&file)?.into_rgba8();
            if rgba.dimensions() != (width, height) {
                return Err(format!("图层 {} 与画布尺寸不一致", layer.name).into());
            }
            let groups = if layer.groups.is_empty() {
                LayerGroup::from_path(&layer.group_path)
            } else {
                layer.groups
            };
            crate::psd::validate_groups(&groups, width, height)?;
            let mut item = if let Some(bounds) = layer.psd_bounds {
                let (origin, region) = crate::psd::restore_region(
                    root,
                    relative,
                    bounds,
                    &rgba,
                    &mut remaining,
                )?;
                Layer::from_region(layer.name, origin, region, layer.visible, layer.opacity, width, height)
            } else {
                remaining = remaining
                    .checked_sub(size * 4)
                    .ok_or("图层大小超出工作台内存预算")?;
                Layer::from_pixels(layer.name, LayerPixels::Rgba(rgba), layer.visible, layer.opacity)
            };
            item.id = layer.id;
            item.groups = groups;
            item.evidence = layer_evidence;
            item.blend_mode = layer.blend_mode;
            item.clipping_mask = layer.clipping_mask;
            item.locked = layer.locked;
            item.hue_shift = layer.hue_shift;
            item.sat_scale = layer.sat_scale;
            item.val_scale = layer.val_scale;
            item.draw_order_offset = layer.draw_order_offset;
            item.multiply_color = layer.multiply_color;
            item.screen_color = layer.screen_color;
            layers.push(item);
        }
        let mut document = Self {
            image: RgbaImage::new(width, height),
            foreground: manifest.foreground,
            model_name: manifest.model,
            layers,
            evidence,
        };
        document.image = document.composite();
        if document
            .foreground
            .as_ref()
            .and_then(ForegroundReview::reference)
            .is_some()
        {
            // Fixed child path. The manifest can never supply a source filename.
            let file = root.join("review").join("portrait.png");
            let canonical = file.canonicalize()?;
            let review_dir = root.join("review").canonicalize()?;
            if canonical.parent() != Some(review_dir.as_path())
                || canonical.file_name() != Some(std::ffi::OsStr::new("portrait.png"))
            {
                return Err("拆分参考图超出当前工程目录".into());
            }
            let reference = open_image(&canonical)?.into_rgba8();
            if reference.dimensions() != (width, height) {
                return Err("拆分参考图尺寸与画布不一致".into());
            }
            document.image = reference;
        }
        Ok(document)
    }

    pub fn segment_52_python(
        image: &Path,
        python: &str,
        repo_root: &Path,
        guides: Option<&Self>,
    ) -> Result<(Self, serde_json::Value)> {
        let script = [
            repo_root.join("scripts/studio_segment_52.py"),
            repo_root.join("studio_segment_52.py"),
        ]
        .into_iter()
        .find(|p| p.is_file())
        .ok_or_else(|| {
            format!(
                "未找到本地 52 槽位分层脚本：{}",
                repo_root.join("scripts/studio_segment_52.py").display()
            )
        })?;
        let out_dir = tempfile::Builder::new()
            .prefix("pygmalion-seg52-")
            .tempdir()?;
        let mut command = std::process::Command::new(python);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000);
        }
        command.arg(&script);
        if let Some(doc) = guides {
            let dir = out_dir.path().join("registered");
            vector::export_guides(doc, &dir)?;
            command.arg("--guide-dir").arg(dir);
        }
        let mut roots = vec![repo_root.join("models")];
        if let Some(parent) = repo_root.parent() {
            roots.push(parent.join("models"));
        }
        if let Some(paths) = std::env::var_os("LIVE2D_MODELS_DIR") {
            roots.extend(std::env::split_paths(&paths));
        }
        let output = command
            .current_dir(repo_root)
            .arg("--image")
            .arg(image)
            .arg("--output")
            .arg(out_dir.path())
            .env("LIVE2D_MODELS_DIR", std::env::join_paths(roots)?)
            .env("HF_HUB_OFFLINE", "1")
            .env("PYTHONIOENCODING", "utf-8")
            .output()?;
        if !output.status.success() {
            let stderr = String::from_utf8_lossy(&output.stderr);
            let msg = stderr.trim();
            return Err(format!(
                "本地 52 槽位分层失败（{}）：{}",
                output.status,
                if msg.is_empty() { "未知错误" } else { msg }
            )
            .into());
        }
        let file = out_dir.path().join("layers.json");
        let layers = Self::reopen(&file)?;
        let evidence = serde_json::from_reader(fs::File::open(&file)?)?;
        Ok((layers, evidence))
    }

    pub fn export(&self, parent: &Path) -> Result<PathBuf> {
        let mut ids = std::collections::BTreeSet::new();
        if self
            .layers
            .iter()
            .any(|layer| layer.id.is_empty() || layer.id.len() > 128 || !ids.insert(&layer.id))
        {
            return Err("图层 ID 为空、过长或重复".into());
        }
        let mut evidence = checked_evidence(self.evidence.clone(), true)?;
        let source_ids = evidence
            .get("completion_source_layer_ids")
            .and_then(|v| v.as_array());
        let ids_changed = source_ids.is_some_and(|ids| {
            let source: std::collections::BTreeSet<_> =
                ids.iter().filter_map(|v| v.as_str()).collect();
            let current: std::collections::BTreeSet<_> =
                self.layers.iter().map(|l| l.id.as_str()).collect();
            source != current
        });
        let pixels_changed = self.layers.iter().any(|layer| {
            layer
                .evidence
                .get("completion_evidence_status")
                .and_then(|v| v.as_str())
                .is_some_and(|status| {
                    matches!(status, "source_pixels_changed" | "derived" | "added")
                })
        });
        if ids_changed || pixels_changed {
            evidence = changed_evidence(
                evidence,
                if pixels_changed {
                    "source_pixels_changed"
                } else {
                    "layer_set_changed"
                },
                "source_manifest",
            );
        }
        let evidence = checked_evidence(evidence, true)?;
        let mut checked_layers = Vec::with_capacity(self.layers.len());
        for layer in &self.layers {
            checked_layers.push(checked_evidence(layer.evidence.clone(), false)?);
        }
        let staging = tempfile::Builder::new()
            .prefix("pygmalion-")
            .tempdir_in(parent)?;
        if self
            .foreground
            .as_ref()
            .and_then(ForegroundReview::reference)
            .is_some()
        {
            let review = staging.path().join("review");
            fs::create_dir(&review)?;
            self.image.save(review.join("portrait.png"))?;
        }
        let mut manifest = ExportManifest {
            foreground: self.foreground.clone(),
            model: self.model_name.clone(),
            canvas: [self.image.width(), self.image.height()],
            layers: Vec::with_capacity(self.layers.len()),
            evidence,
        };
        for (index, layer) in self.layers.iter().enumerate() {
            let name: String = layer
                .name
                .chars()
                .take(48)
                .map(|ch| {
                    if ch.is_alphanumeric() || ch == '-' {
                        ch
                    } else {
                        '_'
                    }
                })
                .collect();
            let file = format!("{index:03}_{name}.png");
            self.layer_image(index).save(staging.path().join(&file))?;
            let psd_bounds = if let Some((origin, region)) = &layer.offcanvas {
                let bounds = [
                    origin[0],
                    origin[1],
                    region.width() as i32,
                    region.height() as i32,
                ];
                if crate::psd::extends_canvas(bounds, &self.image) && !region.is_empty() {
                    let extra = staging.path().join("offcanvas");
                    fs::create_dir_all(&extra)?;
                    region.save(extra.join(&file))?;
                }
                Some(bounds)
            } else {
                None
            };
            manifest.layers.push(ExportLayer {
                id: layer.id.clone(),
                name: layer.name.clone(),
                group_path: layer.group_path(),
                groups: layer.groups.clone(),
                psd_bounds,
                file,
                visible: layer.visible,
                opacity: layer.opacity,
                blend_mode: layer.blend_mode,
                clipping_mask: layer.clipping_mask,
                locked: layer.locked,
                hue_shift: 0.0, // baked into saved PNG
                sat_scale: 1.0,
                val_scale: 1.0,
                draw_order_offset: layer.draw_order_offset,
                multiply_color: [1.0, 1.0, 1.0],
                screen_color: [0.0, 0.0, 0.0],
                evidence: checked_layers[index].clone(),
            });
        }
        let encoded = serde_json::to_vec_pretty(&manifest)?;
        if encoded.len() > 1024 * 1024 {
            return Err("图层清单超过 1 MiB".into());
        }
        fs::write(staging.path().join("layers.json"), encoded)?;
        Ok(staging.keep())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn merged_visible_layers_preserve_composite() -> Result<()> {
        let input = tempfile::tempdir()?;
        RgbaImage::from_pixel(2, 2, image::Rgba([255, 0, 0, 255]))
            .save(input.path().join("1.png"))?;
        RgbaImage::from_pixel(2, 2, image::Rgba([0, 255, 0, 255]))
            .save(input.path().join("2.png"))?;
        let mut doc = Segmentation::import_png_folder(input.path())?;
        doc.layers[1].visible = false;
        assert!(doc.merge_visible_pair(1).is_none());
        doc.layers[1].visible = true;
        doc.layers[1].opacity = 127;
        let before = doc.composite();
        let merged = doc.merge_visible_pair(1).unwrap();
        doc.layers = vec![merged];
        assert_eq!(doc.composite(), before);
        Ok(())
    }

    #[test]
    fn imported_stack_preserves_order_visibility_opacity_and_layer_pixels() -> Result<()> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        let red = RgbaImage::from_pixel(3, 2, image::Rgba([255, 0, 0, 255]));
        let green = RgbaImage::from_pixel(3, 2, image::Rgba([0, 255, 0, 255]));
        red.save(input.path().join("a.png"))?;
        green.save(input.path().join("b.png"))?;
        let mut result = Segmentation::import_png_folder(input.path())?;
        assert_eq!(result.composite(), green);
        result.layers.swap(0, 1);
        result.layers[0].visible = false;
        result.layers[1].opacity = 127;
        assert_eq!(result.composite().get_pixel(0, 0).0, [255, 0, 0, 127]);
        let saved = result.export(output.path())?;
        let reopened = Segmentation::reopen(&saved.join("layers.json"))?;
        assert_eq!(reopened.layers[0].name, "b");
        assert!(!reopened.layers[0].visible);
        assert_eq!(reopened.layers[1].opacity, 127);
        assert_eq!(reopened.layer_image(0), green);
        assert_eq!(reopened.layer_image(1), red);
        assert_eq!(reopened.composite(), result.composite());
        Ok(())
    }

    #[test]
    fn exported_layers_reopen_and_export_with_identical_pixels() -> Result<()> {
        let folder = tempfile::tempdir()?;
        let original = Segmentation {
            image: RgbaImage::from_pixel(2, 1, image::Rgba([50, 100, 150, 200])),
            foreground: None,
            model_name: "fixture".into(),
            evidence: Evidence::new(),
            layers: vec![
                Layer::from_pixels("左".into(), LayerPixels::Mask(vec![1, 0]), true, 255),
                Layer::from_pixels("右".into(), LayerPixels::Mask(vec![0, 1]), true, 255),
            ],
        };
        let first = original.export(folder.path())?;
        let reopened = Segmentation::reopen(&first.join("layers.json"))?;
        let second = reopened.export(folder.path())?;
        let names = ["000_左.png", "001_右.png"];
        for (index, file) in names.into_iter().enumerate() {
            assert_eq!(
                open_image(&second.join(file))?.into_rgba8(),
                original.layer_image(index)
            );
        }
        assert_eq!(reopened.layers[0].name, "左");
        assert_eq!(reopened.layers[1].name, "右");
        let invalid = first.join("invalid.json");
        fs::write(
            &invalid,
            r#"{"model":"fixture","canvas":[2,1],"layers":[{"name":"外部","file":"../outside.png"}]}"#,
        )?;
        assert!(Segmentation::reopen(&invalid).is_err());
        Ok(())
    }

    #[test]
    fn ps_blend_modes_clipping_mask_and_hsv_recolor_work() -> Result<()> {
        let mut base = RgbaImage::from_pixel(4, 4, image::Rgba([0, 0, 0, 0]));
        base.put_pixel(1, 1, image::Rgba([200, 100, 50, 255]));
        let top = RgbaImage::from_pixel(4, 4, image::Rgba([128, 128, 255, 255]));
        let mut doc = Segmentation {
            image: RgbaImage::new(4, 4),
            foreground: None,
            model_name: "ps-test".into(),
            evidence: Evidence::new(),
            layers: vec![
                Layer::from_pixels("base".into(), LayerPixels::Rgba(base), true, 255),
                Layer::from_pixels("top".into(), LayerPixels::Rgba(top), true, 255),
            ],
        };
        // Clipping mask restricts top layer strictly to base alpha
        doc.layers[1].clipping_mask = true;
        doc.layers[1].blend_mode = BlendMode::Multiply;
        let comp = doc.composite();
        assert_eq!(comp.get_pixel(0, 0).0[3], 0, "outside base alpha must stay transparent");
        let p = comp.get_pixel(1, 1).0;
        assert_eq!(p[3], 255);
        assert!(p[0] < 110 && p[0] > 90, "200 * 128 / 255 ~= 100, got {}", p[0]);

        // HSV hue shift +120 turns red toward green
        doc.layers[0].hue_shift = 120.0;
        let shifted = doc.layer_image(0);
        let sp = shifted.get_pixel(1, 1).0;
        assert!(sp[1] > sp[0], "hue +120 should shift reddish pixel toward green: {:?}", sp);

        // Tight-cropped thumbnail returns exact target square
        let thumb = doc.layer_thumbnail(0, 32);
        assert_eq!(thumb.dimensions(), (32, 32));
        Ok(())
    }
}

#[cfg(test)]
#[path = "inference_evidence_tests.rs"]
mod evidence_tests;
