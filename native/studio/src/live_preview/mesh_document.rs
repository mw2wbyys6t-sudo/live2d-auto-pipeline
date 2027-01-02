//! Persistent native meshes use canvas-pixel positions and canvas-normalized
//! texture UVs. Editing geometry therefore leaves the texture attached.
use super::*;
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Clone)]
pub(super) struct Keyforms {
    pub(super) parameter: String,
    pub(super) keys: Vec<f32>,
    pub(super) frames: Vec<Vec<[f32; 2]>>,
}

fn named(p: &RigParams, id: &str) -> Option<f32> {
    Some(match id {
        "ParamAngleX" => p.angle_x, "ParamAngleY" => p.angle_y, "ParamAngleZ" => p.angle_z,
        "ParamBodyAngleX" => p.body_angle_x, "ParamBodyAngleY" => p.body_angle_y,
        "ParamBodyAngleZ" => p.body_angle_z, "ParamBreath" => p.breath,
        "ParamEyeLOpen" => p.eye_l_open, "ParamEyeROpen" => p.eye_r_open,
        "ParamEyeLSmile" => p.eye_l_smile, "ParamEyeRSmile" => p.eye_r_smile,
        "ParamEyeBallX" => p.eyeball_x, "ParamEyeBallY" => p.eyeball_y,
        "ParamBrowLY" => p.brow_l_y, "ParamBrowRY" => p.brow_r_y,
        "ParamBrowLAngle" => p.brow_l_angle, "ParamBrowRAngle" => p.brow_r_angle,
        "ParamCheek" => p.cheek_blush, "ParamCheekPuff" => p.cheek_puff,
        "ParamMouthOpenY" => p.mouth_open, "ParamMouthForm" => p.mouth_form,
        "ParamArmLA" => p.arm_l_angle, "ParamArmRA" => p.arm_r_angle,
        "ParamArmLB" => p.forearm_l_angle, "ParamArmRB" => p.forearm_r_angle,
        "ParamLegLA" => p.thigh_l_angle, "ParamLegRA" => p.thigh_r_angle,
        "ParamLegLB" => p.calf_l_angle, "ParamLegRB" => p.calf_r_angle,
        "ParamMoveX" => p.move_x, "ParamMoveY" => p.move_y,
        _ => return None,
    })
}

fn pairs(value: &Value, limit: f32) -> Result<Vec<[f32; 2]>, String> {
    let a = value.as_array().ok_or("网格坐标不是数组")?;
    if a.len() < 6 || a.len() > 65_534 || a.len() % 2 != 0 {
        return Err("网格顶点数量无效".into());
    }
    let nums = a.iter().map(|v| v.as_f64().map(|v| v as f32)
        .filter(|v| v.is_finite() && v.abs() <= limit)
        .ok_or_else(|| "网格坐标超出范围".to_owned())).collect::<Result<Vec<_>, _>>()?;
    Ok(nums.chunks_exact(2).map(|p| [p[0], p[1]]).collect())
}

// Keep canvas coordinates in f64 until converting back into the f32 local
// mesh. An intermediate canvas-pixel f32 loses bits at large resolutions.
fn precise_pairs(value:&Value) -> Vec<[f64;2]> {
    value.as_array().unwrap().chunks_exact(2)
        .map(|v| [v[0].as_f64().unwrap(),v[1].as_f64().unwrap()]).collect()
}

fn triangles(mesh: &Value, vertices: &[[f32; 2]]) -> Result<Vec<[usize; 3]>, String> {
    let a = mesh["indices"].as_array().ok_or("网格缺少三角形")?;
    if a.is_empty() || a.len() % 3 != 0 || a.len() > 600_000 {
        return Err("三角形数量无效".into());
    }
    let ids = a.iter().map(|v| v.as_u64().filter(|n| *n < vertices.len() as u64)
        .map(|n| n as usize).ok_or_else(|| "网格索引越界".to_owned()))
        .collect::<Result<Vec<_>,_>>()?;
    let mut out = Vec::new();
    for t in ids.chunks_exact(3) {
        let [a,b,c] = [vertices[t[0]],vertices[t[1]],vertices[t[2]]];
        if (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]) <= 1e-8 {
            return Err("网格包含翻转或退化三角形".into());
        }
        out.push([t[0],t[1],t[2]]);
    }
    Ok(out)
}

fn binding(mesh: &Value) -> Result<Option<PartGroup>, String> {
    let Some(value) = mesh.get("binding") else { return Ok(None); };
    let name = value.as_str().filter(|name| name.len() <= 32).ok_or("网格绑定名称无效")?;
    serde_json::from_value(json!(name)).map(Some).map_err(|_| "网格绑定尚未受支持".into())
}

