use std::collections::HashSet;

use crate::inference::Segmentation;

/// Mirrors `core/segment_engine/layers52.py` IDs 0..=51 (back-to-front draw order).
#[derive(Clone, Copy, Debug)]
pub struct SlotSpec {
    pub id: u8,
    pub name_cn: &'static str,
    pub name_en: &'static str,
    pub group: &'static str,
    pub draw_order: u16,
    pub bindable: bool,
    pub is_hidden_part: bool,
    pub warp_grid: &'static str,
    pub parent_deformer: &'static str,
}

const fn s(
    id: u8,
    name_cn: &'static str,
    name_en: &'static str,
    group: &'static str,
    draw_order: u16,
    bindable: bool,
    is_hidden_part: bool,
    warp_grid: &'static str,
    parent_deformer: &'static str,
) -> SlotSpec {
    SlotSpec {
        id,
        name_cn,
        name_en,
        group,
        draw_order,
        bindable,
        is_hidden_part,
        warp_grid,
        parent_deformer,
    }
}

pub const SLOTS_52: [SlotSpec; 52] = [
    s(0, "背景", "Background", "bg", 0, false, false, "2x2", "Root"),
    s(1, "头发_后", "Hair_Back", "hair_back", 10, true, true, "3x3", "HeadRig"),
    s(2, "头发_阴影_后", "Hair_Shadow_Back", "hair_back", 11, false, true, "2x2", "HeadRig"),
    s(3, "头发_后_左", "Hair_Back_Left", "hair_back", 12, true, true, "2x3", "HeadRig"),
    s(4, "头发_后_右", "Hair_Back_Right", "hair_back", 13, true, true, "2x3", "HeadRig"),
    s(5, "脖子", "Neck", "body", 20, true, true, "2x2", "NeckBand"),
    s(6, "胸腔", "Chest", "body", 21, true, false, "3x3", "BodyRig"),
    s(7, "腰臀", "Waist_Hips", "body", 22, true, false, "3x3", "BodyRig"),
    s(8, "大腿_左", "Thigh_Left", "legs", 30, true, true, "2x3", "LegRotation_L"),
    s(9, "大腿_右", "Thigh_Right", "legs", 31, true, true, "2x3", "LegRotation_R"),
    s(10, "小腿_左", "Calf_Left", "legs", 32, true, false, "2x3", "LegLowerRotation_L"),
    s(11, "小腿_右", "Calf_Right", "legs", 33, true, false, "2x3", "LegLowerRotation_R"),
    s(12, "脚_左", "Foot_Left", "legs", 34, false, false, "2x2", "LegLowerRotation_L"),
    s(13, "脚_右", "Foot_Right", "legs", 35, false, false, "2x2", "LegLowerRotation_R"),
    s(14, "上臂_后_左", "UpperArm_Back_Left", "arms_back", 40, true, true, "2x3", "ArmRotation_L"),
    s(15, "上臂_后_右", "UpperArm_Back_Right", "arms_back", 41, true, true, "2x3", "ArmRotation_R"),
    s(16, "前臂_后_左", "Forearm_Back_Left", "arms_back", 42, true, false, "2x3", "ForearmRotation_L"),
    s(17, "前臂_后_右", "Forearm_Back_Right", "arms_back", 43, true, false, "2x3", "ForearmRotation_R"),
    s(18, "手_后_左", "Hand_Back_Left", "arms_back", 44, true, false, "2x2", "ForearmRotation_L"),
    s(19, "手_后_右", "Hand_Back_Right", "arms_back", 45, true, false, "2x2", "ForearmRotation_R"),
    s(20, "衣服_内层", "Clothes_Inner", "clothes", 50, true, true, "3x3", "BodyRig"),
    s(21, "衣服_外层", "Clothes_Outer", "clothes", 51, true, false, "3x3", "BodyRig"),
    s(22, "配饰", "Accessories", "clothes", 52, false, false, "2x2", "BodyRig"),
    s(23, "脸_基础", "Face_Base", "face", 60, true, false, "3x3", "HeadRig"),
    s(24, "脸_腮红", "Face_Blush", "face", 61, false, false, "2x2", "HeadRig"),
    s(25, "耳朵_左", "Ear_Left", "ears", 65, true, true, "2x2", "HeadRig"),
    s(26, "耳朵_右", "Ear_Right", "ears", 66, true, true, "2x2", "HeadRig"),
    s(27, "鼻子", "Nose", "nose", 70, false, false, "2x2", "HeadRig"),
    s(28, "口腔", "Mouth_Cavity", "mouth", 75, true, true, "2x2", "MouthRig"),
    s(29, "舌头", "Mouth_Tongue", "mouth", 76, false, true, "2x2", "MouthRig"),
    s(30, "牙齿", "Mouth_Teeth", "mouth", 77, false, true, "2x2", "MouthRig"),
    s(31, "下唇", "Mouth_LowerLip", "mouth", 78, true, false, "3x2", "MouthRig"),
    s(32, "上唇", "Mouth_UpperLip", "mouth", 79, true, false, "3x2", "MouthRig"),
    s(33, "眼白_右", "EyeWhite_Right", "eyes", 85, true, false, "2x2", "Eye_R"),
    s(34, "眼白_左", "EyeWhite_Left", "eyes", 86, true, false, "2x2", "Eye_L"),
    s(35, "虹膜_右", "Iris_Right", "eyes", 87, true, false, "2x2", "Eyeball_R"),
    s(36, "虹膜_左", "Iris_Left", "eyes", 88, true, false, "2x2", "Eyeball_L"),
    s(37, "瞳孔_右", "Pupil_Right", "eyes", 89, false, false, "2x2", "Eyeball_R"),
    s(38, "瞳孔_左", "Pupil_Left", "eyes", 90, false, false, "2x2", "Eyeball_L"),
    s(39, "高光_右", "Highlight_Right", "eyes", 91, false, false, "2x2", "Eyeball_R"),
    s(40, "高光_左", "Highlight_Left", "eyes", 92, false, false, "2x2", "Eyeball_L"),
    s(41, "睫毛_上_右", "Lash_Upper_Right", "eyelashes", 95, true, false, "3x2", "Eye_R"),
    s(42, "睫毛_上_左", "Lash_Upper_Left", "eyelashes", 96, true, false, "3x2", "Eye_L"),
    s(43, "睫毛_下_右", "Lash_Lower_Right", "eyelashes", 97, false, false, "3x2", "Eye_R"),
    s(44, "睫毛_下_左", "Lash_Lower_Left", "eyelashes", 98, false, false, "3x2", "Eye_L"),
    s(45, "眉毛_右", "Eyebrow_Right", "eyebrows", 100, true, false, "3x2", "HeadRig"),
    s(46, "眉毛_左", "Eyebrow_Left", "eyebrows", 101, true, false, "3x2", "HeadRig"),
    s(47, "侧发_右", "SideHair_Right", "hair_front", 110, true, false, "2x3", "HeadRig"),
    s(48, "侧发_左", "SideHair_Left", "hair_front", 111, true, false, "2x3", "HeadRig"),
    s(49, "刘海", "Bangs", "hair_front", 112, true, false, "3x2", "HeadRig"),
    s(50, "呆毛", "Ahoge", "hair_front", 113, false, false, "2x3", "HeadRig"),
    s(51, "头发_高光_前", "Hair_Highlight_Front", "hair_front", 114, false, false, "3x2", "HeadRig"),
];

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct LayerIrLayer {
    pub layer_id: String,
    pub name: String,
    pub slot_id: Option<u8>,
    pub group: String,
    pub bindable: bool,
    pub draw_order: u16,
    pub visible: bool,
    pub opacity: f32,
    pub is_hidden_part: bool,
    pub amodal_status: String,
    pub confidence: f32,
    pub bleed_px: u8,
    pub bounds: [u32; 4],
    pub pixel_checksum_fnv64: String,
}

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct LayerIrDocument {
    pub schema_version: u32,
    pub canvas_width: u32,
    pub canvas_height: u32,
    pub source_note: String,
    pub layers: Vec<LayerIrLayer>,
}

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct RigManifestLayer {
    pub layer_id: String,
    pub name: String,
    pub slot_id: Option<u8>,
    pub parent_deformer: String,
    pub warp_grid: String,
    pub draw_order: u16,
    pub hidden_switch: bool,
}

