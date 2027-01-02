#![allow(dead_code)]

use std::{io::Read, path::Path, time::Duration};

use serde::Deserialize;
use serde_json::Value;

use crate::{api, inference::Segmentation, legacy_projects, production};

/// 与 Web 工作台兼容的 Go/Python 部件拆分方式。
pub const METHODS: [(&str, &str, &str); 6] = [
    ("semantic_auto", "智能拆分部件", "本地前景模型 + 人像解析 + 部件细分"),
    ("portrait_basic", "人像精拆 · 基础", "保留左右眼及四肢整体，快速核对轮廓"),
    ("portrait_standard", "人像精拆 · 标准", "拆分眼球、前后发和四肢关节"),
    ("portrait", "人像精拆 · 高精度", "细分瞳孔、高光、唇线、发束、衣领和袖口"),
    ("semantic", "自定义模型", "调用仓库登记的自定义分层模型"),
    ("kmeans", "颜色聚类", "快速无权重分层，适合纯色背景立绘"),
];

pub fn method_label(method: &str) -> &'static str {
    METHODS
        .iter()
        .find(|(id, _, _)| *id == method)
        .map_or("未知方式", |(_, label, _)| *label)
}

pub fn method_description(method: &str) -> &'static str {
    METHODS
        .iter()
        .find(|(id, _, _)| *id == method)
        .map_or("", |(_, _, description)| *description)
}

#[derive(Debug, Deserialize)]
struct SegmentResponse {
    #[serde(default)]
    layers_dir: String,
    #[serde(default)]
    manifest_url: Option<String>,
}

/// 上传本地立绘 → 调用 Go `/api/segment` → 下载图层并恢复原生画布。
/// 同时尽量读取 `layer_manifest.json` 作为图层依据展示。
pub fn segment_via_go(
    port: u16,
    image: &Path,
    method: &str,
) -> Result<(Segmentation, Option<Value>), String> {
    if !METHODS.iter().any(|(id, _, _)| *id == method) {
        return Err("未知的 AI 分层方式".into());
    }
    let uploaded_path = production::upload_source(port, image)?;
    let body = serde_json::json!({"image_path": uploaded_path, "method": method});
    let response = api::agent(Duration::from_secs(1800))
        .post(format!("http://127.0.0.1:{port}/api/segment"))
        .header("Content-Type", "application/json")
        .send(body.to_string())
        .map_err(|error| error.to_string())?;
    let data: SegmentResponse = api::decode_envelope(response)?;
    if data.layers_dir.is_empty() {
        return Err("分层服务未返回 layers_dir".into());
    }
    let client = api::agent(Duration::from_secs(300));
    let mut budget = 128 * 1024 * 1024;
    let segmentation = legacy_projects::import_layers(&client, port, &data.layers_dir, &mut budget)
        .map_err(|error| error.to_string())?;
    let evidence = data
        .manifest_url
        .as_deref()
        .and_then(|url| fetch_manifest(port, url).ok());
    Ok((segmentation, evidence))
}

fn fetch_manifest(port: u16, reference: &str) -> Result<Value, String> {
    if !reference.starts_with("/output/") {
        return Err("图层依据地址必须是本机产物路径".into());
    }
    let mut response = api::agent(Duration::from_secs(30))
        .get(format!("http://127.0.0.1:{port}{reference}"))
        .call()
        .map_err(|error| error.to_string())?;
    if !response.status().is_success() {
        return Err(format!("读取图层依据失败：HTTP {}", response.status()));
    }
    let mut bytes = Vec::new();
    response
        .body_mut()
        .as_reader()
        .take(4 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| error.to_string())?;
    if bytes.len() > 4 * 1024 * 1024 {
        return Err("图层依据超过 4 MiB 上限".into());
    }
    serde_json::from_slice(&bytes).map_err(|error| format!("图层依据 JSON 无效：{error}"))
}

