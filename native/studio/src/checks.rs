use image::RgbaImage;
use serde_json::Value;

#[derive(Debug, Clone, PartialEq)]
pub struct ImageReport {
    pub width: u32,
    pub height: u32,
    pub opaque_pixels: usize,
    pub soft_alpha_pixels: usize,
    pub edge_pixels: usize,
    pub verdict: String,
}

impl ImageReport {
    pub fn summary(&self) -> String {
        format!(
            "{} × {} · 非透明像素 {} · 半透明 {} · {}",
            self.width, self.height, self.opaque_pixels, self.soft_alpha_pixels, self.verdict
        )
    }
}

/// 与最新 Web 工作台同口径：尺寸、半透明像素、主体是否触边。
pub fn inspect_image(image: &RgbaImage) -> ImageReport {
    let (width, height) = image.dimensions();
    let mut count = 0usize;
    let mut soft = 0usize;
    let mut edge = 0usize;
    for y in 0..height {
        for x in 0..width {
            let alpha = image.get_pixel(x, y).0[3];
            if alpha == 0 {
                continue;
            }
            count += 1;
            if alpha < 255 {
                soft += 1;
            }
            if x == 0 || y == 0 || x + 1 == width || y + 1 == height {
                edge += 1;
            }
        }
    }
    let total = width as usize * height as usize;
    let verdict = if count == 0 {
        "全透明空图".to_owned()
    } else if count == total {
        "无全透明背景，请核对抠图".to_owned()
    } else if edge > 0 {
        format!("边缘触边 {edge} 像素，请核对裁切")
    } else {
        "主体未触边".to_owned()
    };
    ImageReport {
        width,
        height,
        opaque_pixels: count,
        soft_alpha_pixels: soft,
        edge_pixels: edge,
        verdict,
    }
}

#[derive(Debug, Clone, PartialEq)]
pub struct RigReport {
    pub meshes: usize,
    pub poses: usize,
    pub issues: Vec<String>,
}

impl RigReport {
    pub fn summary(&self) -> String {
        if self.issues.is_empty() {
            format!(
                "{} 个网格，{} 个形状，未发现异常面或空网格。",
                self.meshes, self.poses
            )
        } else {
            let preview = self
                .issues
                .iter()
                .take(10)
                .cloned()
                .collect::<Vec<_>>()
                .join("、");
            format!(
                "{} 个网格，{} 个形状，异常 {} 项：{preview}",
                self.meshes,
                self.poses,
                self.issues.len()
            )
        }
    }
}

fn triangle_area(vertices: &[Value], a: usize, b: usize, c: usize) -> Option<f64> {
    let ax = vertices.get(2 * a)?.as_f64()?;
    let ay = vertices.get(2 * a + 1)?.as_f64()?;
    let bx = vertices.get(2 * b)?.as_f64()?;
    let by = vertices.get(2 * b + 1)?.as_f64()?;
    let cx = vertices.get(2 * c)?.as_f64()?;
    let cy = vertices.get(2 * c + 1)?.as_f64()?;
    Some((bx - ax) * (cy - ay) - (cx - ax) * (by - ay))
}

fn invalid_triangles(base: &[Value], pose: &[Value], indices: &[Value]) -> usize {
    let mut bad = 0usize;
    for triangle in indices.chunks_exact(3) {
        let (Some(a), Some(b), Some(c)) = (
            triangle[0].as_u64().map(|value| value as usize),
            triangle[1].as_u64().map(|value| value as usize),
            triangle[2].as_u64().map(|value| value as usize),
        ) else {
            bad += 1;
            continue;
        };
        let (Some(rest), Some(current)) = (
            triangle_area(base, a, b, c),
            triangle_area(pose, a, b, c),
        ) else {
            bad += 1;
            continue;
        };
        if !(rest * current).is_finite() || rest * current <= 0.0 || current.abs() < 1e-7 {
            bad += 1;
        }
    }
    bad
}