#[derive(Clone, Debug, serde::Deserialize, serde::Serialize)]
pub struct RigManifest {
    pub schema_version: u32,
    pub export_mode: String,
    pub cubism_api_note: String,
    pub angle_9_directions: Vec<String>,
    pub physics_chains: Vec<String>,
    pub expression_params: Vec<String>,
    pub layers: Vec<RigManifestLayer>,
}

/// Display generated part names without mutating the identifiers used for binding.
pub(crate) fn part_title(name: &str) -> String {
    let (base, index) = name.rsplit_once("_part_")
        .filter(|(_,n)| !n.is_empty() && n.bytes().all(|b|b.is_ascii_digit()))
        .unwrap_or((name, ""));
    let low = base.to_ascii_lowercase();
    let (stem, side) = match low.rsplit_once('_') {
        Some((stem, "l" | "left")) => (stem, "左"),
        Some((stem, "r" | "right")) => (stem, "右"),
        _ => (low.as_str(), ""),
    };
    let noun = match stem {
        "hair_front"=>"刘海", "hair_back"=>"后发", "hair_side"=>"侧发",
        "neck"=>"颈部", "neck_shadow"=>"颈部阴影", "collar"=>"衣领",
        "face"=>"脸部", "face_shadow"=>"脸部阴影", "cheek"=>"腮红",
        "eye_pupil"=>"瞳孔", "eye_highlight"=>"眼睛高光", "irides"|"iris"=>"虹膜",
        "eyewhite"=>"眼白", "eyelid"=>"眼睑", "tear"=>"泪光", "eyebrow"=>"眉毛",
        "mouth"=>"嘴唇", "mouth_cavity"=>"口腔", "clothes_top"=>"上衣",
        "held_item"=>"手持物", "folded_hand"=>"弯曲的手", "tucked_sleeve"=>"收拢的衣袖",
        "neckwear"=>"领饰","clothes_inner"=>"内衫","clothes_outer"=>"外套","scarf_drape"=>"围巾垂片",
        "eyelash_upper"=>"上睫毛","eyelash_lower"=>"下睫毛","eyes"=>"眼睛","nose"=>"鼻子",
        "waistband"=>"腰带", "clothes_bottom"=>"下装", "accessories"=>"配饰",
        "skirt_inner"=>"内裙", "skirt_hem"=>"裙边", "arm_upper"=>"上臂",
        "arm_lower"=>"前臂", "arm"=>"手臂", "hand"=>"手", "cuff"=>"袖口",
        "leg"=>"腿", "thigh"=>"大腿", "calf"=>"小腿", "boot"=>"靴子",
        "sock"=>"袜子", "boot_cuff"=>"靴口", _=>return name.to_string(),
    };
    if index.is_empty(){format!("{side}{noun}")} else {format!("{side}{noun} · {index}")}
}

