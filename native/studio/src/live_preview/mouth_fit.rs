//! Fit the hidden synthesized mouth to the source lip line and available chin.
//! Only textures from the active segmentation are measured. Geometry changes
//! are standard editable ParamMouthOpenY keyforms shared by all render paths.
use super::{CachedLayer, LivePreview, PartGroup, Segmentation, mesh_document::Keyforms};
use serde_json::{Value, json};

const KEYS: [f32; 8] = [0., 0.08, 0.18, 0.32, 0.50, 0.70, 0.85, 1.0];

fn bounds(layer: &CachedLayer, canvas: [f32; 2]) -> Result<[f64; 4], String> {
    let (w, h) = layer.crop_rgba.dimensions();
    let (mut left, mut top, mut right, mut bottom) = (w, h, 0, 0);
    for (x, y, pixel) in layer.crop_rgba.enumerate_pixels() {
        if pixel[3] >= 128 {
            left = left.min(x);
            top = top.min(y);
            right = right.max(x + 1);
            bottom = bottom.max(y + 1);
        }
    }
    if right <= left || bottom <= top {
        return Err(format!("图层 {} 缺少可测量的像素", layer._name));
    }
    let x = (layer.nx0 * canvas[0]).round() as f64;
    let y = (layer.ny0 * canvas[1]).round() as f64;
    Ok([
        left as f64 + x,
        top as f64 + y,
        right as f64 + x,
        bottom as f64 + y,
    ])
}

impl LivePreview {
    fn mouth_geometry(&self, seg: &Segmentation) -> Result<(usize, Keyforms), String> {
        let find = |name: &str| {
            let mut items = self
                .layers
                .iter()
                .enumerate()
                .filter(|(_, l)| l._name == name);
            let item = items
                .next()
                .ok_or_else(|| format!("缺少独立的 {name} 图层"))?;
            if items.next().is_some() {
                return Err(format!("存在多个 {name} 图层，请先确认命名"));
            }
            Ok(item)
        };
        let (_, face) = find("face")?;
        let (_, lip) = find("mouth")?;
        let (index, cavity) = find("mouth_cavity")?;
        let original = seg
            .layers
            .iter()
            .find(|l| l.id == cavity.id)
            .ok_or("缺少对应口腔图层")?;
        let info = &original.evidence;
        if cavity.visible
            || original.visible
            || cavity.group != PartGroup::MouthCavity
            || lip.group != PartGroup::Mouth
            || face.group != PartGroup::HeadBase
            || info.get("synthesized").and_then(Value::as_bool) != Some(true)
            || info.get("provenance").and_then(Value::as_str) != Some("synthesized")
            || info
                .get("completion_evidence_scope")
                .is_some_and(|v| v != "source_pixels")
        {
            return Err("仅支持原始的隐藏合成口腔，请检查图层及绑定".into());
        }
        if cavity.keyforms.is_some() || lip.keyforms.is_some() {
            return Err("现有口型已包含关键形态，已保留原编辑".into());
        }
        let canvas = [self.canvas_w, self.canvas_h];
        let [x0, y0, x1, y1] = bounds(lip, canvas)?;
        let [a, b, c, d] = bounds(cavity, canvas)?;
        let [fx, fy, rx, bottom] = bounds(face, canvas)?;
        let (fw, fh) = (rx - fx, bottom - fy);
        let center = (x0 + x1) * 0.5;
        let (width, height) = (c - a, d - b);
        if center <= fx
            || center >= rx
            || y0 <= fy
            || y1 >= bottom
            || ((a + c) * 0.5 - center).abs() > (x1 - x0) * 0.60
            || (y0 - b).abs() > fh * 0.12
        {
            return Err("口腔与嘴线或脸部范围不匹配，请手动检查".into());
        }
        let target_w = width.min(0.255 * fw).min(((x1 - x0) * 1.14).max(0.13 * fw));
        let target_h = (0.165 * fh).min(0.80 * target_w).min(0.64 * (bottom - y1));
        if target_w.min(target_h) < 2.0 {
            return Err("下巴或口腔可用范围过小".into());
        }
        let origin = [
            (cavity.nx0 * canvas[0]).round() as f64,
            (cavity.ny0 * canvas[1]).round() as f64,
        ];
        let size = [
            cavity.crop_rgba.width() as f64,
            cavity.crop_rgba.height() as f64,
        ];
        let mut frames = Vec::with_capacity(KEYS.len());
        for key in KEYS {
            let k = f64::from(key);
            let sx = (0.92 + 0.08 * k) * target_w / width;
            // The renderer already stretches the lower jaw; compensate once.
            // Retain row separation as opacity fades under a closed smile.
            let sy = (0.32 + 0.68 * k) * target_h / (height * (1.0 + 0.92 * k));
            let mut frame = Vec::with_capacity(cavity.vertices_uv.len());
            for &[x, y] in &cavity.vertices_uv {
                let px = origin[0] + size[0] * f64::from(x);
                let py = origin[1] + size[1] * f64::from(y);
                let tx = center + (px - (a + c) * 0.5) * sx;
                let ty = y0 + 0.4 * (y1 - y0) + (py - b) * sy;
                frame.push([
                    ((tx - origin[0]) / size[0]) as f32,
                    ((ty - origin[1]) / size[1]) as f32,
                ]);
            }
            if cavity
                .triangles
                .iter()
                .any(|t| super::tri_area2_uv(&frame, *t) <= 0.)
            {
                return Err("口型拟合会翻转网格，请检查原始口腔顶点".into());
            }
            frames.push(frame);
        }
        Ok((
            index,
            Keyforms {
                parameter: "ParamMouthOpenY".into(),
                keys: KEYS.to_vec(),
                frames,
            },
        ))
    }

    pub(super) fn fit_new_cavity(&mut self, seg: &Segmentation) {
        // Old documents do not have this tag. Reopening them must not silently
        // change the shape. A saved mesh, including a manual reset, wins.
        if self.native_document.is_none()
            && seg.layers.iter().any(|l| {
                l.name == "mouth_cavity"
                    && l.evidence.get("mouth_fit").and_then(Value::as_str) == Some("jaw_v1")
            })
            && let Ok((idx, forms)) = self.mouth_geometry(seg)
        {
            self.layers[idx].keyforms = Some(forms);
        }
    }

    pub fn fitted_mouth(&self, seg: &Segmentation) -> Result<(String, Value), String> {
        let (idx, forms) = self.mouth_geometry(seg)?;
        let l = &self.layers[idx];
        let frames: Vec<Vec<f64>> = forms
            .frames
            .iter()
            .map(|frame| {
                frame
                    .iter()
                    .flat_map(|v| {
                        [
                            (l.nx0 as f64 + (l.nx1 - l.nx0) as f64 * v[0] as f64)
                                * self.canvas_w as f64,
                            (l.ny0 as f64 + (l.ny1 - l.ny0) as f64 * v[1] as f64)
                                * self.canvas_h as f64,
                        ]
                    })
                    .collect()
            })
            .collect();
        Ok((
            l.id.clone(),
            json!({"axes":[[forms.parameter,forms.keys]],"vertices":frames,
            "opacities":vec![1.;KEYS.len()]}),
        ))
    }
}