/// 扫描绑定文档中的网格/关键形状：空网格、顶点缺失与翻转/退化三角形。
pub fn inspect_rig(document: &Value) -> RigReport {
    let Some(meshes) = document.get("meshes").and_then(Value::as_array) else {
        return RigReport {
            meshes: 0,
            poses: 0,
            issues: vec!["绑定文档缺少 meshes 数组".into()],
        };
    };
    let mut poses = 0usize;
    let mut issues = Vec::new();
    for mesh in meshes {
        let id = mesh.get("id").and_then(Value::as_str).unwrap_or("mesh");
        let Some(indices) = mesh.get("indices").and_then(Value::as_array) else {
            issues.push(format!("{id} / 空网格"));
            continue;
        };
        let base = mesh
            .get("vertices")
            .and_then(Value::as_array)
            .map(Vec::as_slice)
            .unwrap_or(&[]);
        if indices.is_empty() || indices.len() % 3 != 0 {
            issues.push(format!("{id} / 空网格或面数组长度无效"));
            continue;
        }
        let empty_mesh = base.len() < 2;
        let keyforms = mesh
            .get("keyforms")
            .and_then(|value| value.get("vertices"))
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_default();
        let mut check_pose = |shape: usize, vertices: &[Value]| {
            poses += 1;
            if empty_mesh {
                return;
            }
            let bad = invalid_triangles(base, vertices, indices);
            if bad > 0 {
                let label = if shape == 0 {
                    "基础".to_owned()
                } else {
                    format!("键 {shape}")
                };
                issues.push(format!("{id} / {label} · {bad} 异常面"));
            }
        };
        check_pose(0, base);
        for (index, vertices) in keyforms.iter().enumerate() {
            let pose = vertices.as_array().map(Vec::as_slice).unwrap_or(&[]);
            check_pose(index + 1, pose);
        }
    }
    RigReport {
        meshes: meshes.len(),
        poses,
        issues,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    #[test]
    fn image_check_matches_web_verdicts() {
        let empty = RgbaImage::from_pixel(2, 2, Rgba([0, 0, 0, 0]));
        assert_eq!(inspect_image(&empty).verdict, "全透明空图");

        let opaque = RgbaImage::from_pixel(2, 2, Rgba([10, 20, 30, 255]));
        assert_eq!(inspect_image(&opaque).verdict, "无全透明背景，请核对抠图");

        let mut touching = RgbaImage::new(3, 3);
        for x in 0..3 {
            touching.put_pixel(x, 0, Rgba([255, 0, 0, 200]));
        }
        let report = inspect_image(&touching);
        assert_eq!(report.opaque_pixels, 3);
        assert_eq!(report.soft_alpha_pixels, 3);
        assert_eq!(report.edge_pixels, 3);
        assert!(report.verdict.contains("边缘触边 3 像素"));

        let mut clean = RgbaImage::new(3, 3);
        clean.put_pixel(1, 1, Rgba([255, 0, 0, 255]));
        assert_eq!(inspect_image(&clean).verdict, "主体未触边");
    }

    #[test]
    fn rig_check_detects_flipped_degenerate_and_empty_meshes() {
        let doc = serde_json::json!({
            "meshes": [
                {"id":"good","vertices":[0,0,10,0,0,10],"indices":[0,1,2]},
                {"id":"flipped","vertices":[0,0,10,0,0,10],"indices":[0,1,2],
                 "keyforms":{"vertices":[[0,0,10,0,0,-10]]}},
                {"id":"empty","vertices":[],"indices":[]},
                {"id":"degenerate","vertices":[0,0,0,0,0,0],"indices":[0,1,2]}
            ]
        });
        let report = inspect_rig(&doc);
        assert_eq!(report.meshes, 4);
        assert!(report.issues.iter().any(|issue| issue.contains("flipped / 键 1")));
        assert!(report.issues.iter().any(|issue| issue.contains("empty / 空网格")));
        assert!(report.issues.iter().any(|issue| issue.contains("degenerate / 基础")));
    }

    #[test]
    fn rig_check_reports_clean_document() {
        let doc = serde_json::json!({
            "meshes": [{"id":"good","vertices":[0,0,10,0,0,10],"indices":[0,1,2]}]
        });
        let report = inspect_rig(&doc);
        assert!(report.issues.is_empty());
        assert!(report.summary().contains("未发现异常面"));
    }
}