#[test]
fn user_layer_names_stay_intact() {
    assert_eq!(part_title("boot_cuff_L_part_03"),"左靴口 · 03");
    assert_eq!(part_title("hair_back_right"),"右后发");
    assert_eq!(part_title("自定义 hair_L"),"自定义 hair_L");
}

pub fn match_slot(name: &str) -> Option<&'static SlotSpec> {
    let low = name.to_lowercase();
    let base = low.split("_part_").next().unwrap_or(&low);
    let alias = match base {
        "thigh_l"=>8,"thigh_r"=>9,"calf_l"|"sock_l"=>10,"calf_r"|"sock_r"=>11,
        "boot_l"|"boot_cuff_l"=>12,"boot_r"|"boot_cuff_r"=>13,
        "arm_lower_l"|"cuff_l"=>16, "arm_lower_r"|"cuff_r"=>17,
        "hand_l"=>18,"hand_r"=>19,"eye_pupil_l"=>38,"eye_pupil_r"=>37,
        "eye_highlight_l"=>40,"eye_highlight_r"=>39,
        "eyebrow_l"=>46,"eyebrow_r"=>45,"hair_side_l"=>48,"hair_side_r"=>47,
        _=>usize::MAX,
    };
    if let Some(spec) = SLOTS_52.get(alias) {return Some(spec);}
    if let Some(exact) = SLOTS_52.iter().find(|spec| {
        low == spec.name_cn.to_lowercase() || low == spec.name_en.to_lowercase()
    }) {
        return Some(exact);
    }
    SLOTS_52
        .iter()
        .filter_map(|spec| {
            let cn = spec.name_cn.to_lowercase();
            let en = spec.name_en.to_lowercase();
            let mut score = 0_usize;
            if low.contains(&en) {
                score = score.max(en.len());
            }
            if low.contains(&cn) {
                score = score.max(cn.len());
            }
            (score > 0).then_some((score, spec))
        })
        .max_by_key(|(score, _)| *score)
        .map(|(_, spec)| spec)
        .or_else(|| {
        // Common shorthand aliases produced by segment_engine
        let id = if low.contains("hair_back") || low.contains("后发") {
            1
        } else if low.contains("hair_front") || low.contains("前发") || low.contains("bangs") {
            49
        } else if low.contains("face") || low.contains("脸") {
            23
        } else if low.contains("neck") || low.contains("脖") {
            5
        } else if low.contains("collar") || low.contains("上衣") || low.contains("clothes_top") {
            21
        } else if low.contains("clothes_bottom") || low.contains("skirt") {
            7
        } else if low.contains("mouth") || low.contains("嘴") {
            28
        } else if low.contains("cheek") || low.contains("腮红") {
            24
        } else if low.contains("eyewhite_left") {
            34
        } else if low.contains("eyewhite_right") {
            33
        } else if low.contains("irides_left") || low.contains("iris_left") {
            36
        } else if low.contains("irides_right") || low.contains("iris_right") {
            35
        } else if low.contains("arm_upper_l") {
            14
        } else if low.contains("arm_upper_r") {
            15
        } else {
            return None;
        };
        SLOTS_52.get(id)
    })
}