pub fn validate(doc: &Value) -> Result<(), String> {
    if doc["format"].as_str() != Some("pygmalion-native-mesh") || doc["version"] != 1 {
        return Err("本地网格文档版本无效".into());
    }
    let w = doc["canvas"]["width"].as_f64().ok_or("缺少画布宽度")?;
    let h = doc["canvas"]["height"].as_f64().ok_or("缺少画布高度")?;
    if !(1.0..=16384.0).contains(&w) || !(1.0..=16384.0).contains(&h) {
        return Err("网格画布尺寸无效".into());
    }
    let meshes = doc["meshes"].as_array().ok_or("缺少网格列表")?;
    if meshes.len() > 4096 { return Err("网格数量超限".into()); }
    let mut ids = BTreeSet::new();
    let mut total = 0;
    for m in meshes {
        binding(m)?;
        let id = m["id"].as_str().filter(|s| !s.is_empty() && s.len() <= 200).ok_or("网格 ID 无效")?;
        if !ids.insert(id) { return Err("网格 ID 重复".into()); }
        let vs = pairs(&m["vertices"], 65536.0)?;
        let uv = pairs(&m["uvs"], 16.0)?;
        if uv.len() != vs.len() { return Err("UV 与顶点数量不一致".into()); }
        triangles(m, &vs)?;
        total += vs.len();
        if total > 1_000_000 { return Err("总顶点数超限".into()); }
        let k = &m["keyforms"];
        if !k.is_null() {
            let axes = k["axes"].as_array().filter(|a| a.len() == 1).ok_or("本地网格仅支持单轴关键形状")?;
            let param = axes[0][0].as_str().filter(|s| named(&RigParams::default(),s).is_some()).ok_or("关键形状参数尚未受支持")?;
            let _ = param;
            let keys = axes[0][1].as_array().filter(|a| !a.is_empty() && a.len() <= 64).ok_or("关键形状键值无效")?;
            let frames = k["vertices"].as_array().filter(|a| a.len() == keys.len()).ok_or("关键形状数量无效")?;
            let mut prev = f64::NEG_INFINITY;
            for (key, frame) in keys.iter().zip(frames) {
                let key = key.as_f64().filter(|v| v.is_finite() && v.abs() <= 1000.0 && *v > prev).ok_or("关键形状键值必须递增")?;
                prev = key;
                let frame = pairs(frame,65536.0)?;
                if frame.len() != vs.len() { return Err("关键形状顶点数不一致".into()); }
                triangles(m, &frame)?;
            }
            if let Some(opacities) = k["opacities"].as_array()
                && opacities.iter().any(|v| v.as_f64() != Some(1.0)) {
                return Err("本地关键形状透明度暂不支持，请使用图层透明度".into());
            }
        }
    }
    Ok(())
}

impl CachedLayer {
    pub(super) fn positions(&self, p: &RigParams) -> Vec<[f32; 2]> {
        let Some(k) = &self.keyforms else { return self.vertices_uv.clone(); };
        let x = named(p, &k.parameter).unwrap_or(0.0);
        let upper = k.keys.partition_point(|v| *v < x);
        if upper == 0 { return k.frames[0].clone(); }
        if upper == k.keys.len() { return k.frames[upper-1].clone(); }
        let t = ((x-k.keys[upper-1])/(k.keys[upper]-k.keys[upper-1])).clamp(0.0,1.0);
        k.frames[upper-1].iter().zip(&k.frames[upper])
            .map(|(a,b)| [a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t]).collect()
    }
}

impl LivePreview {
    pub fn validate_native_document(doc: &Value) -> Result<(),String> { validate(doc) }
    pub fn native_document_is(&self,doc:&Value) -> bool { self.native_document.as_ref() == Some(doc) }
    pub fn native_layer_ids(&self) -> Vec<&str> { self.layers.iter().map(|l| l.id.as_str()).collect() }
    pub fn native_mesh_document(&self) -> Value {
        let meshes:Vec<_> = self.layers.iter().map(|l| {
            let to_canvas = |v:&[f32;2]| [(l.nx0 as f64+(l.nx1-l.nx0) as f64*v[0] as f64)*self.canvas_w as f64,
                (l.ny0 as f64+(l.ny1-l.ny0) as f64*v[1] as f64)*self.canvas_h as f64];
            let vertices:Vec<_> = l.vertices_uv.iter().flat_map(to_canvas).collect();
            let uvs:Vec<_> = l.texture_uv.iter().flat_map(|v| [l.nx0 as f64+(l.nx1-l.nx0) as f64*v[0] as f64, l.ny0 as f64+(l.ny1-l.ny0) as f64*v[1] as f64]).collect();
            let indices:Vec<_> = l.triangles.iter().flatten().copied().collect();
            let keyforms = l.keyforms.as_ref().map(|k| {
                let frames:Vec<Vec<_>> = k.frames.iter().map(|f| f.iter().flat_map(to_canvas).collect()).collect();
                json!({"axes":[[k.parameter,k.keys]],"vertices":frames,"opacities":vec![1.0;k.keys.len()]})
            });
            json!({"id":l.id,"name":l._name,"vertices":vertices,"uvs":uvs,"indices":indices,
                "keyforms":keyforms,"binding":format!("{:?}",l.group),"opacity":1.0})
        }).collect();
        json!({"format":"pygmalion-native-mesh","version":1,
            "canvas":{"width":self.canvas_w,"height":self.canvas_h},"meshes":meshes,
            "parameters":[
                {"id":"ParamAngleX","min":-30,"max":30,"default":0},
                {"id":"ParamAngleY","min":-30,"max":30,"default":0},
                {"id":"ParamAngleZ","min":-30,"max":30,"default":0},
                {"id":"ParamEyeLOpen","min":0,"max":1,"default":1},
                {"id":"ParamEyeROpen","min":0,"max":1,"default":1},
                {"id":"ParamMouthOpenY","min":0,"max":1,"default":0},
                {"id":"ParamArmLA","min":-135,"max":135,"default":0},
                {"id":"ParamArmRA","min":-135,"max":135,"default":0},
                {"id":"ParamLegLA","min":-90,"max":90,"default":0},
                {"id":"ParamLegRA","min":-90,"max":90,"default":0}
            ],"deformers":[]})
    }