/// Read persisted layer evidence after import, rename, edit or project reopen.
/// The current selected layer takes precedence over an older response manifest.
pub fn saved_evidence_summary(layer: &crate::inference::Layer, fallback: Option<&Value>) -> Vec<String> {
    if layer.evidence.is_empty() {
        return fallback.map(|manifest| evidence_summary(manifest, &layer.name)).unwrap_or_default();
    }
    let mut entry: serde_json::Map<String, Value> = layer.evidence.clone().into_iter().collect();
    entry.insert("id".into(), layer.id.clone().into());
    entry.insert("name".into(), layer.name.clone().into());
    let mut manifest = serde_json::Map::new();
    if let Some(geometry) = fallback.and_then(|m| m.get("geometry_quality")) {
        manifest.insert("geometry_quality".into(), geometry.clone());
    }
    manifest.insert("layers".into(), Value::Array(vec![Value::Object(entry)]));
    evidence_summary(&Value::Object(manifest), &layer.name)
}

/// 为选中图层提取可读的依据摘要（来源、支持度、补画方式与警告）。
pub fn evidence_summary(manifest: &Value, layer_name: &str) -> Vec<String> {
    let mut lines = Vec::new();
    let entry = manifest
        .get("layers")
        .and_then(Value::as_array)
        .and_then(|layers| {
            layers.iter().find(|entry| {
                entry.get("id").and_then(Value::as_str) == Some(layer_name)
                    || entry.get("name").and_then(Value::as_str) == Some(layer_name)
                    || entry.get("file").and_then(Value::as_str) == Some(&format!("{layer_name}.png"))
            })
        });
    let Some(entry) = entry else {
        lines.push(format!("{layer_name}：未在 layer_manifest.json 中找到对应记录"));
        return lines;
    };
    if let Some(status) = entry.get("status").and_then(Value::as_str) {
        lines.push(format!("状态：{status}"));
    }
    if let Some(source) = entry.get("provenance").and_then(Value::as_str) {
        lines.push(format!("来源：{source}"));
    }
    if let Some(support) = entry
        .get("segmentation_evidence")
        .and_then(|evidence| evidence.get("support_fraction"))
        .and_then(Value::as_f64)
    {
        lines.push(format!("大类支持：{:.0}%", support * 100.0));
    }
    if let Some(method) = entry.get("completion_method").and_then(Value::as_str) {
        let mut detail = format!("遮挡补画：{method}");
        if let Some(score) = entry
            .get("completion_content_score")
            .and_then(Value::as_f64)
        {
            detail.push_str(&format!(" · 内容 {score:.2}"));
        }
        lines.push(detail);
    }
    if let Some(masks) = entry.get("masks").and_then(Value::as_object) {
        let kinds: Vec<&str> = masks.keys().map(String::as_str).collect();
        if !kinds.is_empty() {
            lines.push(format!("依据蒙版：{}", kinds.join(" / ")));
        }
    }
    let mut warnings: Vec<String> = entry
        .get("split_warnings")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
        .filter_map(Value::as_str)
        .map(str::to_owned)
        .collect();
    if entry.get("review_required").and_then(Value::as_bool) == Some(true) {
        warnings.push("当前图层标记为需要人工复核".into());
    }
    if entry.get("completion_evidence_status").and_then(Value::as_str)
        .is_some_and(|status| matches!(status, "source_pixels_changed" | "derived" | "added")) {
        warnings.push("像素已修改，原始补画测量仅供历史参考".into());
    }
    warnings.extend(
        entry
            .get("completion_semantic_flags")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Value::as_str)
            .map(str::to_owned),
    );
    if let Some(reasons) = manifest
        .get("geometry_quality")
        .and_then(|quality| quality.get("reasons"))
        .and_then(Value::as_array)
    {
        for reason in reasons.iter().filter_map(Value::as_str) {
            if reason.contains(layer_name) {
                warnings.push(reason.to_owned());
            }
        }
    }
    if warnings.is_empty() {
        lines.push("需复核项：无记录（仍需人工核对边界）".into());
    } else {
        for warning in warnings {
            lines.push(format!("需复核：{warning}"));
        }
    }
    lines
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn persisted_evidence_survives_rename_reopen_and_duplicate_names() -> Result<(), Box<dyn std::error::Error>> {
        let input = tempfile::tempdir()?;
        let output = tempfile::tempdir()?;
        image::RgbaImage::from_pixel(8, 8, image::Rgba([45, 90, 160, 255]))
            .save(input.path().join("part.png"))?;
        let path = input.path().join("layers.json");
        std::fs::write(&path, serde_json::to_vec(&serde_json::json!({
            "model":"persisted evidence", "canvas":[8,8], "layers":[
                {"id":"stable-a","name":"first","file":"part.png",
                 "completion_method":"sd15_inpaint","review_required":true},
                {"id":"stable-b","name":"second","file":"part.png",
                 "completion_method":"lama_onnx","review_required":true,
                 "completion_evidence_status":"source_pixels_changed"}
            ]
        }))?)?;
        let mut document = Segmentation::reopen(&path)?;
        for layer in &mut document.layers { layer.name = "同名图层".into(); }
        let saved = document.export(output.path())?;
        let restored = Segmentation::reopen(&saved.join("layers.json"))?;
        let stale = serde_json::json!({"layers":[{"name":"同名图层","completion_method":"wrong_old_method"}],
            "geometry_quality":{"reasons":["同名图层 轮廓需复核"]}});
        let first = saved_evidence_summary(&restored.layers[0], None).join("\n");
        assert!(first.contains("sd15_inpaint") && first.contains("需要人工复核"));
        let second = saved_evidence_summary(&restored.layers[1], Some(&stale)).join("\n");
        assert!(second.contains("lama_onnx") && second.contains("历史参考"));
        assert!(second.contains("轮廓需复核"));
        assert!(!second.contains("wrong_old_method") && !second.contains("sd15_inpaint"));
        Ok(())
    }

    #[test]
    fn named_manifest_and_boolean_review_flags_are_displayed() {
        let manifest = serde_json::json!({"layers":[{"name":"hair","review_required":true}]});
        let text = evidence_summary(&manifest, "hair").join("\n");
        assert!(text.contains("需要人工复核") && !text.contains("无记录"));
    }

    #[test]
    fn methods_match_web_contract() {
        let ids: Vec<&str> = METHODS.iter().map(|(id, _, _)| *id).collect();
        assert_eq!(
            ids,
            vec![
                "semantic_auto",
                "portrait_basic",
                "portrait_standard",
                "portrait",
                "semantic",
                "kmeans"
            ]
        );
        assert_eq!(method_label("portrait"), "人像精拆 · 高精度");
        assert_eq!(method_label("unknown"), "未知方式");
    }

    #[test]
    fn evidence_summary_extracts_layer_facts() {
        let manifest = serde_json::json!({
            "layers": [{
                "id": "hair_front",
                "file": "hair_front.png",
                "status": "manual_required",
                "provenance": "source",
                "segmentation_evidence": {"support_fraction": 0.875},
                "completion_method": "lama_onnx",
                "completion_content_score": 0.91,
                "masks": {"source": "masks/hair_front.source.png"},
                "split_warnings": ["发梢边界需复核"],
                "completion_semantic_flags": ["补画与肤色不一致"]
            }],
            "geometry_quality": {"reasons": ["hair_front 轮廓触边"]}
        });
        let lines = evidence_summary(&manifest, "hair_front");
        assert!(lines.iter().any(|line| line.contains("manual_required")));
        assert!(lines.iter().any(|line| line.contains("88%")));
        assert!(lines.iter().any(|line| line.contains("lama_onnx")));
        assert!(lines.iter().any(|line| line.contains("蒙版")));
        assert!(lines.iter().any(|line| line.contains("发梢边界需复核")));
        assert!(lines.iter().any(|line| line.contains("轮廓触边")));
        assert_eq!(evidence_summary(&manifest, "missing")[0].contains("未在"), true);
    }
}