#[cfg(test)]
fn fnv1a_64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for &b in bytes {
        hash ^= u64::from(b);
        hash = hash.wrapping_mul(0x0100_0000_01b3);
    }
    hash
}

// An empty RGBA span only multiplies the running FNV checksum by
// prime^bytes modulo 2^64. Skip the unloaded transparent margins while
// preserving the exact checksum of the previous full-size buffer.
fn canvas_checksum(img: &image::RgbaImage, [x,y]: [u32;2], [w,h]: [u32;2]) -> u64 {
    const PRIME: u64 = 0x0100_0000_01b3;
    let mut hash=0xcbf2_9ce4_8422_2325_u64;
    if img.width()==0 || img.height()==0 {return hash.wrapping_mul(PRIME.wrapping_pow(w*h*4));}
    let before=(y*w+x)*4;
    let gap=(w-img.width())*4;
    let after=((h-y-img.height())*w+(w-x-img.width()))*4;
    hash=hash.wrapping_mul(PRIME.wrapping_pow(before));
    let skip=PRIME.wrapping_pow(gap);
    for (idx,row) in img.as_raw().chunks_exact(img.width() as usize*4).enumerate() {
        if idx!=0 {hash=hash.wrapping_mul(skip);}
        for &byte in row {hash=(hash ^ u64::from(byte)).wrapping_mul(PRIME);}
    }
    hash.wrapping_mul(PRIME.wrapping_pow(after))
}

#[test]
fn tile_metadata_preserves_document_checksum() {
    let src=image::RgbaImage::from_fn(17,13,|x,y|image::Rgba([x as u8,y as u8,125,if y==2{0}else{123}]));
    for (x,y) in [(0,0),(18,1),(43,37),(11,37)] {
        let mut full=image::RgbaImage::new(60,50);
        image::imageops::replace(&mut full,&src,x.into(),y.into());
        assert_eq!(canvas_checksum(&src,[x,y],[60,50]),fnv1a_64(full.as_raw()));
    }
    assert_eq!(canvas_checksum(&src,[0;2],[17,13]),fnv1a_64(src.as_raw()));
}

fn alpha_bounds(img: &image::RgbaImage) -> [u32; 4] {
    let (width, height) = img.dimensions();
    let raw = img.as_raw();
    let (mut min_x, mut min_y, mut max_x, mut max_y) = (width, height, 0_u32, 0_u32);
    let mut any = false;
    for y in 0..height {
        let row = (y as usize) * (width as usize) * 4;
        for x in 0..width {
            let a = raw.get(row + (x as usize) * 4 + 3).copied().unwrap_or(0);
            if a > 0 {
                any = true;
                min_x = min_x.min(x);
                min_y = min_y.min(y);
                max_x = max_x.max(x);
                max_y = max_y.max(y);
            }
        }
    }
    if any {
        [min_x, min_y, max_x.saturating_sub(min_x) + 1, max_y.saturating_sub(min_y) + 1]
    } else {
        [0, 0, 0, 0]
    }
}