    pub fn install_native_mesh_document(&mut self, doc: Value) -> Result<(),String> {
        validate(&doc)?;
        if self.has_layers() {
            if doc["canvas"]["width"].as_f64() != Some(self.canvas_w as f64)
                || doc["canvas"]["height"].as_f64() != Some(self.canvas_h as f64) {
                return Err("网格文档与当前画布尺寸不同".into());
            }
            let ids:BTreeSet<_> = self.layers.iter().map(|l| l.id.as_str()).collect();
            if doc["meshes"].as_array().unwrap().iter().any(|m| !ids.contains(m["id"].as_str().unwrap())) {
                return Err("网格与当前图层 ID 不匹配".into());
            }
        }
        self.native_document = Some(doc);
        self.reapply_native_meshes();
        Ok(())
    }

    pub fn clear_native_meshes(&mut self) { self.native_document = None; self.invalidate(); }

    pub(super) fn reapply_native_meshes(&mut self) {
        let Some(doc) = &self.native_document else { return; };
        if doc["canvas"]["width"].as_f64() != Some(self.canvas_w as f64)
            || doc["canvas"]["height"].as_f64() != Some(self.canvas_h as f64) { return; }
        let mut binding_changed = false;
        for l in &mut self.layers {
            let previous_group = l.group;
            l.group = l.base_group;
            let Some(m) = doc["meshes"].as_array().and_then(|a| a.iter().find(|m| m["id"].as_str() == Some(l.id.as_str()))) else {
                binding_changed |= l.group != previous_group;
                continue;
            };
            l.group = binding(m).unwrap().unwrap_or(l.base_group);
            binding_changed |= l.group != previous_group;
            let local = |v:[f64;2]| [((v[0]/self.canvas_w as f64-l.nx0 as f64)/(l.nx1-l.nx0) as f64) as f32,
                ((v[1]/self.canvas_h as f64-l.ny0 as f64)/(l.ny1-l.ny0) as f64) as f32];
            // The document was validated atomically before being installed.
            l.vertices_uv = precise_pairs(&m["vertices"]).into_iter().map(local).collect();
            l.triangles = triangles(m, &pairs(&m["vertices"],65536.0).unwrap()).unwrap();
            l.texture_uv = precise_pairs(&m["uvs"]).into_iter()
                .map(|v| [((v[0]-l.nx0 as f64)/(l.nx1-l.nx0) as f64) as f32,((v[1]-l.ny0 as f64)/(l.ny1-l.ny0) as f64) as f32]).collect();
            l.keyforms = m["keyforms"]["axes"].as_array().map(|a| Keyforms {
                parameter:a[0][0].as_str().unwrap().to_owned(),
                keys:a[0][1].as_array().unwrap().iter().map(|v| v.as_f64().unwrap() as f32).collect(),
                frames:m["keyforms"]["vertices"].as_array().unwrap().iter()
                    .map(|f| precise_pairs(f).into_iter().map(local).collect()).collect(),
            });
        }
        if binding_changed {
            self.metrics = self.pre_bind_metrics;
            self.metrics.bind_limbs(&self.layers);
            self.bind_pose_fit();
        }
    }

    pub fn native_mesh_texture(&self, id:&str) -> Option<(egui::TextureId,Vec<[f32;2]>)> {
        let l = self.layers.iter().find(|l| l.id == id)?;
        Some((l.texture.as_ref()?.id(),l.texture_uv.clone()))
    }
}