pub fn build_layer_ir(seg: &Segmentation) -> LayerIrDocument {
    let (canvas_width, canvas_height) = seg.image.dimensions();
    let layers = seg
        .layers
        .iter()
        .enumerate()
        .map(|(idx, layer)| {
            let slot = match_slot(&layer.name);
            let is_hidden_part = slot.is_some_and(|s| s.is_hidden_part);
            let (at,rgba) = seg.layer_region(idx);
            let mut bounds=alpha_bounds(&rgba);
            if bounds[2]!=0 && bounds[3]!=0 {bounds[0]+=at[0]; bounds[1]+=at[1];}
            LayerIrLayer {
                layer_id: layer.id.clone(),
                name: layer.name.clone(),
                slot_id: slot.map(|s| s.id),
                group: if layer.groups.is_empty() {
                    slot.map_or("custom", |s| s.group).to_owned()
                } else {
                    layer.group_path()
                },
                bindable: slot.is_some_and(|s| s.bindable),
                draw_order: idx as u16 * 2,
                visible: layer.visible && layer.group_visible(),
                opacity: f32::from(layer.preview_opacity()) / 255.0,
                is_hidden_part,
                amodal_status: if is_hidden_part {
                    "unknown".into()
                } else {
                    "observed".into()
                },
                confidence: if is_hidden_part { 0.0 } else { 1.0 },
                bleed_px: 0,
                bounds,
                pixel_checksum_fnv64: format!("{:016x}", canvas_checksum(&rgba,at,[canvas_width,canvas_height])),
            }
        })
        .collect();
    LayerIrDocument {
        schema_version: 1,
        canvas_width,
        canvas_height,
        source_note: "Generated natively by Pygmalion Studio; occluded regions stay marked unknown until verified.".into(),
        layers,
    }
}

pub fn validate_layer_ir(doc: &LayerIrDocument) -> Result<(), Vec<String>> {
    let mut errors = Vec::new();
    if doc.schema_version != 1 {
        errors.push(format!("不支持的 LayerIR 版本：{}", doc.schema_version));
    }
    if doc.canvas_width == 0 || doc.canvas_height == 0 {
        errors.push("画布宽高必须大于 0".into());
    }
    let mut seen_ids = HashSet::new();
    for layer in &doc.layers {
        if layer.layer_id.trim().is_empty() || !seen_ids.insert(&layer.layer_id) {
            errors.push(format!("层 ID 为空或重复：{}", layer.layer_id));
        }
        if layer.name.trim().is_empty() {
            errors.push(format!("{} 缺少层名", layer.layer_id));
        }
        if !layer.opacity.is_finite() || !(0.0..=1.0).contains(&layer.opacity) {
            errors.push(format!("{} 不透明度越界：{}", layer.layer_id, layer.opacity));
        }
        if !layer.confidence.is_finite() || !(0.0..=1.0).contains(&layer.confidence) {
            errors.push(format!("{} 置信度越界：{}", layer.layer_id, layer.confidence));
        }
        if let Some(slot_id) = layer.slot_id
            && slot_id > 51
        {
            errors.push(format!("{} slot_id 越界：{slot_id}", layer.layer_id));
        }
        let [x, y, w, h] = layer.bounds;
        if (w > 0 && x.saturating_add(w) > doc.canvas_width)
            || (h > 0 && y.saturating_add(h) > doc.canvas_height)
        {
            errors.push(format!("{} 包围盒超出画布", layer.layer_id));
        }
    }
    if errors.is_empty() { Ok(()) } else { Err(errors) }
}

pub fn build_rig_manifest(doc: &LayerIrDocument) -> RigManifest {
    let layers = doc
        .layers
        .iter()
        .map(|layer| {
            let slot = layer.slot_id.and_then(|id| SLOTS_52.get(id as usize));
            RigManifestLayer {
                layer_id: layer.layer_id.clone(),
                name: layer.name.clone(),
                slot_id: layer.slot_id,
                parent_deformer: slot.map_or("Root", |s| s.parent_deformer).to_owned(),
                warp_grid: slot.map_or("2x2", |s| s.warp_grid).to_owned(),
                draw_order: layer.draw_order,
                hidden_switch: layer.is_hidden_part,
            }
        })
        .collect();
    RigManifest {
        schema_version: 1,
        export_mode: "cubism_semi_auto_psd_manifest".into(),
        cubism_api_note: "Cubism 外部 WebSocket API (127.0.0.1:22033) 仅支持参数读写与导出通知，无法创建变形器或关键形态；请在 Cubism 5.3 中导入 PSD 后参照本清单修关键形态。".into(),
        angle_9_directions: [
            "(-30,-30)", "(0,-30)", "(+30,-30)",
            "(-30,0)",   "(0,0)",   "(+30,0)",
            "(-30,+30)", "(0,+30)", "(+30,+30)",
        ]
        .into_iter()
        .map(str::to_owned)
        .collect(),
        physics_chains: ["HairFrontSway", "HairBackSway", "SkirtHemSway", "AccessoryPendulum"]
            .into_iter()
            .map(str::to_owned)
            .collect(),
        expression_params: [
            "ParamEyeLOpen", "ParamEyeROpen", "ParamEyeBallX", "ParamEyeBallY",
            "ParamBrowLY", "ParamBrowRY", "ParamMouthOpenY", "ParamMouthForm",
            "ParamCheek", "ParamBreath",
        ]
        .into_iter()
        .map(str::to_owned)
        .collect(),
        layers,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slots_52_are_contiguous_and_unique() {
        assert_eq!(SLOTS_52.len(), 52);
        for (i, slot) in SLOTS_52.iter().enumerate() {
            assert_eq!(slot.id as usize, i);
        }
        let bindable = SLOTS_52.iter().filter(|s| s.bindable).count();
        assert!(bindable >= 30);
    }

    #[test]
    fn builds_valid_layer_ir_and_honest_rig_manifest() {
        let dir = tempfile::tempdir().unwrap();
        let img = image::RgbaImage::from_pixel(8, 8, image::Rgba([255, 200, 180, 255]));
        img.save(dir.path().join("01_后发_HairBack.png")).unwrap();
        img.save(dir.path().join("02_脸部_Face.png")).unwrap();
        let seg = Segmentation::import_png_folder(dir.path()).unwrap();

        let ir = build_layer_ir(&seg);
        assert!(validate_layer_ir(&ir).is_ok());
        assert_eq!(ir.layers[0].slot_id, Some(1));
        assert!(ir.layers[0].is_hidden_part);
        assert_eq!(ir.layers[0].amodal_status, "unknown");
        assert_eq!(ir.layers[1].slot_id, Some(23));

        let manifest = build_rig_manifest(&ir);
        assert_eq!(manifest.angle_9_directions.len(), 9);
        assert!(manifest.cubism_api_note.contains("22033"));
        assert!(manifest.cubism_api_note.contains("无法创建变形器"));
    }

    #[test]
    fn validator_catches_bad_bounds_and_duplicates() {
        let mut ir = LayerIrDocument {
            schema_version: 2,
            canvas_width: 8,
            canvas_height: 8,
            source_note: String::new(),
            layers: vec![
                LayerIrLayer {
                    layer_id: "dup".into(),
                    name: "a".into(),
                    slot_id: Some(99),
                    group: "x".into(),
                    bindable: false,
                    draw_order: 0,
                    visible: true,
                    opacity: 1.5,
                    is_hidden_part: false,
                    amodal_status: "observed".into(),
                    confidence: -0.1,
                    bleed_px: 0,
                    bounds: [6, 0, 4, 2],
                    pixel_checksum_fnv64: "0".into(),
                },
                LayerIrLayer {
                    layer_id: "dup".into(),
                    name: String::new(),
                    slot_id: None,
                    group: "x".into(),
                    bindable: false,
                    draw_order: 1,
                    visible: true,
                    opacity: 0.5,
                    is_hidden_part: false,
                    amodal_status: "observed".into(),
                    confidence: 1.0,
                    bleed_px: 0,
                    bounds: [0, 0, 0, 0],
                    pixel_checksum_fnv64: "0".into(),
                },
            ],
        };
        let errs = validate_layer_ir(&ir).unwrap_err();
        assert!(errs.len() >= 6);
        ir.schema_version = 1;
        assert!(validate_layer_ir(&ir).is_err());
    }
}
