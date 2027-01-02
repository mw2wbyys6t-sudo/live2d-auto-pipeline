//! Pygmalion 2.5D Live2D-Grade Real-Time Mesh, Deformer, Eye-Clipping & Overlay Engine.
//!
//! Features:
//! - Bilingual (CN/EN) + 52-slot semantic part classification with automatic L/R detection.
//! - Silhouette-hugging part-aware adaptive non-uniform meshes (culling empty alpha quads).
//! - True 3D facial ellipsoid projection with perspective division & differential Z-depth
//!   parallax across nose, bangs, eyes, brows, mouth, cheeks/jaw, ears, neck, and back hair.
//! - Editable 3x3 Warp Deformer lattice with 9-direction keyform interpolation (`AngleX × AngleY`).
//! - Real-time sclera-bounded eye clipping (iris/pupil never bleed onto cheeks) + independent
//!   L/R curved eyelid blink & smile arches + mouth form & AEIOU visemes.
//! - Full integration with independent XPBD `PygmalionPhysicsEngine`, `GazeController`,
//!   and `ParamMixer` (concurrent Gaze + FaceCapture + Timeline + LipSync + Expression + Idle).
//! - Live visualization overlays: Adaptive ArtMesh wireframe (inverted-triangle alarm),
//!   3x3 Warp Deformer lattice, Skeleton & Weight Heatmap, XPBD Physics chains/collider, Depth Z.
//! - Deterministic headless software rasterizer for automated multi-character visual auditing.

mod mesh_document;
mod eye_blink;
mod mouth_fit;
mod pose_fit;
mod hair_attachment;
mod subdivision;
mod legs;
mod sculpt;
pub use sculpt::Bindings;
#[cfg(test)]
mod mesh_document_tests;

use std::sync::Arc;

use eframe::egui::{self, Color32, Mesh, Pos2, Rect, Shape, Stroke, TextureHandle, TextureOptions};
use image::{Rgba, RgbaImage};

use crate::{
    gaze::GazeController,
    inference::Segmentation,
    param_mixer::{ExpressionPreset, LipSyncInput, ParamMixer, RigParams},
    physics_engine::PygmalionPhysicsEngine,
};

/// Backward-compatible alias for existing callers (`rig.rs`, `face_capture.rs`).
pub type Live2DParams = RigParams;

#[derive(Clone, Copy, Debug, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
pub enum PartGroup {
    Tail,
    HairBack,
    EarL,
    EarR,
    Neck,
    HeadBase,
    Cheek,
    EyeWhiteL,
    EyeWhiteR,
    IrisL,
    IrisR,
    EyelidL,
    EyelidR,
    TearL,
    TearR,
    BrowL,
    BrowR,
    Nose,
    MouthCavity,
    Mouth,
    HairSideL,
    HairSideR,
    HairFront,
    Collar,
    Torso,
    SkirtCloth,
    ArmUpperL,
    ArmUpperR,
    ArmLowerL,
    ArmLowerR,
    HandL,
    HandR,
    Legs,
    LegUpperL,
    LegUpperR,
    LegLowerL,
    LegLowerR,
    FootL,
    FootR,
    Accessory,
}

impl PartGroup {
    /// Parse an explicit persisted material binding name (PascalCase or snake_case).
    pub fn from_binding_name(raw: &str) -> Option<Self> {
        let key: String = raw
            .trim()
            .chars()
            .filter(|c| !matches!(c, '_' | '-' | ' '))
            .map(|c| c.to_ascii_lowercase())
            .collect();
        match key.as_str() {
            "tail" => Some(Self::Tail),
            "hairback" => Some(Self::HairBack),
            "earl" => Some(Self::EarL),
            "earr" => Some(Self::EarR),
            "neck" => Some(Self::Neck),
            "headbase" | "face" => Some(Self::HeadBase),
            "cheek" => Some(Self::Cheek),
            "eyewhitel" | "scleral" => Some(Self::EyeWhiteL),
            "eyewhiter" | "sclerar" => Some(Self::EyeWhiteR),
            "irisl" | "pupill" => Some(Self::IrisL),
            "irisr" | "pupilr" => Some(Self::IrisR),
            "eyelidl" => Some(Self::EyelidL),
            "eyelidr" => Some(Self::EyelidR),
            "tearl" => Some(Self::TearL),
            "tearr" => Some(Self::TearR),
            "browl" => Some(Self::BrowL),
            "browr" => Some(Self::BrowR),
            "nose" => Some(Self::Nose),
            "mouthcavity" => Some(Self::MouthCavity),
            "mouth" => Some(Self::Mouth),
            "hairsidel" => Some(Self::HairSideL),
            "hairsider" => Some(Self::HairSideR),
            "hairfront" => Some(Self::HairFront),
            "collar" => Some(Self::Collar),
            "torso" => Some(Self::Torso),
            "skirtcloth" | "skirt" => Some(Self::SkirtCloth),
            "armupperl" => Some(Self::ArmUpperL),
            "armupperr" => Some(Self::ArmUpperR),
            "armlowerl" | "forearml" => Some(Self::ArmLowerL),
            "armlowerr" | "forearmr" => Some(Self::ArmLowerR),
            "handl" => Some(Self::HandL),
            "handr" => Some(Self::HandR),
            "legs" | "leg" => Some(Self::Legs),
            "accessory" => Some(Self::Accessory),
            _ => None,
        }
    }

    pub fn title(self) -> &'static str {
        match self {
            Self::Tail => "尾巴",
            Self::HairBack => "后发",
            Self::EarL => "左耳",
            Self::EarR => "右耳",
            Self::Neck => "颈部",
            Self::HeadBase => "脸部",
            Self::Cheek => "腮红",
            Self::EyeWhiteL => "左眼白",
            Self::EyeWhiteR => "右眼白",
            Self::IrisL => "左眼瞳",
            Self::IrisR => "右眼瞳",
            Self::EyelidL => "左眼睑",
            Self::EyelidR => "右眼睑",
            Self::TearL => "左泪光",
            Self::TearR => "右泪光",
            Self::BrowL => "左眉",
            Self::BrowR => "右眉",
            Self::Nose => "鼻子",
            Self::MouthCavity => "口腔",
            Self::Mouth => "嘴唇",
            Self::HairSideL => "左侧发",
            Self::HairSideR => "右侧发",
            Self::HairFront => "前发",
            Self::Collar => "衣领",
            Self::Torso => "躯干",
            Self::SkirtCloth => "裙摆",
            Self::ArmUpperL => "左上臂",
            Self::ArmUpperR => "右上臂",
            Self::ArmLowerL => "左前臂",
            Self::ArmLowerR => "右前臂",
            Self::HandL => "左手",
            Self::HandR => "右手",
            Self::LegUpperL => "左大腿",
            Self::LegUpperR => "右大腿",
            Self::LegLowerL => "左小腿",
            Self::LegLowerR => "右小腿",
            Self::FootL => "左脚",
            Self::FootR => "右脚",
            Self::Legs => "腿脚",
            Self::Accessory => "配饰",
        }
    }
    pub fn is_head_group(self) -> bool {
        matches!(
            self,
            Self::HairBack
                | Self::EarL
                | Self::EarR
                | Self::HeadBase
                | Self::Cheek
                | Self::EyeWhiteL
                | Self::EyeWhiteR
                | Self::IrisL
                | Self::IrisR
                | Self::EyelidL
                | Self::EyelidR
                | Self::TearL
                | Self::TearR
                | Self::BrowL
                | Self::BrowR
                | Self::Nose
                | Self::MouthCavity
                | Self::Mouth
                | Self::HairSideL
                | Self::HairSideR
                | Self::HairFront
                | Self::Accessory
        )
    }

    pub fn depth_z(self) -> f32 {
        match self {
            Self::Tail => -0.95,
            Self::HairBack => -0.82,
            Self::EarL | Self::EarR => -0.28,
            Self::Neck => -0.18,
            Self::Legs | Self::LegUpperL | Self::LegUpperR | Self::LegLowerL | Self::LegLowerR
            | Self::FootL | Self::FootR => -0.05,
            Self::Torso => 0.0,
            Self::ArmUpperL | Self::ArmUpperR => 0.10,
            Self::SkirtCloth => 0.12,
            Self::HeadBase | Self::Cheek => 0.18,
            Self::ArmLowerL | Self::ArmLowerR => 0.18,
            Self::HandL | Self::HandR => 0.22,
            Self::Collar => 0.25,
            Self::EyeWhiteL | Self::EyeWhiteR => 0.50,
            Self::MouthCavity => 0.54,
            Self::IrisL | Self::IrisR => 0.56,
            Self::EyelidL | Self::EyelidR | Self::TearL | Self::TearR => 0.60,
            Self::Mouth => 0.64,
            Self::BrowL | Self::BrowR => 0.66,
            Self::HairSideL | Self::HairSideR => 0.70,
            Self::Accessory => 0.74,
            Self::HairFront => 0.86,
            Self::Nose => 0.94,
        }
    }
}

fn detect_side(name: &str, bbox_cx: Option<f32>, face_cx: f32) -> bool {
    let n = name.to_ascii_lowercase();
    if n.contains("_left") || n.ends_with("_l") || n.contains("_l_") || name.contains('左') {
        return true;
    }
    if n.contains("_right") || n.ends_with("_r") || n.contains("_r_") || name.contains('右') {
        return false;
    }
    // Character's anatomical left sits on viewer's right (x >= face_cx)
    bbox_cx.map_or(true, |cx| cx >= face_cx)
}

pub fn classify_part_with_pos(name: &str, bbox_cx: Option<f32>, face_cx: f32) -> PartGroup {
    let n = name.to_ascii_lowercase();
    let is_left = detect_side(name, bbox_cx, face_cx);

    if n.contains("tail") || name.contains('尾') {
        PartGroup::Tail
    } else if n.contains("hair_back") || n.contains("back_hair") || n.contains("hair_shadow_back") || name.contains("后发") {
        PartGroup::HairBack
    } else if n.contains("hair_side") || n.contains("side_hair") || name.contains("侧发") || name.contains('鬓') {
        if is_left { PartGroup::HairSideL } else { PartGroup::HairSideR }
    } else if n.contains("hair") || n.contains("ahoge") || n.contains("bang") || name.contains("前发") || name.contains("刘海") || name.contains("呆毛") {
        PartGroup::HairFront
    } else if (n.contains("ear") && !n.contains("tear") && !n.contains("wear") && !n.contains("forearm")) || name.contains('耳') {
        if is_left { PartGroup::EarL } else { PartGroup::EarR }
    } else if n.contains("irides") || n.contains("iris") || n.contains("pupil") || n.contains("highlight") || name.contains("虹膜") || name.contains('瞳') || name.contains("高光") {
        if is_left { PartGroup::IrisL } else { PartGroup::IrisR }
    } else if n.contains("eyewhite") || n.contains("sclera") || name.contains("眼白") {
        if is_left { PartGroup::EyeWhiteL } else { PartGroup::EyeWhiteR }
    } else if n.contains("tear") || name.contains('泪') {
        if is_left { PartGroup::TearL } else { PartGroup::TearR }
    } else if n.contains("eyelid") || n.contains("eyelash") || n.contains("lash") || name.contains("眼睑") || name.contains("睫毛") {
        if is_left { PartGroup::EyelidL } else { PartGroup::EyelidR }
    } else if n.contains("brow") || name.contains('眉') {
        if is_left { PartGroup::BrowL } else { PartGroup::BrowR }
    } else if n.contains("nose") || name.contains('鼻') {
        PartGroup::Nose
    } else if n.contains("mouth_cavity") || n.contains("tongue") || n.contains("teeth") || name.contains("口腔") || name.contains('舌') || name.contains('牙') {
        PartGroup::MouthCavity
    } else if n.contains("mouth") || n.contains("lip") || name.contains('嘴') || name.contains('唇') {
        PartGroup::Mouth
    } else if n.contains("cheek") || name.contains("腮红") {
        PartGroup::Cheek
    } else if n.contains("neck") || name.contains('脖') || name.contains('颈') {
        PartGroup::Neck
    } else if n.contains("face") || n.contains("head") || name.contains('脸') {
        PartGroup::HeadBase
    } else if n.contains("collar") || n.contains("tie") || n.contains("scarf") || name.contains('领') {
        PartGroup::Collar
    } else if n.contains("skirt") || n.contains("hem") || n.contains("cape") || n.contains("ribbon") || n.contains("clothes_bottom") || n.contains("bottomwear") || name.contains('裙') || name.contains("飘带") {
        PartGroup::SkirtCloth
    } else if n.contains("boot") || n.contains("shoe") || n.contains("foot") || name.contains(['脚','鞋','靴']) {
        if is_left { PartGroup::FootL } else { PartGroup::FootR }
    } else if n.contains("calf") || n.contains("shin") || n.contains("sock") || n.contains("leg_lower")
        || n.contains("lower_leg") || name.contains("小腿") || name.contains('袜') {
        if is_left { PartGroup::LegLowerL } else { PartGroup::LegLowerR }
    } else if n.contains("legs") || name.contains("双腿") {
        PartGroup::Legs
    } else if n.contains("thigh") || n.contains("leg") || name.contains('腿') {
        if is_left { PartGroup::LegUpperL } else { PartGroup::LegUpperR }
    } else if n.contains("hand") || n.contains("wrist") || name.contains('手') {
        if is_left { PartGroup::HandL } else { PartGroup::HandR }
    } else if n.contains("arm_lower") || n.contains("lower_arm") || n.contains("forearm") || n.contains("cuff") || name.contains("前臂") || name.contains("小臂") || name.contains("袖口") {
        if is_left { PartGroup::ArmLowerL } else { PartGroup::ArmLowerR }
    } else if n.contains("arm") || n.contains("sleeve") || name.contains('臂') || name.contains('袖') {
        if is_left { PartGroup::ArmUpperL } else { PartGroup::ArmUpperR }
    } else if n.contains("accessor") || n.contains("pin") || n.contains("ornament") || name.contains('饰') {
        PartGroup::Accessory
    } else {
        PartGroup::Torso
    }
}

/// Anatomical anchors derived from actual segmented layer alpha bounds in normalized `[0..1]` canvas coords.
#[derive(Clone, Copy, Debug)]
pub struct FaceMetrics {
    blinks: [Option<eye_blink::Blink>; 2],
    pose_fit: pose_fit::PoseFit,
    pub center_x: f32,
    pub center_y: f32,
    pub width: f32,
    pub height: f32,
    pub neck_pivot: (f32, f32),
    pub eye_l_rect: [f32; 4], // x0, y0, x1, y1
    pub eye_r_rect: [f32; 4],
    pub mouth_rect: [f32; 4],
    pub shoulder_l: (f32, f32),
    pub shoulder_r: (f32, f32),
    pub elbow_l: (f32, f32),
    pub elbow_r: (f32, f32),
    pub wrists: [(f32, f32); 2],
    pub aspect: f32,
    pub hips: [(f32, f32); 2],
    pub knees: [(f32, f32); 2],
    pub ankles: [(f32, f32); 2],
    pub merged_legs: [bool; 2],
    pub merged_arms: [bool; 2],
    pub waist_y: f32,
    pub hip_y: f32,
}

impl Default for FaceMetrics {
    fn default() -> Self {
        Self {
            blinks: [None; 2],
            pose_fit: Default::default(),
            center_x: 0.5,
            center_y: 0.17,
            width: 0.16,
            height: 0.13,
            neck_pivot: (0.5, 0.245),
            eye_l_rect: [0.515, 0.145, 0.575, 0.185],
            eye_r_rect: [0.425, 0.145, 0.485, 0.185],
            mouth_rect: [0.48, 0.20, 0.52, 0.218],
            shoulder_l: (0.58, 0.28),
            shoulder_r: (0.42, 0.28),
            elbow_l: (0.64, 0.42),
            elbow_r: (0.36, 0.42),
            wrists: [(0.67, 0.56), (0.33, 0.56)],
            aspect: 1.0,
            hips: [(0.56, 0.58), (0.44, 0.58)],
            knees: [(0.57, 0.76), (0.43, 0.76)],
            ankles: [(0.58, 0.96), (0.42, 0.96)],
            merged_legs: [false; 2],
            merged_arms: [false; 2],
            waist_y: 0.48,
            hip_y: 0.58,
        }
    }
}

impl FaceMetrics {
    fn torso_length(&self) -> f32 {
        (self.hip_y - (self.shoulder_l.1 + self.shoulder_r.1) * 0.5).clamp(0.12, 0.36)
    }

    fn bind_limbs(&mut self, layers: &[CachedLayer]) {
        use PartGroup::*;
        let largest = |group| layers.iter()
            .filter(|layer| layer.visible && layer.group == group)
            .max_by_key(|layer| layer.crop_rgba.width() as u64 * layer.crop_rgba.height() as u64);
        // Estimate pivots from the local alpha centroid. The whole bounding box
        // center is particularly inaccurate for an angled limb or a flared cuff.
        let joint = |layer: &CachedLayer, fraction: f32| {
            let image = &layer.crop_rgba;
            let row = fraction * image.height() as f32;
            let radius = 2.0_f32.max(image.height() as f32 * 0.035);
            let mut sum = 0.0;
            let mut weight = 0.0;
            for y in (row - radius).max(0.0) as u32..((row + radius).ceil() as u32).min(image.height()) {
                for x in 0..image.width() {
                    let a = image.get_pixel(x, y)[3] as f32;
                    sum += (x as f32 + 0.5) * a;
                    weight += a;
                }
            }
            let column = if weight > 0.0 { sum / weight / image.width() as f32 } else { 0.5 };
            (layer.nx0 + (layer.nx1 - layer.nx0) * column, layer.ny0 + (layer.ny1 - layer.ny0) * fraction)
        };
        let mut pelvis = 0.0;
        let mut count = 0;
        for side in 0..2 {
            let thigh = largest([LegUpperL, LegUpperR][side]);
            let calf = largest([LegLowerL, LegLowerR][side]);
            let foot = largest([FootL, FootR][side]);
            if let Some(upper) = thigh {
                self.hips[side] = joint(upper, 0.08);
                self.merged_legs[side] = calf.is_none() && upper.ny1 - upper.ny0 > 0.29;
                self.knees[side] = joint(upper, if self.merged_legs[side] { 0.53 } else { 0.94 });
                self.ankles[side] = joint(upper, 0.97);
                pelvis += self.hips[side].1;
                count += 1;
            }
            if let Some(lower) = calf {
                self.knees[side] = joint(lower, 0.07);
                self.ankles[side] = joint(lower, 0.95);
            }
            if let Some(shoe) = foot {
                self.ankles[side] = joint(shoe, 0.12);
            }
        }
        if count > 0 {
            self.hip_y = pelvis / count as f32;
        }
        for side in 0..2 {
            if let Some(upper) = largest([ArmUpperL, ArmUpperR][side]) {
                let lower = largest([ArmLowerL, ArmLowerR][side]);
                let hand = largest([HandL, HandR][side]);
                let shoulder = shoulder_socket(upper, largest(Torso), joint(upper, 0.1), self.aspect);
                self.merged_arms[side] = lower.is_none() && upper.ny1 - upper.ny0 > self.torso_length() * 1.15;
                let fallback = lower.map_or_else(
                    || joint(upper, if self.merged_arms[side] { 0.53 } else { 0.92 }),
                    |forearm| joint(forearm, 0.08),
                );
                let mut parts: Vec<_> = [Some(upper), lower, hand].into_iter().flatten().collect();
                let groups = [[ArmUpperL, ArmLowerL, HandL], [ArmUpperR, ArmLowerR, HandR]][side];
                for part in layers.iter().filter(|part| part.visible && groups.contains(&part.group)) {
                    if !parts.iter().any(|existing| existing.id == part.id) { parts.push(part); }
                }
                let (elbow, wrist) = limb_joints(&parts, shoulder, fallback, self.aspect)
                    .unwrap_or((fallback, hand.or(lower).map_or_else(|| joint(upper, 0.98), |part| joint(part, 0.96))));
                self.wrists[side] = wrist;
                if side == 0 {
                    (self.shoulder_l, self.elbow_l) = (shoulder, elbow);
                } else {
                    (self.shoulder_r, self.elbow_r) = (shoulder, elbow);
                }
            }
        }
    }
}

/// A folded forearm can share an upper-arm layer. Select the alpha run next
/// to the torso instead of averaging it with a disconnected foreground glove.
fn shoulder_socket(upper: &CachedLayer, torso: Option<&CachedLayer>, fallback: (f32, f32), aspect: f32) -> (f32, f32) {
    let Some(torso) = torso else { return fallback };
    let image = &upper.crop_rgba;
    let mut best = (f32::INFINITY, fallback);
    let target = image.height() as f32 * 0.15;
    for y in 0..((image.height() as f32 * 0.38).ceil() as u32).min(image.height()) {
        let ny = upper.ny0 + (y as f32 + 0.5) / image.height() as f32 * (upper.ny1 - upper.ny0);
        let ty = ((ny - torso.ny0) / (torso.ny1 - torso.ny0) * torso.crop_rgba.height() as f32) as i32;
        if ty < 0 || ty >= torso.crop_rgba.height() as i32 { continue; }
        let mut body = None;
        for x in 0..torso.crop_rgba.width() {
            if torso.crop_rgba.get_pixel(x, ty as u32)[3] >= 32 {
                let nx = torso.nx0 + (x as f32 + 0.5) / torso.crop_rgba.width() as f32 * (torso.nx1 - torso.nx0);
                body = Some(body.map_or((nx, nx), |(a, _)| (a, nx)));
            }
        }
        let Some((left, right)) = body else { continue };
        let mut x = 0;
        while x < image.width() {
            if image.get_pixel(x, y)[3] < 32 { x += 1; continue; }
            let start = x;
            while x < image.width() && image.get_pixel(x, y)[3] >= 32 { x += 1; }
            let end = x;
            let nx = |pixel: f32| upper.nx0 + pixel / image.width() as f32 * (upper.nx1 - upper.nx0);
            let gap = (left - nx(end as f32)).max(nx(start as f32) - right).max(0.0) * aspect;
            let vertical = (y as f32 - target).abs() / image.height() as f32 * (upper.ny1 - upper.ny0);
            let score = gap + vertical * 0.12;
            if score < best.0 {
                best = (score, (nx((start + end) as f32 * 0.5), ny));
            }
        }
    }
    best.1
}

/// Fit a two-segment centerline to the actual alpha path. This recovers the
/// elbow of an already bent illustration, including U-shaped raised arms.
/// Straight limbs retain their segmentation seam as the elbow reference.
fn limb_joints(parts: &[&CachedLayer], root: (f32, f32), fallback: (f32, f32), aspect: f32) -> Option<((f32, f32), (f32, f32))> {
    use std::cmp::Reverse;
    use std::collections::BinaryHeap;
    let first = *parts.first()?;
    let h = first.crop_rgba.height() as f32 / (first.ny1 - first.ny0);
    let x0 = parts.iter().map(|p| p.nx0).fold(1.0_f32, f32::min);
    let y0 = parts.iter().map(|p| p.ny0).fold(1.0_f32, f32::min);
    let x1 = parts.iter().map(|p| p.nx1).fold(0.0_f32, f32::max);
    let y1 = parts.iter().map(|p| p.ny1).fold(0.0_f32, f32::max);
    let step = (((x1 - x0) * aspect).max(y1 - y0) / 160.0).max(1.0 / h);
    let w = (((x1 - x0) * aspect / step).ceil() as usize + 5).min(168);
    let height = (((y1 - y0) / step).ceil() as usize + 5).min(168);
    let n = w * height;
    let grid = |x: f32, y: f32| {
        let gx = (((x - x0) * aspect / step).round() as i32 + 2).clamp(0, w as i32 - 1) as usize;
        let gy = (((y - y0) / step).round() as i32 + 2).clamp(0, height as i32 - 1) as usize;
        gy * w + gx
    };
    let position = |i: usize| (x0 + (i % w) as f32 * step / aspect - 2.0 * step / aspect,
                               y0 + (i / w) as f32 * step - 2.0 * step);
    let mut alpha = vec![false; n];
    for part in parts {
        for (x, y, px) in part.crop_rgba.enumerate_pixels() {
            if px[3] >= 32 {
                let nx = part.nx0 + (x as f32 + 0.5) / part.crop_rgba.width() as f32 * (part.nx1 - part.nx0);
                let ny = part.ny0 + (y as f32 + 0.5) / part.crop_rgba.height() as f32 * (part.ny1 - part.ny0);
                alpha[grid(nx, ny)] = true;
            }
        }
    }
    let start = (0..n).filter(|&i| alpha[i]).min_by(|&a, &b| {
        let distance = |i| { let p = position(i); ((p.0 - root.0) * aspect).powi(2) + (p.1 - root.1).powi(2) };
        distance(a).total_cmp(&distance(b))
    })?;
    let mut allowed = alpha.clone();
    // Close only tiny mask cracks, bounded to two downsampled pixels.
    for i in 0..n {
        if !alpha[i] { continue; }
        for dy in -2_i32..=2 {
            for dx in -2_i32..=2 {
                let (x, y) = ((i % w) as i32 + dx, (i / w) as i32 + dy);
                if x >= 0 && y >= 0 && x < w as i32 && y < height as i32 {
                    allowed[y as usize * w + x as usize] = true;
                }
            }
        }
    }
    let mut radius = vec![0_u32; n];
    for i in 0..n { if alpha[i] { radius[i] = 10000; } }
    for i in 0..n {
        if i % w > 0 { radius[i] = radius[i].min(radius[i - 1] + 3); }
        if i >= w { radius[i] = radius[i].min(radius[i - w] + 3); }
    }
    for i in (0..n).rev() {
        if i % w + 1 < w { radius[i] = radius[i].min(radius[i + 1] + 3); }
        if i + w < n { radius[i] = radius[i].min(radius[i + w] + 3); }
    }
    let neighbors = |i: usize| {
        (-1_i32..=1).flat_map(move |dy| (-1_i32..=1).filter_map(move |dx| {
            let (x, y) = ((i % w) as i32 + dx, (i / w) as i32 + dy);
            ((dx != 0 || dy != 0) && x >= 0 && y >= 0 && x < w as i32 && y < height as i32)
                .then_some((y.max(0) as usize * w + x.max(0) as usize, if dx == 0 || dy == 0 { 10 } else { 14 }))
        }))
    };
    let mut distance = vec![u64::MAX; n];
    distance[start] = 0;
    let mut queue = BinaryHeap::from([Reverse((0_u64, start))]);
    while let Some(Reverse((cost, i))) = queue.pop() {
        if cost != distance[i] { continue; }
        for (j, length) in neighbors(i) {
            if allowed[j] && cost + length < distance[j] {
                distance[j] = cost + length;
                queue.push(Reverse((distance[j], j)));
            }
        }
    }
    let hand = parts.iter().find(|part| matches!(part.group, PartGroup::HandL | PartGroup::HandR));
    let on_hand = |i: usize| {
        let Some(hand) = hand else { return true };
        let p = position(i);
        let u = (p.0-hand.nx0)/(hand.nx1-hand.nx0);
        let v = (p.1-hand.ny0)/(hand.ny1-hand.ny0);
        if !(0.0..1.0).contains(&u) || !(0.0..1.0).contains(&v) { return false; }
        hand.crop_rgba.get_pixel((u*hand.crop_rgba.width() as f32) as u32,
            (v*hand.crop_rgba.height() as f32) as u32)[3] >= 32
    };
    // A flared sleeve cap can be farther away along the mask than a raised
    // fingertip. A separately identified hand supplies the distal reference.
    let distal = (0..n).filter(|&i| alpha[i] && distance[i] != u64::MAX && on_hand(i))
        .max_by_key(|&i| distance[i]).or_else(|| (0..n).filter(|&i| alpha[i] && distance[i] != u64::MAX)
        .max_by_key(|&i| distance[i]))?;
    // Use the full arm path for the bend fit. A raised hand can touch the
    // shoulder in the artwork and make the direct root-to-hand path a shortcut.
    let end = (0..n).filter(|&i| alpha[i] && distance[i] != u64::MAX).max_by_key(|&i| distance[i])?;
    if distance[end] < 100 { return None; }
    distance.fill(u64::MAX);
    distance[start] = 0;
    let mut parent = vec![usize::MAX; n];
    queue.push(Reverse((0, start)));
    while let Some(Reverse((cost, i))) = queue.pop() {
        if cost != distance[i] { continue; }
        if i == end { break; }
        for (j, length) in neighbors(i) {
            if !allowed[j] { continue; }
            let penalty = 100 + 2000 / (radius[j] as u64 + 3) + if alpha[j] { 0 } else { 2000 };
            let next = cost + length * penalty;
            if next < distance[j] {
                distance[j] = next;
                parent[j] = i;
                queue.push(Reverse((next, j)));
            }
        }
    }
    let mut path = vec![end];
    while *path.last()? != start {
        let previous = parent[*path.last()?];
        if previous == usize::MAX || path.len() > n { return None; }
        path.push(previous);
    }
    path.reverse();
    let path: Vec<_> = path.iter().step_by((path.len() / 80).max(1)).map(|&i| {
        let p = position(i); (p.0 * aspect, p.1)
    }).chain(std::iter::once({ let p = position(end); (p.0 * aspect, p.1) })).collect();
    let a = (root.0 * aspect, root.1);
    let b = *path.last()?;
    let error = |p: (f32, f32), u: (f32, f32), v: (f32, f32)| {
        let (dx, dy) = (v.0 - u.0, v.1 - u.1);
        let t = (((p.0 - u.0) * dx + (p.1 - u.1) * dy) / (dx * dx + dy * dy).max(1e-9)).clamp(0.0, 1.0);
        (p.0 - u.0 - t * dx).powi(2) + (p.1 - u.1 - t * dy).powi(2)
    };
    let straight: f32 = path.iter().map(|&p| error(p, a, b)).sum();
    let mut best = (f32::INFINITY, (fallback.0 * aspect, fallback.1), path.len()/2);
    for i in path.len() / 5..path.len() * 4 / 5 {
        let mid = path[i];
        let sum = path[..i].iter().map(|&p| error(p, a, mid)).sum::<f32>()
            + path[i..].iter().map(|&p| error(p, mid, b)).sum::<f32>();
        if sum < best.0 { best = (sum, mid, i); }
    }
    let elbow = if straight > 1e-6 && best.0 < straight * 0.40 {
        // The shortest alpha path cuts the inside of a broad elbow. Fit the
        // two straight centerline sections and intersect them to recover the
        // hinge, instead of placing it on that rounded inside corner.
        let line = |samples: &[(f32,f32)]| {
            let n=samples.len() as f32;
            let mean=samples.iter().fold((0.0,0.0),|(x,y),p|(x+p.0/n,y+p.1/n));
            let (mut xx,mut xy,mut yy)=(0.0,0.0,0.0);
            for p in samples { let (x,y)=(p.0-mean.0,p.1-mean.1);xx+=x*x;xy+=x*y;yy+=y*y; }
            let angle=0.5*(2.0*xy).atan2(xx-yy);
            (mean,(angle.cos(),angle.sin()))
        };
        let margin=(path.len()/12).max(1);
        let (u,du)=line(&path[..best.2.saturating_sub(margin).max(2)]);
        let (v,dv)=line(&path[(best.2+margin).min(path.len()-2)..]);
        let cross=du.0*dv.1-du.1*dv.0;
        let mut hinge=best.1;
        if cross.abs()>0.08 {
            let t=((v.0-u.0)*dv.1-(v.1-u.1)*dv.0)/cross;
            let intersection=(u.0+du.0*t,u.1+du.1*t);
            let limit=((a.0-b.0).hypot(a.1-b.1)*0.5).max(step*8.0);
            if (intersection.0-best.1.0).hypot(intersection.1-best.1.1)<limit { hinge=intersection; }
        }
        let distal=position(distal);
        let (ux,uy)=(hinge.0-a.0,hinge.1-a.1);
        let (vx,vy)=(distal.0*aspect-hinge.0,distal.1-hinge.1);
        let cosine=(ux*vx+uy*vy)/(ux.hypot(uy)*vx.hypot(vy)).max(1e-9);
        // Sleeve contours can have a better two-line fit despite an almost
        // straight anatomical arm. Keep the semantic seam in that case.
        if cosine < 0.5 { (hinge.0 / aspect, hinge.1) } else { fallback }
    } else { fallback };
    Some((elbow, position(distal)))
}

/// Editable 3x3 Warp Deformer lattice across 9-direction (`AngleX × AngleY`) keyforms.
/// Keyform order: `iy * 3 + ix` where `ix ∈ {-30, 0, +30}`, `iy ∈ {-30, 0, +30}`.
#[derive(Clone, Copy, Debug, serde::Serialize, serde::Deserialize)]
pub struct WarpLattice3x3 {
    /// Per-keyform (9) delta offsets for 9 control handles `[row * 3 + col]` in face-normalized units.
    pub keyform_deltas: [[[f32; 2]; 9]; 9],
}

impl Default for WarpLattice3x3 {
    fn default() -> Self {
        Self {
            keyform_deltas: [[[0.0; 2]; 9]; 9],
        }
    }
}

impl WarpLattice3x3 {
    /// Sample interpolated control lattice (9 handle offsets) at `(ax, ay) ∈ [-1..+1]^2`.
    pub fn sample_handles(&self, ax: f32, ay: f32) -> [[f32; 2]; 9] {
        let fx = ax.clamp(-1.0, 1.0) + 1.0; // 0..2
        let fy = ay.clamp(-1.0, 1.0) + 1.0; // 0..2
        let ix0 = (fx.floor() as usize).min(1);
        let iy0 = (fy.floor() as usize).min(1);
        let tx = (fx - ix0 as f32).clamp(0.0, 1.0);
        let ty = (fy - iy0 as f32).clamp(0.0, 1.0);
        let sx = tx * tx * (3.0 - 2.0 * tx);
        let sy = ty * ty * (3.0 - 2.0 * ty);

        let k00 = &self.keyform_deltas[iy0 * 3 + ix0];
        let k10 = &self.keyform_deltas[iy0 * 3 + ix0 + 1];
        let k01 = &self.keyform_deltas[(iy0 + 1) * 3 + ix0];
        let k11 = &self.keyform_deltas[(iy0 + 1) * 3 + ix0 + 1];

        let mut out = [[0.0_f32; 2]; 9];
        for h in 0..9 {
            for d in 0..2 {
                let top = k00[h][d] + (k10[h][d] - k00[h][d]) * sx;
                let bot = k01[h][d] + (k11[h][d] - k01[h][d]) * sx;
                out[h][d] = top + (bot - top) * sy;
            }
        }
        out
    }

    /// Evaluate smooth quadratic Bernstein Bezier warp offset at `(u, v) ∈ [0..1]^2`.
    pub fn eval_warp(handles: &[[f32; 2]; 9], u: f32, v: f32) -> (f32, f32) {
        let u = u.clamp(0.0, 1.0);
        let v = v.clamp(0.0, 1.0);
        let bu = [(1.0 - u).powi(2), 2.0 * u * (1.0 - u), u * u];
        let bv = [(1.0 - v).powi(2), 2.0 * v * (1.0 - v), v * v];
        let mut dx = 0.0_f32;
        let mut dy = 0.0_f32;
        for row in 0..3 {
            for col in 0..3 {
                let w = bu[col] * bv[row];
                let h = handles[row * 3 + col];
                dx += h[0] * w;
                dy += h[1] * w;
            }
        }
        (dx, dy)
    }

    /// Nearest 9-grid keyform index (0..9) for editing.
    pub fn nearest_keyform(angle_x: f32, angle_y: f32) -> usize {
        let ix = if angle_x < -12.0 { 0 } else if angle_x > 12.0 { 2 } else { 1 };
        let iy = if angle_y < -12.0 { 0 } else if angle_y > 12.0 { 2 } else { 1 };
        iy * 3 + ix
    }

    /// True if keyform `kf` has non-zero sculpted deltas.
    pub fn has_edits(&self, kf: usize) -> bool {
        self.keyform_deltas
            .get(kf)
            .is_some_and(|h| h.iter().any(|d| d[0].abs() > 1e-4 || d[1].abs() > 1e-4))
    }

    /// Cubism 5.3 Reflect Keyform: mirror left-turn (`ix=0`) sculpted warp deltas symmetrically onto right-turn (`ix=2`).
    pub fn mirror_left_to_right(&mut self) {
        for iy in 0..3 {
            let src = self.keyform_deltas[iy * 3];
            let mut dst = [[0.0_f32; 2]; 9];
            for row in 0..3 {
                for col in 0..3 {
                    let s = src[row * 3 + (2 - col)];
                    dst[row * 3 + col] = [-s[0], s[1]];
                }
            }
            self.keyform_deltas[iy * 3 + 2] = dst;
        }
    }

    /// Cubism 5.3 Reflect Keyform: mirror right-turn (`ix=2`) sculpted warp deltas onto left-turn (`ix=0`).
    pub fn mirror_right_to_left(&mut self) {
        for iy in 0..3 {
            let src = self.keyform_deltas[iy * 3 + 2];
            let mut dst = [[0.0_f32; 2]; 9];
            for row in 0..3 {
                for col in 0..3 {
                    let s = src[row * 3 + (2 - col)];
                    dst[row * 3 + col] = [-s[0], s[1]];
                }
            }
            self.keyform_deltas[iy * 3] = dst;
        }
    }

    /// Cubism 5.3 Synthesize Corners (四角形状合成): bilinearly synthesize the 4 diagonal keyforms
    /// from the 4 cardinal poses (`← → ↑ ↓`) relative to center (`●`).
    pub fn synthesize_corners(&mut self) {
        let center = self.keyform_deltas[4];
        for (corner, horiz, vert) in [
            (0usize, 3usize, 1usize),
            (2, 5, 1),
            (6, 3, 7),
            (8, 5, 7),
        ] {
            let mut out = [[0.0_f32; 2]; 9];
            for h in 0..9 {
                for d in 0..2 {
                    out[h][d] = (self.keyform_deltas[horiz][h][d]
                        + self.keyform_deltas[vert][h][d]
                        - center[h][d])
                        .clamp(-0.35, 0.35);
                }
            }
            self.keyform_deltas[corner] = out;
        }
    }
}

/// Adaptive ArtMesh density preset (Cubism 5.3 / Spine auto-mesh granularity).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq,serde::Serialize,serde::Deserialize)]
pub enum MeshDensity {
    Low,
    #[default]
    Standard,
    High,
}

impl MeshDensity {
    pub const ALL: [Self; 3] = [Self::Low, Self::Standard, Self::High];

    pub fn scale(self) -> f32 {
        match self {
            Self::Low => 0.72,
            Self::Standard => 1.0,
            Self::High => 1.38,
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Low => "轻量 (桌宠/手游)",
            Self::Standard => "标准 (平衡)",
            Self::High => "高精细 (特写)",
        }
    }
}

/// Real-time visualization overlay flags (Cubism / Spine / Onion-Skin).
#[derive(Clone, Copy, Debug, Default)]
pub struct OverlayOptions {
    pub show_mesh: bool,
    pub show_deformer: bool,
    pub show_skeleton_weights: bool,
    pub show_physics: bool,
    pub show_depth: bool,
    pub show_onion_skin: bool,
}

/// Live geometric & performance telemetry from the latest deformed frame.
#[derive(Clone, Copy, Debug, Default)]
pub struct FrameAuditStats {
    pub layer_count: usize,
    pub vertex_count: usize,
    pub triangle_count: usize,
    pub inverted_triangles: usize,
    pub active_physics_chains: usize,
    pub frame_ms: f32,
}

#[derive(Clone)]
struct CachedLayer {
    id: String,
    art: crate::inference::Layer,
    grid: (usize, usize, bool),
    leg_side: usize,
    _name: String,
    group: PartGroup,
    base_group: PartGroup,
    visible: bool,
    opacity: u8,
    texture: Option<TextureHandle>,
    crop_rgba: RgbaImage,
    hair_root: Option<hair_attachment::Root>,
    nx0: f32,
    ny0: f32,
    nx1: f32,
    ny1: f32,
    vertices_uv: Vec<[f32; 2]>,
    texture_uv: Vec<[f32; 2]>,
    keyforms: Option<mesh_document::Keyforms>,
    triangles: Vec<[usize; 3]>,
}

/// Generate cosine-clustered (boundary-dense) 1D grid stops in `[0..1]`.
fn adaptive_stops(n: usize, cluster_edges: bool) -> Vec<f32> {
    let mut out = Vec::with_capacity(n + 1);
    for i in 0..=n {
        let t = i as f32 / n as f32;
        let s = if cluster_edges {
            // Smooth blend between uniform and Chebyshev cosine clustering (dense at borders)
            let cos_t = 0.5 * (1.0 - (t * std::f32::consts::PI).cos());
            t * 0.45 + cos_t * 0.55
        } else {
            t
        };
        out.push(s);
    }
    out
}

/// Check signed 2x triangle area in UV space (`> 0` preserves CW screen-space orientation).
#[inline]
fn tri_area2_uv(verts: &[[f32; 2]], t: [usize; 3]) -> f32 {
    let a = verts[t[0]];
    let b = verts[t[1]];
    let c = verts[t[2]];
    (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
}

/// Build an active-compacted, silhouette-conforming adaptive triangle mesh with guaranteed
/// positive orientation (0 inverted triangles) and 1.5px anti-alias safety margin.
fn build_adaptive_mesh(
    crop: &RgbaImage,
    gx: usize,
    gy: usize,
    cluster: bool,
) -> (Vec<[f32; 2]>, Vec<[usize; 3]>) {
    let grid_u = adaptive_stops(gx, cluster);
    let grid_v = adaptive_stops(gy, cluster);
    let (cw, ch) = crop.dimensions();
    let nx = grid_u.len().saturating_sub(1);
    let ny = grid_v.len().saturating_sub(1);
    let cols = grid_u.len();
    let mut raw_tris = Vec::with_capacity(nx * ny * 2);

    for iy in 0..ny {
        let py0 = ((grid_v[iy] * ch as f32).floor() as i32 - 2).clamp(0, (ch as i32 - 1).max(0)) as u32;
        let py1 = ((grid_v[iy + 1] * ch as f32).ceil() as i32 + 2).clamp(0, (ch as i32 - 1).max(0)) as u32;
        for ix in 0..nx {
            let px0 = ((grid_u[ix] * cw as f32).floor() as i32 - 2).clamp(0, (cw as i32 - 1).max(0)) as u32;
            let px1 = ((grid_u[ix + 1] * cw as f32).ceil() as i32 + 2).clamp(0, (cw as i32 - 1).max(0)) as u32;
            let mut has_alpha = false;
            'scan: for y in py0..=py1 {
                for x in px0..=px1 {
                    if crop.get_pixel(x, y).0[3] > 3 {
                        has_alpha = true;
                        break 'scan;
                    }
                }
            }
            if has_alpha {
                let a = iy * cols + ix;
                let b = a + 1;
                let c = a + cols;
                let d = c + 1;
                raw_tris.push([a, b, d]);
                raw_tris.push([a, d, c]);
            }
        }
    }
    if raw_tris.is_empty() && nx > 0 && ny > 0 {
        for iy in 0..ny {
            for ix in 0..nx {
                let a = iy * cols + ix;
                let b = a + 1;
                let c = a + cols;
                let d = c + 1;
                raw_tris.push([a, b, d]);
                raw_tris.push([a, d, c]);
            }
        }
    }

    // 1. Compact to active-only vertices (removes unused empty-corner ghost vertices)
    let total_grid = cols * grid_v.len();
    let mut remap = vec![usize::MAX; total_grid];
    let mut verts: Vec<[f32; 2]> = Vec::new();
    let mut tris: Vec<[usize; 3]> = Vec::with_capacity(raw_tris.len());
    for [a, b, c] in raw_tris {
        let mut out_tri = [0_usize; 3];
        for (slot, old) in [a, b, c].into_iter().enumerate() {
            let mapped = if remap[old] != usize::MAX {
                remap[old]
            } else {
                let id = verts.len();
                let ix = old % cols;
                let iy = old / cols;
                verts.push([grid_u[ix], grid_v[iy]]);
                remap[old] = id;
                id
            };
            out_tri[slot] = mapped;
        }
        tris.push(out_tri);
    }

    let nv = verts.len();
    if nv < 4 || tris.is_empty() || cw < 6 || ch < 6 {
        return (verts, tris);
    }

    // 2. Build vertex adjacency and detect boundary vs interior vertices
    let mut incident: Vec<Vec<usize>> = vec![Vec::new(); nv];
    let mut neighbors: Vec<Vec<usize>> = vec![Vec::new(); nv];
    let mut edge_counts: std::collections::HashMap<(usize, usize), usize> =
        std::collections::HashMap::with_capacity(tris.len() * 2);
    for (ti, &[a, b, c]) in tris.iter().enumerate() {
        for &v in &[a, b, c] {
            incident[v].push(ti);
        }
        for (u, v) in [(a, b), (b, c), (c, a)] {
            let key = if u < v { (u, v) } else { (v, u) };
            *edge_counts.entry(key).or_insert(0) += 1;
            if !neighbors[u].contains(&v) {
                neighbors[u].push(v);
            }
            if !neighbors[v].contains(&u) {
                neighbors[v].push(u);
            }
        }
    }
    let mut is_boundary = vec![false; nv];
    for ((u, v), cnt) in edge_counts {
        if cnt == 1 {
            is_boundary[u] = true;
            is_boundary[v] = true;
        }
    }

    // 3. Silhouette-conforming outer boundary snap: pull purely-transparent outer vertices
    // gently toward nearest opaque edge (+1.5px safety margin) while preserving >= 55% of each
    // incident triangle's rest area so extreme 3D deformations never invert a thin corner.
    let orig_areas: Vec<f32> = tris.iter().map(|&t| tri_area2_uv(&verts, t)).collect();
    let cell_u = (1.0 / nx.max(1) as f32).min(0.18);
    let cell_v = (1.0 / ny.max(1) as f32).min(0.18);
    let search_rx = ((cell_u * cw as f32 * 0.85).ceil() as i32).clamp(2, 24);
    let search_ry = ((cell_v * ch as f32 * 0.85).ceil() as i32).clamp(2, 24);
    let min_area = 1e-6_f32;

    for vi in 0..nv {
        if !is_boundary[vi] {
            continue;
        }
        let [u, v] = verts[vi];
        let px = ((u * (cw - 1) as f32).round() as i32).clamp(0, cw as i32 - 1);
        let py = ((v * (ch - 1) as f32).round() as i32).clamp(0, ch as i32 - 1);
        if crop.get_pixel(px as u32, py as u32).0[3] > 3 {
            continue; // Already sits on opaque pixel — never pull inward
        }
        let mut best_d2 = f32::INFINITY;
        let mut best_pt: Option<(f32, f32)> = None;
        let x_lo = (px - search_rx).max(0);
        let x_hi = (px + search_rx).min(cw as i32 - 1);
        let y_lo = (py - search_ry).max(0);
        let y_hi = (py + search_ry).min(ch as i32 - 1);
        let step_s = if search_rx.max(search_ry) > 12 { 2 } else { 1 };
        let mut sy = y_lo;
        while sy <= y_hi {
            let mut sx = x_lo;
            while sx <= x_hi {
                if crop.get_pixel(sx as u32, sy as u32).0[3] > 3 {
                    let dx = (sx - px) as f32;
                    let dy = (sy - py) as f32;
                    let d2 = dx * dx + dy * dy;
                    if d2 < best_d2 {
                        best_d2 = d2;
                        best_pt = Some((sx as f32, sy as f32));
                    }
                }
                sx += step_s;
            }
            sy += step_s;
        }
        if let Some((ox, oy)) = best_pt {
            let d = best_d2.sqrt();
            // Keep 1.5px outer margin so soft anti-aliased borders stay strictly inside the mesh
            if d > 2.2 {
                let pull = ((d - 1.5) / d).clamp(0.0, 0.45);
                let cand_x = (px as f32 + (ox - px as f32) * pull).clamp(0.0, (cw - 1) as f32);
                let cand_y = (py as f32 + (oy - py as f32) * pull).clamp(0.0, (ch - 1) as f32);
                let cand = [cand_x / (cw - 1) as f32, cand_y / (ch - 1) as f32];
                let prev = verts[vi];
                verts[vi] = cand;
                let ok = incident[vi]
                    .iter()
                    .all(|&ti| tri_area2_uv(&verts, tris[ti]) >= (orig_areas[ti] * 0.55).max(min_area));
                if !ok {
                    verts[vi] = prev;
                }
            }
        }
    }

    // 4. Two area-guarded passes of interior Laplacian relaxation for smoother deformation triangles
    for _ in 0..2 {
        for vi in 0..nv {
            if is_boundary[vi] || neighbors[vi].is_empty() {
                continue;
            }
            let mut su = 0.0_f32;
            let mut sv = 0.0_f32;
            for &nb in &neighbors[vi] {
                su += verts[nb][0];
                sv += verts[nb][1];
            }
            let cnt = neighbors[vi].len() as f32;
            let prev = verts[vi];
            verts[vi] = [
                prev[0] + 0.35 * (su / cnt - prev[0]),
                prev[1] + 0.35 * (sv / cnt - prev[1]),
            ];
            let ok = incident[vi]
                .iter()
                .all(|&ti| tri_area2_uv(&verts, tris[ti]) >= (orig_areas[ti] * 0.55).max(min_area));
            if !ok {
                verts[vi] = prev;
            }
        }
    }

    (verts, tris)
}

/// Pure-Rust A-grade 2.5D Live2D real-time preview, deformer, XPBD physics & mixer runtime.
pub struct LivePreview {
    cache_key: (usize, usize, u64),
    cache_generation: u64,
    canvas_w: f32,
    canvas_h: f32,
    metrics: FaceMetrics,
    layers: Vec<CachedLayer>,
    legs: [Option<legs::Chain>; 2],
    pre_bind_metrics: FaceMetrics,
    pub fit_video_pose: bool,
    native_document: Option<serde_json::Value>,
    pub warp_lattice: WarpLattice3x3,
    /// Base/manual parameters (edited by 9-dir pad, sliders, or showcase)
    pub params: RigParams,
    /// Resolved output parameters after mixing Timeline + FaceCapture + Gaze + Expression + LipSync + Idle
    pub resolved: RigParams,
    pub mixer: ParamMixer,
    pub physics: PygmalionPhysicsEngine,
    pub bindings: Bindings,
    pub scope: Option<String>,
    pub binding_dirty: bool,
    pub binding_changed: bool,
    neutral_binding: sculpt::Adjustment,
    pub overlays: OverlayOptions,
    pub mesh_density: MeshDensity,
    pub last_stats: FrameAuditStats,
    pub mesh_started:Option<f64>,
    pub vertex_tool:bool,
    vertex_drag:Option<[f32;2]>,
    pub undo_bindings:Vec<Bindings>,pub redo_bindings:Vec<Bindings>,binding_drag:bool,
    pub folded:Vec<(String,usize)>,
    pub auto_showcase: bool,
    pub auto_breath_blink: bool,
    pub time: f32,
    gaze: GazeController,
    gaze_enabled: bool,
    dragging_handle: Option<usize>,
    dragging_ik: Option<bool>, // Some(true)=Left hand, Some(false)=Right hand
    gust_impulse: f32,
    last_frame_secs: Option<f64>,
}

impl Default for LivePreview {
    fn default() -> Self {
        Self {
            cache_key: (0, 0, 0),
            cache_generation: 0,
            canvas_w: 1.0,
            canvas_h: 1.0,
            metrics: FaceMetrics::default(),
            layers: Vec::new(),
            legs: [None; 2],
            pre_bind_metrics: FaceMetrics::default(),
            fit_video_pose: false,
            native_document: None,
            warp_lattice: WarpLattice3x3::default(),
            params: RigParams::default(),
            resolved: RigParams::default(),
            mixer: ParamMixer::default(),
            physics: PygmalionPhysicsEngine::default(),
            bindings: Default::default(),
            scope: None, binding_dirty:false, binding_changed:false,
            neutral_binding: Default::default(),
            overlays: OverlayOptions::default(),
            mesh_density: MeshDensity::Standard,
            mesh_started:None,folded:Vec::new(),vertex_tool:false,vertex_drag:None,undo_bindings:Vec::new(),redo_bindings:Vec::new(),binding_drag:false,
            last_stats: FrameAuditStats::default(),
            auto_showcase: true,
            auto_breath_blink: true,
            time: 0.0,
            gaze: GazeController::default(),
            gaze_enabled: true,
            dragging_handle: None,
            dragging_ik: None,
            gust_impulse: 0.0,
            last_frame_secs: None,
        }
    }
}

fn layer_signature(seg: &Segmentation, density: MeshDensity) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325 ^ (density as u64);
    for l in &seg.layers {
        hash ^= l.image_key() as u64;
        for b in l.name.as_bytes() {
            hash ^= *b as u64;
            hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
        }
        hash ^= (l.visible as u64) << 9
            | (l.group_visible() as u64) << 8
            | u64::from(l.preview_opacity())
            | ((l.blend_mode as u64) << 12)
            | ((l.clipping_mask as u64) << 16)
            | ((l.draw_order_offset as u16 as u64) << 20);
        hash ^= (l.hue_shift.to_bits() as u64)
            ^ (l.sat_scale.to_bits() as u64).rotate_left(7)
            ^ (l.val_scale.to_bits() as u64).rotate_left(13);
        for c in l.multiply_color.iter().chain(l.screen_color.iter()) {
            hash ^= c.to_bits() as u64;
            hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
        }
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

impl LivePreview {
    pub fn preview_parts(&self) -> impl Iterator<Item=(&str,PartGroup,usize,usize,bool)> {
        self.layers.iter().map(|l|(l._name.as_str(),l.group,l.vertices_uv.len(),l.triangles.len(),l.visible && l.opacity>0))
    }

    pub fn has_layers(&self) -> bool {
        !self.layers.is_empty()
    }

    pub fn clear_source(&mut self) {
        self.layers.clear();
        self.legs = [None; 2];
        self.metrics = FaceMetrics::default();
        self.restore_bindings(Default::default());
        self.invalidate();
    }

    pub fn invalidate(&mut self) {
        self.cache_generation = self.cache_generation.wrapping_add(1);
    }

    pub fn set_mesh_density(&mut self, density: MeshDensity) {
        if self.scope_density() != density {
            self.edit_binding().density=Some(density);
            if self.scope.is_none(){self.mesh_density=density;}
            self.invalidate();
        }
    }

    /// Inject a transient physics wind/shake gust (Cubism Physics Viewer impulse test).
    pub fn trigger_physics_gust(&mut self, dir: f32) {
        self.gust_impulse = (self.gust_impulse + dir * 24.0).clamp(-36.0, 36.0);
    }

    #[allow(dead_code)]
    pub fn metrics(&self) -> &FaceMetrics {
        &self.metrics
    }

    pub fn set_gaze_target(&mut self, x: f32, y: f32) {
        if self.gaze_enabled {
            self.gaze.set_target(x, y, Some(1.0));
        }
    }

    #[allow(dead_code)]
    pub fn clear_gaze(&mut self) {
        self.gaze.clear();
    }

    pub fn clear_gaze_target(&mut self) {
        self.gaze.clear();
    }

    pub fn is_dragging_deformer(&self) -> bool {
        self.dragging_handle.is_some() || self.dragging_ik.is_some() || self.vertex_drag.is_some()
    }

    pub fn gaze_active(&self) -> bool {
        self.gaze.active()
    }

    #[allow(dead_code)]
    pub fn set_gaze_enabled(&mut self, enabled: bool) {
        self.gaze_enabled = enabled;
        if !enabled {
            self.gaze.clear();
        }
    }

    pub fn set_expression(&mut self, preset: ExpressionPreset) {
        self.mixer.expression = preset;
    }

    pub fn set_lip_sync(&mut self, lip: LipSyncInput) {
        self.mixer.set_lip_sync(lip);
    }

    pub fn set_timeline_frame(&mut self, frame: Vec<(&str, f64)>) {
        self.metrics.pose_fit.update(self.fit_video_pose, &frame);
        if frame.is_empty() {
            self.mixer.clear_timeline();
        } else {
            self.mixer.set_timeline_frame(
                frame
                    .into_iter()
                    .map(|(id, val)| (id.to_owned(), val as f32))
                    .collect(),
            );
        }
    }

    pub fn set_face_capture_frame(&mut self, frame: Option<Vec<(String, f32)>>) {
        self.mixer.set_face_capture_frame(frame);
    }

    pub fn sync_segmentation(&mut self, ctx: &egui::Context, seg: &Arc<Segmentation>) {
        let sig = layer_signature(seg, self.mesh_density) ^ self.cache_generation;
        let key = (Arc::as_ptr(seg) as usize, seg.layers.len(), sig);
        if self.cache_key == key && !self.layers.is_empty() {
            // Signature includes visibility and opacity. Cached layers may be
            // reordered (eyelids) or absent (empty layers), so never zip here.
            return;
        }
        self.rebuild_layers(Some(ctx), seg);
        if self.scope.as_ref().is_some_and(|name|!self.layers.iter().any(|l|l._name==*name)){self.select_scope(None);}
        self.cache_key = key;
    }

    /// Load segmentation without an egui context (for headless `--audit-25d` verification).
    pub fn load_segmentation_headless(&mut self, seg: &Segmentation) {
        self.rebuild_layers(None, seg);
    }

    fn rebuild_layers(&mut self, ctx: Option<&egui::Context>, seg: &Segmentation) {
        let mut prior=std::mem::take(&mut self.layers);
        if (self.canvas_w,self.canvas_h)!=(seg.image.width() as f32,seg.image.height() as f32){prior.clear();}
        let cw = seg.image.width().max(1);
        let ch = seg.image.height().max(1);
        self.canvas_w = cw as f32;
        self.canvas_h = ch as f32;
        self.metrics = FaceMetrics { aspect: self.canvas_w / self.canvas_h, ..Default::default() };

        // Pass 1: find face bbox first so L/R side classification uses exact face centerline.
        // eye_blink::prepare cleans ghost eyes and merges stray brow pigment on scratch copies
        // for its 9 named input layers; seg itself stays untouched.
        let is_blink_input = |name: &str| {
            matches!(
                name,
                "face" | "eyewhite_left" | "eyelid_left" | "irides_left"
                    | "eyewhite_right" | "eyelid_right" | "irides_right"
                    | "eyebrow_L" | "eyebrow_R"
            )
        };
        let mut face_bbox: Option<(f32, f32, f32, f32)> = None;
        let mut face = None;
        let mut raw_bboxes: Vec<Option<(u32, u32, u32, u32)>> = vec![None; seg.layers.len()];
        let mut raw_images: Vec<RgbaImage> = Vec::with_capacity(seg.layers.len());
        for (idx, layer) in seg.layers.iter().enumerate() {
            if is_blink_input(&layer.name) {
                let rgba = seg.layer_image(idx);
                let bb = if layer.group_visible() { non_empty_bbox(&rgba) } else { None };
                if let Some((x0, y0, x1, y1)) = bb {
                    let low = layer.name.to_ascii_lowercase();
                    if low == "face" || low.contains("face_base") || layer.name.contains("脸_基础") || layer.name.contains("脸部") {
                        face_bbox = Some((
                            x0 as f32 / cw as f32,
                            y0 as f32 / ch as f32,
                            (x1 + 1) as f32 / cw as f32,
                            (y1 + 1) as f32 / ch as f32,
                        ));
                        if low == "face" && face.is_none() {
                            face = Some((idx, rgba.clone(), [x0, y0, x1, y1]));
                        }
                    }
                }
                raw_bboxes[idx] = bb;
                raw_images.push(rgba);
            } else {
                let low = layer.name.to_ascii_lowercase();
                if face_bbox.is_none() && (low.contains("face_base") || layer.name.contains("脸_基础") || layer.name.contains("脸部")) {
                    let rgba = seg.layer_image(idx);
                    if let Some((x0, y0, x1, y1)) = non_empty_bbox(&rgba) {
                        face_bbox = Some((
                            x0 as f32 / cw as f32,
                            y0 as f32 / ch as f32,
                            (x1 + 1) as f32 / cw as f32,
                            (y1 + 1) as f32 / ch as f32,
                        ));
                    }
                }
                raw_images.push(RgbaImage::new(1, 1));
            }
        }
        let face_cx = face_bbox.map_or(0.5, |(fx0, _, fx1, _)| 0.5 * (fx0 + fx1));
        let blinks = eye_blink::prepare(seg, &mut raw_images, &mut raw_bboxes);

        let mut eye_l_rect: Option<[f32; 4]> = None;
        let mut eye_r_rect: Option<[f32; 4]> = None;
        let mut mouth_rect: Option<[f32; 4]> = None;
        let mut neck_rect: Option<[f32; 4]> = None;
        let mut torso_rect: Option<[f32; 4]> = None;
        let mut arm_ul_rect: Option<[f32; 4]> = None;
        let mut arm_ur_rect: Option<[f32; 4]> = None;
        let mut arm_ll_rect: Option<[f32; 4]> = None;
        let mut arm_lr_rect: Option<[f32; 4]> = None;

        for (idx, layer) in seg.layers.iter().enumerate() {
            let hair=layer.name.to_ascii_lowercase().starts_with("hair_back");
            let reused=if hair{None}else{prior.iter().position(|l| l.texture.is_some()==ctx.is_some()&&layer.same_art(&l.art)).map(|i|prior.swap_remove(i))};
            let (crop,texture,nx0,ny0,nx1,ny1,geometry)=if let Some(c)=reused {
                (c.crop_rgba,c.texture,c.nx0,c.ny0,c.nx1,c.ny1,Some((c.grid,c.vertices_uv,c.triangles)))
            }else{
                // Only underpainting needs the full canvas. All other layers have
                // a lossless padded region with their original canvas position.
                let ([dx,dy],rgba)=if hair && let Some((fi,portrait,b))=&face && idx<*fi {
                    let mut pixels=seg.layer_image(idx);
                    hair_attachment::underpaint(&mut pixels,portrait,*b);
                    ([0,0],std::borrow::Cow::Owned(pixels))
                } else if is_blink_input(&layer.name) {
                    ([0,0],std::borrow::Cow::Borrowed(&raw_images[idx]))
                } else { seg.layer_region(idx) };
                let bbox = if is_blink_input(&layer.name) { raw_bboxes[idx] } else { None };
                let Some((x0,y0,x1,y1))=bbox.or_else(|| non_empty_bbox(&rgba)) else {continue;};
                let (x,y)=(dx+x0.saturating_sub(2),dy+y0.saturating_sub(2));
                let (right,bottom)=((dx+x1+3).min(cw),(dy+y1+3).min(ch));
                let crop=image::imageops::crop_imm(rgba.as_ref(),x-dx,y-dy,right-x,bottom-y).to_image();
                let texture=ctx.map(|c|{
                    let img=egui::ColorImage::from_rgba_unmultiplied([(right-x) as usize,(bottom-y) as usize],crop.as_raw());
                    c.load_texture(format!("live2d-{idx}-{}",layer.name),img,TextureOptions::LINEAR)
                });
                (crop,texture,x as f32/cw as f32,y as f32/ch as f32,right as f32/cw as f32,bottom as f32/ch as f32,None)
            };
            let bbox_cx = 0.5 * (nx0 + nx1);
            let bbox_cy = 0.5 * (ny0 + ny1);
            let explicit_group = self
                .bindings
                .parts
                .get(&layer.name)
                .and_then(|adj| adj.binding.as_deref())
                .and_then(PartGroup::from_binding_name);
            let mut group = explicit_group
                .unwrap_or_else(|| classify_part_with_pos(&layer.name, Some(bbox_cx), face_cx));
            if explicit_group.is_none()
                && let Some((fx0, fy0, fx1, fy1)) = face_bbox
            {
                let fw_est = (fx1 - fx0).max(0.06);
                let fh_est = (fy1 - fy0).max(0.06);
                // Body accessories (jacket straps, dress ruffles, capes below chin) belong to Torso, NOT Head!
                if group == PartGroup::Accessory && bbox_cy > fy1 + fh_est * 0.10 {
                    group = PartGroup::Torso;
                }
                // Guard oversized mis-segmented lip masks (e.g. wide cheek blend on chibi) from distorting cheeks
                if matches!(group, PartGroup::Mouth | PartGroup::MouthCavity) && (nx1 - nx0) > fw_est * 0.48 {
                    group = PartGroup::HeadBase;
                }
                // Guard oversized merged hidden-eyelid masks (spanning across nose bridge) from smearing face on blink
                if !layer.visible
                    && matches!(group, PartGroup::EyelidL | PartGroup::EyelidR)
                    && (nx1 - nx0) > fw_est * 0.54
                {
                    continue;
                }
            }

            let rect4 = [nx0, ny0, nx1, ny1];
            match group {
                PartGroup::HeadBase if face_bbox.is_none() => face_bbox = Some((nx0, ny0, nx1, ny1)),
                PartGroup::EyeWhiteL => eye_l_rect = Some(rect4),
                PartGroup::EyeWhiteR => eye_r_rect = Some(rect4),
                PartGroup::IrisL if eye_l_rect.is_none() => eye_l_rect = Some(rect4),
                PartGroup::IrisR if eye_r_rect.is_none() => eye_r_rect = Some(rect4),
                PartGroup::Mouth => mouth_rect = Some(rect4),
                PartGroup::Neck => neck_rect = Some(rect4),
                PartGroup::Torso if layer.name.to_ascii_lowercase().contains("top") || torso_rect.is_none() => {
                    torso_rect = Some(rect4);
                }
                PartGroup::ArmUpperL if arm_ul_rect.is_none_or(|r| ny1 - ny0 > r[3] - r[1]) => arm_ul_rect = Some(rect4),
                PartGroup::ArmUpperR if arm_ur_rect.is_none_or(|r| ny1 - ny0 > r[3] - r[1]) => arm_ur_rect = Some(rect4),
                PartGroup::ArmLowerL if arm_ll_rect.is_none_or(|r| ny1 - ny0 > r[3] - r[1]) => arm_ll_rect = Some(rect4),
                PartGroup::ArmLowerR if arm_lr_rect.is_none_or(|r| ny1 - ny0 > r[3] - r[1]) => arm_lr_rect = Some(rect4),
                _ => {}
            }

            // Part-aware adaptive grid resolution scaled by user MeshDensity preset
            let dscale = self.bindings.parts.get(&layer.name).and_then(|x|x.density).unwrap_or(self.mesh_density).scale();
            let (raw_gx, raw_gy, cluster) = match group {
                PartGroup::HeadBase => (14_usize, 16_usize, true),
                PartGroup::HairFront | PartGroup::HairSideL | PartGroup::HairSideR => (12, 14, true),
                PartGroup::HairBack => (14, 16, true),
                PartGroup::EyeWhiteL | PartGroup::EyeWhiteR | PartGroup::EyelidL | PartGroup::EyelidR => (8, 6, true),
                PartGroup::IrisL | PartGroup::IrisR | PartGroup::Mouth | PartGroup::MouthCavity => (6, 6, false),
                PartGroup::SkirtCloth | PartGroup::Tail => (10, 12, true),
                PartGroup::Legs => (8, 16, true),
                PartGroup::Torso | PartGroup::Collar | PartGroup::Neck => (10, 10, false),
                _ => (8, 10, false),
            };
            let gx = ((raw_gx as f32 * dscale).round() as usize).clamp(4, 24);
            let gy = ((raw_gy as f32 * dscale).round() as usize).clamp(4, 26);
            let grid=(gx,gy,cluster);
            let (vertices_uv,triangles)=if let Some((old,verts,tris))=geometry&&old==grid{(verts,tris)}else{build_adaptive_mesh(&crop,gx,gy,cluster)};

            self.layers.push(CachedLayer {
                id: layer.id.clone(),
                base_group: group,
                texture_uv: vertices_uv.clone(),
                keyforms: None,
                art:layer.clone(),grid,
                _name: layer.name.clone(),
                leg_side: usize::from(!detect_side(&layer.name, Some(bbox_cx), face_cx)),
                group,
                visible: layer.visible && layer.group_visible(),
                opacity: layer.preview_opacity(),
                texture,
                crop_rgba: crop,
                hair_root: None,
                nx0,
                ny0,
                nx1,
                ny1,
                vertices_uv,
                triangles,
            });
        }

        // Alpha contact changes only on a rebuild (art, opacity, visibility
        // or order). Both renderers can reuse it throughout a motion.
        for i in 0..self.layers.len() {
            self.layers[i].hair_root = hair_attachment::Root::find(
                &self.layers[i], &self.layers, self.canvas_w, self.canvas_h,
            );
        }

        // Ensure hidden closed-eyelid overlays draw right AFTER iris/sclera (never buried behind open eye white!)
        if let Some(last_eye_idx) = self
            .layers
            .iter()
            .rposition(|l| matches!(l.group, PartGroup::EyeWhiteL | PartGroup::EyeWhiteR | PartGroup::IrisL | PartGroup::IrisR))
        {
            let mut hidden_lids = Vec::new();
            let mut idx = 0;
            let mut adjusted_eye_idx = last_eye_idx;
            while idx < self.layers.len() {
                let is_hidden_lid = !self.layers[idx].visible
                    && matches!(self.layers[idx].group, PartGroup::EyelidL | PartGroup::EyelidR);
                if is_hidden_lid && idx < adjusted_eye_idx {
                    let lid = self.layers.remove(idx);
                    hidden_lids.push(lid);
                    adjusted_eye_idx = adjusted_eye_idx.saturating_sub(1);
                } else {
                    idx += 1;
                }
            }
            let insert_at = (adjusted_eye_idx + 1).min(self.layers.len());
            for (k, lid) in hidden_lids.into_iter().enumerate() {
                self.layers.insert(insert_at + k, lid);
            }
        }

        if let Some((fx0, fy0, fx1, fy1)) = face_bbox {
            let fw = (fx1 - fx0).max(0.06);
            let fh = (fy1 - fy0).max(0.06);
            let fcx = 0.5 * (fx0 + fx1);
            let fcy = 0.5 * (fy0 + fy1);
            let default_eye_l = [fcx + fw * 0.10, fy0 + fh * 0.36, fcx + fw * 0.42, fy0 + fh * 0.60];
            let default_eye_r = [fcx - fw * 0.42, fy0 + fh * 0.36, fcx - fw * 0.10, fy0 + fh * 0.60];
            let default_mouth = [fcx - fw * 0.12, fy0 + fh * 0.72, fcx + fw * 0.12, fy0 + fh * 0.84];
            let neck_pivot = neck_rect
                .map(|r| (0.5 * (r[0] + r[2]), r[3]))
                .unwrap_or((fcx, fy1 + fh * 0.04));
            let waist_y = torso_rect
                .map(|r| r[3])
                .unwrap_or((fy1 + fh * 2.1).min(0.62));
            let shoulder_l = arm_ul_rect
                .map(|r| (r[0] + (r[2] - r[0]) * 0.25, r[1] + (r[3] - r[1]) * 0.15))
                .unwrap_or((fcx + fw * 0.65, neck_pivot.1 + fh * 0.22));
            let shoulder_r = arm_ur_rect
                .map(|r| (r[2] - (r[2] - r[0]) * 0.25, r[1] + (r[3] - r[1]) * 0.15))
                .unwrap_or((fcx - fw * 0.65, neck_pivot.1 + fh * 0.22));
            let elbow_l = arm_ll_rect
                .map(|r| (r[0] + (r[2] - r[0]) * 0.30, r[1] + (r[3] - r[1]) * 0.10))
                .unwrap_or((shoulder_l.0 + fw * 0.32, shoulder_l.1 + fh * 1.1));
            let elbow_r = arm_lr_rect
                .map(|r| (r[2] - (r[2] - r[0]) * 0.30, r[1] + (r[3] - r[1]) * 0.10))
                .unwrap_or((shoulder_r.0 - fw * 0.32, shoulder_r.1 + fh * 1.1));

            self.metrics = FaceMetrics {
                center_x: fcx,
                center_y: fcy,
                width: fw,
                height: fh,
                neck_pivot,
                eye_l_rect: eye_l_rect.unwrap_or(default_eye_l),
                eye_r_rect: eye_r_rect.unwrap_or(default_eye_r),
                mouth_rect: mouth_rect.unwrap_or(default_mouth),
                shoulder_l,
                shoulder_r,
                elbow_l,
                elbow_r,
                waist_y,
                hip_y: (waist_y + 0.08).min(0.75),
                aspect: self.canvas_w / self.canvas_h,
                ..FaceMetrics::default()
            };
            self.physics.configure_for_anchors([fcx, fcy], [fw.min(0.24), fh.min(0.24)], waist_y);
        }
        self.metrics.bind_limbs(&self.layers);
        for (upper, lower, shoulder, elbow) in [
            (PartGroup::ArmUpperL,PartGroup::ArmLowerL,&mut self.metrics.shoulder_l,&mut self.metrics.elbow_l),
            (PartGroup::ArmUpperR,PartGroup::ArmLowerR,&mut self.metrics.shoulder_r,&mut self.metrics.elbow_r),
        ] {
            if let Some((y, joint))=lateral_elbow(&self.layers,upper,lower,self.canvas_w,self.canvas_h) {
                shoulder.1=y;
                *elbow=joint;
            }
        }
        self.metrics.blinks = blinks;
        self.metrics.aspect = self.canvas_w / self.canvas_h.max(1.0);
        self.pre_bind_metrics = self.metrics;
        self.bind_pose_fit();
        self.legs = std::array::from_fn(|side| legs::Chain::fit(&self.layers, side));
        self.fit_new_cavity(seg);
        self.reapply_native_meshes();
    }

    /// Advance animation clock, multi-input mixer, gaze, and XPBD physics.
    pub fn tick(&mut self, ctx: &egui::Context, external_driven: bool) {
        let now = ctx.input(|i| i.time);
        let dt = self
            .last_frame_secs
            .map_or(1.0 / 60.0, |prev| ((now - prev) as f32).clamp(1.0 / 240.0, 0.05));
        self.last_frame_secs = Some(now);
        self.step_simulation(dt, external_driven);
        crate::atelier::repaint(ctx);
    }

    /// Deterministic simulation step (used by both GUI `tick` and headless `--audit-25d`).
    pub fn step_simulation(&mut self, dt: f32, external_driven: bool) {
        let dt = dt.clamp(1.0 / 240.0, 0.05);
        self.time += dt;
        self.mixer.idle_breath_blink = self.auto_breath_blink;

        let gaze_vals = if !external_driven {
            self.gaze.step(dt)
        } else {
            None
        };

        let mut base = self.params.clone();
        if self.auto_showcase && !external_driven && gaze_vals.is_none() {
            // Smooth 9-direction figure-8 orbit covering all 9 keyform quadrants + subtle body & expression
            let t = self.time;
            base.angle_x = (t * 0.85).sin() * 28.0;
            base.angle_y = (t * 0.56).sin() * 22.0;
            base.angle_z = (t * 0.44).cos() * 9.0;
            base.body_angle_x = (t * 0.85 - 0.30).sin() * 5.5;
            base.body_angle_y = (t * 0.56 - 0.20).sin() * 3.0;
            base.body_angle_z = (t * 0.44 - 0.25).cos() * 3.0;
            base.eyeball_x = (t * 0.85).sin() * 0.72;
            base.eyeball_l_x = base.eyeball_x;
            base.eyeball_r_x = base.eyeball_x;
            base.eyeball_y = (t * 0.56).sin() * 0.55;
            base.mouth_open = ((t * 1.3).sin() * 0.5 + 0.5).powf(3.0) * 0.42;
            base.mouth_form = (t * 0.42).sin() * 0.35;
            // Sync display fields so UI readouts reflect showcase motion
            self.params.angle_x = base.angle_x;
            self.params.angle_y = base.angle_y;
            self.params.angle_z = base.angle_z;
            self.params.mouth_open = base.mouth_open;
        }

        self.resolved = self.mixer.resolve(&base, gaze_vals, self.time, external_driven);

        // Exponentially decay transient physics gust impulse
        let gust = self.gust_impulse;
        self.gust_impulse *= (-dt * 4.5).exp();
        if self.gust_impulse.abs() < 0.05 {
            self.gust_impulse = 0.0;
        }

        self.physics.step(
            dt,
            self.resolved.angle_x + gust,
            self.resolved.angle_y,
            self.resolved.angle_z + gust * 0.25,
            self.resolved.body_angle_x + gust * 0.2,
            self.resolved.body_angle_z,
        );
    }

    /// Paint the 2.5D character + any enabled professional visualization overlays into an egui viewport.
    /// Paint the 2.5D character + any enabled professional visualization overlays into an egui viewport.
    pub fn paint(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        zoom: f32,
        show_mesh: bool,
        show_deformer: bool,
    ) {
        let mut opts = self.overlays;
        opts.show_mesh = opts.show_mesh || show_mesh;
        opts.show_deformer = opts.show_deformer || show_deformer;
        self.paint_with_overlays(painter, rect, zoom, opts, None);
    }

    /// Explode *actual* cropped textures in draw order, then return to the
    /// exact composited image. This is an inspection tool, never job progress.
    pub fn reveal(&self,p:&egui::Painter,r:Rect,t:f32) {
        let n=self.layers.iter().filter(|l|l.visible&&l.opacity>0).count().max(1);
        let spread=(std::f32::consts::PI*t).sin().powi(2);
        let target=(t*n as f32).floor() as usize;
        for (idx,l) in self.layers.iter().filter(|l|l.visible&&l.opacity>0).enumerate(){
            let Some(texture)=&l.texture else{continue;};
            let ratio=(idx as f32+0.5)/n as f32-0.5;
            let drift=egui::vec2(r.width()*0.72,-r.height()*0.19)*ratio*spread;
            let rect=Rect::from_min_max(r.min+r.size()*egui::vec2(l.nx0,l.ny0)+drift,r.min+r.size()*egui::vec2(l.nx1,l.ny1)+drift);
            p.image(texture.id(),rect,Rect::from_min_max(Pos2::ZERO,Pos2::new(1.,1.)),Color32::from_white_alpha(l.opacity));
            if idx==target{
                p.rect_stroke(rect,2.,Stroke::new(1.3_f32,crate::theme::accent_lavender()),egui::StrokeKind::Outside);
                let title=format!("分层回放   {}/{}    {}",idx+1,n,l._name);
                let label=p.clip_rect().left_top()+egui::vec2(12.,12.);
                p.text(label,egui::Align2::LEFT_TOP,title,egui::FontId::proportional(13.),crate::theme::text_primary());
            }
        }
    }
    fn subject_bounds(&self)->Option<Rect>{
        self.layers.iter().filter(|l|l.visible&&l.opacity>0)
        .map(|l|Rect::from_min_max(egui::pos2(l.nx0,l.ny0),egui::pos2(l.nx1,l.ny1))).reduce(|a,b|a.union(b))
    }
    pub fn framed(&self,r:Rect,zoom:f32)->Rect{
        crate::atelier::fit(r,egui::vec2(self.canvas_w,self.canvas_h),self.subject_bounds(),zoom*0.94,egui::Vec2::ZERO)
    }
    /// Translate and scale the same frame used for drawing, editing and hit testing.
    pub fn portrait_rect(&self,r:Rect)->Rect{
        let base=self.framed(r,1.);
        let m=&self.metrics;
        let face=base.min+base.size()*egui::vec2(m.center_x,m.center_y);
        let target=base.size()*egui::vec2(m.width*1.58,m.height*1.8);
        let k=(r.width()/target.x).min(r.height()/target.y).clamp(1.,8.);
        Rect::from_center_size(r.center()+(r.center()-face)*k,r.size()*k)
    }

    pub fn paint_with_overlays(
        &mut self,
        painter: &egui::Painter,
        rect: Rect,
        zoom: f32,
        opts: OverlayOptions,
        ui_response: Option<&egui::Response>,
    ) {
        if self.layers.is_empty() {
            return;
        }
        let t0 = std::time::Instant::now();
        self.folded.clear();
        if !painter.ctx().input(|i|i.pointer.primary_down()){self.binding_drag=false;self.vertex_drag=None;self.dragging_handle=None;}
        let mut vertex_move=None;
        let shown=self.mesh_started.map(|s|((painter.ctx().input(|i|i.time)-s)/1.45).clamp(0.,1.) as f32).unwrap_or(1.);
        if shown>=1.||crate::atelier::reduce_motion(painter.ctx()){self.mesh_started=None;}
        let frame=self.framed(rect,zoom);
        let (draw_w,draw_h,origin)=(frame.width(),frame.height(),frame.min);
        let ax = (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
        let ay = (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
        let edits=self.edits(ax,ay);
        let warp_handles = self.warp_lattice.sample_handles(ax, ay);

        // Optional Spine / Live2D Onion-Skin Ghost Rest Pose behind active pose
        if opts.show_onion_skin {
            let ghost_color = Color32::from_rgba_unmultiplied(94, 234, 212, 46);
            for layer in &self.layers {
                if !layer.visible {
                    continue;
                }
                let Some(tex) = &layer.texture else {
                    continue;
                };
                let mut gmesh = Mesh::with_texture(tex.id());
                for &[u, v] in &layer.vertices_uv {
                    let cx = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                    let cy = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                    gmesh.vertices.push(egui::epaint::Vertex {
                        pos: Pos2::new(origin.x + cx * draw_w, origin.y + cy * draw_h),
                        uv: Pos2::new(u, v),
                        color: ghost_color,
                    });
                }
                for &[a, b, c] in &layer.triangles {
                    gmesh.add_triangle(a as u32, b as u32, c as u32);
                }
                painter.add(Shape::mesh(gmesh));
            }
        }

        let mut total_verts = 0_usize;
        let mut total_tris = 0_usize;
        let mut inverted_tris = 0_usize;
        let mut base_pose = Vec::new();

        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let Some(tex) = &layer.texture else {
                continue;
            };
            let show_cavity = layer.group == PartGroup::MouthCavity && self.resolved.mouth_open > 0.05;
            let show_eyelid = matches!(layer.group, PartGroup::EyelidL | PartGroup::EyelidR) && {
                let open = if layer.group == PartGroup::EyelidL {
                    self.resolved.eye_l_open
                } else {
                    self.resolved.eye_r_open
                };
                open < 0.54
            };
            let show_cheek = layer.group == PartGroup::Cheek && self.resolved.cheek_blush > 0.05;
            let show_tear = matches!(layer.group, PartGroup::TearL | PartGroup::TearR)
                && self.mixer.expression == ExpressionPreset::Sad;

            if !layer.visible && !show_cavity && !show_eyelid && !show_cheek && !show_tear {
                continue;
            }
            let alpha = if show_cavity {
                (((self.resolved.mouth_open - 0.05) / 0.28 * 255.0).clamp(0.0, 255.0)) as u8
            } else if show_eyelid && !layer.visible {
                let open = if layer.group == PartGroup::EyelidL {
                    self.resolved.eye_l_open
                } else {
                    self.resolved.eye_r_open
                };
                (((0.54 - open) / 0.34 * 255.0).clamp(0.0, 255.0)) as u8
            } else if show_cheek && !layer.visible {
                ((self.resolved.cheek_blush * 220.0).clamp(0.0, 220.0)) as u8
            } else if show_tear && !layer.visible {
                180
            } else if matches!(
                layer.group,
                PartGroup::IrisL | PartGroup::IrisR | PartGroup::EyeWhiteL | PartGroup::EyeWhiteR
            ) {
                let open = if matches!(layer.group, PartGroup::IrisL | PartGroup::EyeWhiteL) {
                    self.resolved.eye_l_open
                } else {
                    self.resolved.eye_r_open
                };
                // Smoothly fade open eye out completely before closed eyelid reaches full opacity
                let vis_mul = ((open - 0.18) / 0.28).clamp(0.0, 1.0);
                ((layer.opacity as f32) * vis_mul) as u8
            } else {
                layer.opacity
            };
            let alpha = if let Some(a) = eye_blink::alpha(layer.group, layer.visible, layer.opacity, &self.resolved, self.metrics.blinks) {
                (a * 255.0).round() as u8
            } else { alpha };
            if alpha == 0 {
                continue;
            }

            let tint = if opts.show_depth {
                depth_false_color(layer.group.depth_z(), alpha)
            } else {
                Color32::from_rgba_unmultiplied(255, 255, 255, alpha)
            };

            let mut mesh = Mesh::with_texture(tex.id());
            let mut screen_pts = Vec::with_capacity(layer.vertices_uv.len());

            let local=self.bindings.parts.get(&layer._name).map(|a|a.pose(ax,ay));
            self.automatic_pose(layer, &warp_handles, &mut base_pose);
            let tex_uvs = if layer.texture_uv.len() == base_pose.len() { &layer.texture_uv } else { &layer.vertices_uv };
            for (vi, ([px, py], &[tu, tv])) in base_pose.iter().zip(tex_uvs.iter()).enumerate() {
                let posed = (*px, *py);
                let rest_uv = layer.vertices_uv.get(vi).copied().unwrap_or([tu, tv]);
                let [u, v] = rest_uv;
                let (dx,dy)=edits.apply(layer,local.as_ref(),posed,rest_uv);
                let pos = Pos2::new(origin.x + dx * draw_w, origin.y + dy * draw_h);
                screen_pts.push(pos);
                let v_color = if opts.show_skeleton_weights {
                    let cx = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                    let cy = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                    weight_heatmap_color(
                        anatomical_skin_weight(layer.group, cx, cy, u, v, &self.metrics),
                        alpha,
                    )
                } else {
                    tint
                };
                mesh.vertices.push(egui::epaint::Vertex {
                    pos,
                    uv: Pos2::new(tu, tv),
                    color: v_color,
                });
            }

            total_verts += screen_pts.len();
            let mut layer_inverted: Vec<[usize; 3]> = Vec::new();
            for &[a, b, c] in &layer.triangles {
                let pa = screen_pts[a];
                let pb = screen_pts[b];
                let pc = screen_pts[c];
                // Screen Y is downward: CW (positive cross) is front-facing in rest grid
                let area2 = (pb.x - pa.x) * (pc.y - pa.y) - (pb.y - pa.y) * (pc.x - pa.x);
                if area2 <= 0.0 {
                    inverted_tris += 1;
                    layer_inverted.push([a, b, c]);
                }
                mesh.add_triangle(a as u32, b as u32, c as u32);
            }
            total_tris += layer.triangles.len();
            painter.add(Shape::mesh(mesh));

            if opts.show_mesh&&self.vertex_tool&&self.scope.as_ref()==Some(&layer._name)&&let Some(resp)=ui_response{
                let pointer=resp.interact_pointer_pos().or(resp.hover_pos());
                if let Some(pos)=pointer{
                    let pick=if resp.drag_started_by(egui::PointerButton::Primary){resp.ctx.input(|i|i.pointer.press_origin()).unwrap_or(pos)}else{pos};
                    if let Some((i,near))=screen_pts.iter().enumerate().min_by(|a,b|a.1.distance_sq(pick).total_cmp(&b.1.distance_sq(pick)))&&near.distance(pick)<12.{
                        painter.circle_stroke(*near,5.,Stroke::new(1.7_f32,crate::theme::accent_coral()));
                        if resp.drag_started_by(egui::PointerButton::Primary){self.vertex_drag=Some(layer.vertices_uv[i]);}
                    }
                    if resp.dragged_by(egui::PointerButton::Primary)&&let Some(uv)=self.vertex_drag{
                        let delta=resp.drag_delta();
                        vertex_move=Some((uv,[delta.x/((layer.nx1-layer.nx0)*draw_w).max(1.),delta.y/((layer.ny1-layer.ny0)*draw_h).max(1.)]));
                    }
                }
            }
            if !layer_inverted.is_empty(){self.folded.push((layer._name.clone(),layer_inverted.len()));}
            if opts.show_mesh && self.scope.as_ref().is_none_or(|n|*n==layer._name) {
                // Luminous Mint-Celadon precision adaptive ArtMesh wireframe
                let wire = Stroke::new(0.75_f32, Color32::from_rgba_unmultiplied(94, 234, 212, 108));
                if self.mesh_started.is_some()||self.scope.is_some() {
                    let count=(screen_pts.len() as f32*(shown*2.2).min(1.)).ceil() as usize;
                    for pt in screen_pts.iter().take(count){
                        painter.circle_filled(*pt,if self.scope.is_some(){2.0}else{1.15},crate::theme::accent_lavender());
                    }
                }
                let count=(layer.triangles.len() as f32*((shown-0.32)/0.68).clamp(0.,1.)).ceil() as usize;
                // Submit one batch per layer instead of locking the paint list
                // three times per triangle on each live preview frame.
                painter.extend(layer.triangles.iter().take(count).flat_map(|&[a,b,c]| {
                    [(a,b),(b,c),(c,a)].map(|(u,v)|Shape::line_segment([screen_pts[u],screen_pts[v]],wire))
                }));
                if !layer_inverted.is_empty() {
                    let red = Stroke::new(1.5_f32, Color32::from_rgb(251, 113, 133));
                    for [a, b, c] in layer_inverted {
                        painter.line_segment([screen_pts[a], screen_pts[b]], red);
                        painter.line_segment([screen_pts[b], screen_pts[c]], red);
                        painter.line_segment([screen_pts[c], screen_pts[a]], red);
                    }
                }
            }
        }

        // Overlay 2: Interactive 3x3 Warp Deformer Lattice (Warm Champagne-Gold Atelier Cage)
        if let Some((uv,delta))=vertex_move{
            self.auto_showcase=false;
            let kf=WarpLattice3x3::nearest_keyform(self.resolved.angle_x,self.resolved.angle_y);
            Self::shift_vertex(&mut self.edit_binding().lattice.keyform_deltas[kf],uv,delta);
        }
        if opts.show_deformer {
            let selected=self.scope.as_ref().and_then(|n|self.layers.iter().find(|l|&l._name==n));
            let [box_x0,box_y0,x1,y1]=selected.map_or(edits.bounds,|l|[l.nx0,l.ny0,l.nx1,l.ny1]);
            let fw=x1-box_x0;let fh=y1-box_y0;
            let mut pts=[Pos2::ZERO;9];
            let local=self.active_binding().pose(ax,ay);
            for (i,pt) in pts.iter_mut().enumerate(){
                let u=(i%3) as f32*0.5;let v=(i/3) as f32*0.5;
                let x=box_x0+fw*u;let y=box_y0+fh*v;
                let (dx,dy)=if let Some(layer)=selected{
                    let root=layer.hair_root;
                    let pose=self.deform_layer_vertex(layer,root,[x,y],[u,v],&warp_handles);
                    edits.apply(layer,Some(&local),pose,[u,v])
                }else{
                    let (dx,dy)=local.offset(u,v,fw,fh,self.canvas_w/self.canvas_h.max(1.));
                    (x+dx,y+dy)
                };
                *pt=Pos2::new(origin.x+dx*draw_w,origin.y+dy*draw_h);
            }
            // Interactive handle dragging for current 9-dir keyform
            if let Some(resp) = ui_response {
                if resp.drag_started_by(egui::PointerButton::Primary)
                    && self.vertex_drag.is_none() && self.dragging_ik.is_none()
                    && let Some(pos) = resp.interact_pointer_pos()
                {
                    self.dragging_handle = pts
                        .iter()
                        .enumerate()
                        .find(|(_, p)| p.distance(pos) <= 11.0)
                        .map(|(i, _)| i);
                }
                if resp.dragged_by(egui::PointerButton::Primary)
                    && let Some(h_idx) = self.dragging_handle
                {
                    let delta = resp.drag_delta();
                    let kf = WarpLattice3x3::nearest_keyform(self.resolved.angle_x, self.resolved.angle_y);
                    let handle=&mut self.edit_binding().lattice.keyform_deltas[kf][h_idx];
                    handle[0] =
                        (handle[0] + delta.x / (fw * draw_w).max(1.0))
                            .clamp(-0.35, 0.35);
                    handle[1] =
                        (handle[1] + delta.y / (fh * draw_h).max(1.0))
                            .clamp(-0.35, 0.35);
                    self.auto_showcase = false;
                }
                if resp.drag_stopped() {
                    self.dragging_handle = None;
                }
            }

            let cage = Stroke::new(1.5_f32, Color32::from_rgba_unmultiplied(245, 185, 113, 225));
            for row in 0..3 {
                painter.line_segment([pts[row * 3], pts[row * 3 + 1]], cage);
                painter.line_segment([pts[row * 3 + 1], pts[row * 3 + 2]], cage);
            }
            for col in 0..3 {
                painter.line_segment([pts[col], pts[col + 3]], cage);
                painter.line_segment([pts[col + 3], pts[col + 6]], cage);
            }
            for (idx, &p) in pts.iter().enumerate() {
                let active = self.dragging_handle == Some(idx);
                painter.circle_filled(
                    p,
                    if active { 6.0 } else { 4.2 },
                    if active {
                        Color32::from_rgb(94, 234, 212)
                    } else {
                        Color32::from_rgb(245, 185, 113)
                    },
                );
                painter.circle_stroke(
                    p,
                    if active { 7.5 } else { 5.2 },
                    Stroke::new(1.1_f32, Color32::from_rgb(22, 26, 34)),
                );
            }
            // Neck rotation deformer pivot crosshair
            let np = Pos2::new(
                origin.x + self.metrics.neck_pivot.0 * draw_w,
                origin.y + self.metrics.neck_pivot.1 * draw_h,
            );
            let pivot_col = Color32::from_rgb(74, 222, 168);
            painter.circle_stroke(np, 5.5, Stroke::new(1.5_f32, pivot_col));
            painter.line_segment([Pos2::new(np.x - 8.0, np.y), Pos2::new(np.x + 8.0, np.y)], Stroke::new(1.2_f32, pivot_col));
            painter.line_segment([Pos2::new(np.x, np.y - 8.0), Pos2::new(np.x, np.y + 8.0)], Stroke::new(1.2_f32, pivot_col));
        }

        // Overlay 3: Spine-Style Tapered Diamond Skeleton Hierarchy + Interactive 2-Bone Hand IK Handles
        if opts.show_skeleton_weights {
            let to_screen = |nx: f32, ny: f32| Pos2::new(origin.x + nx * draw_w, origin.y + ny * draw_h);
            let hip = to_screen(self.metrics.center_x, self.metrics.hip_y);
            let waist = to_screen(self.metrics.center_x, self.metrics.waist_y);
            let neck = to_screen(self.metrics.neck_pivot.0, self.metrics.neck_pivot.1);
            let head = to_screen(self.metrics.center_x, self.metrics.center_y);
            let sh_l = self.metrics.shoulder_l;
            let sh_r = self.metrics.shoulder_r;
            let el_l_rest = self.metrics.elbow_l;
            let el_r_rest = self.metrics.elbow_r;

            // Compute current posed elbows & hands from FK/IK angles
            let upper_l = (el_l_rest.0 - sh_l.0, el_l_rest.1 - sh_l.1);
            let upper_r = (el_r_rest.0 - sh_r.0, el_r_rest.1 - sh_r.1);
            let lower_l = (upper_l.0 * 0.78, upper_l.1 * 0.85);
            let lower_r = (upper_r.0 * 0.78, upper_r.1 * 0.85);

            let aspect = self.metrics.aspect;
            let pixel = |(x,y): (f32,f32)| (x*aspect,y);
            let rot_vec = |(vx, vy): (f32, f32), deg: f32| {
                let (s, c) = deg.to_radians().sin_cos();
                (vx * c - vy * s / aspect, vx * s * aspect + vy * c)
            };
            let u_l = rot_vec(upper_l, self.resolved.arm_l_angle);
            let el_l = (sh_l.0 + u_l.0, sh_l.1 + u_l.1);
            let f_l = rot_vec(lower_l, self.resolved.arm_l_angle + self.resolved.forearm_l_angle);
            let hand_l = (el_l.0 + f_l.0, el_l.1 + f_l.1);

            let u_r = rot_vec(upper_r, -self.resolved.arm_r_angle);
            let el_r = (sh_r.0 + u_r.0, sh_r.1 + u_r.1);
            let f_r = rot_vec(lower_r, -(self.resolved.arm_r_angle + self.resolved.forearm_r_angle));
            let hand_r = (el_r.0 + f_r.0, el_r.1 + f_r.1);

            let sh_l_s = to_screen(sh_l.0, sh_l.1);
            let sh_r_s = to_screen(sh_r.0, sh_r.1);
            let el_l_s = to_screen(el_l.0, el_l.1);
            let el_r_s = to_screen(el_r.0, el_r.1);
            let hand_l_s = to_screen(hand_l.0, hand_l.1);
            let hand_r_s = to_screen(hand_r.0, hand_r.1);

            // Interactive 2-Bone Analytical Hand IK dragging (Spine IK style!)
            if let Some(resp) = ui_response {
                if resp.drag_started()
                    && self.dragging_handle.is_none()
                    && let Some(pos) = resp.interact_pointer_pos()
                {
                    if hand_l_s.distance(pos) <= 14.0 {
                        self.dragging_ik = Some(true);
                    } else if hand_r_s.distance(pos) <= 14.0 {
                        self.dragging_ik = Some(false);
                    }
                }
                if resp.dragged()
                    && let Some(is_left) = self.dragging_ik
                    && let Some(pos) = resp.interact_pointer_pos()
                {
                    let target = (
                        ((pos.x - origin.x) / draw_w.max(1.0)).clamp(0.02, 0.98),
                        ((pos.y - origin.y) / draw_h.max(1.0)).clamp(0.05, 0.95),
                    );
                    if is_left {
                        let (a1, a2) = solve_two_bone_arm_ik(pixel(sh_l), pixel(el_l_rest), pixel(lower_l), pixel(target), true);
                        self.params.arm_l_angle = a1;
                        self.params.forearm_l_angle = a2;
                    } else {
                        let (a1, a2) = solve_two_bone_arm_ik(pixel(sh_r), pixel(el_r_rest), pixel(lower_r), pixel(target), false);
                        self.params.arm_r_angle = a1;
                        self.params.forearm_r_angle = a2;
                    }
                    self.auto_showcase = false;
                }
                if resp.drag_stopped() {
                    self.dragging_ik = None;
                }
            }

            let draw_spine_bone = |a: Pos2, b: Pos2, fill: Color32, stroke: Color32| {
                let d = b - a;
                let len = d.length();
                if len < 2.0 {
                    return;
                }
                let dir = d / len;
                let perp = egui::vec2(-dir.y, dir.x);
                let w = (len * 0.11).clamp(3.0, 7.5);
                let mid = a + dir * (len * 0.22);
                painter.add(Shape::convex_polygon(
                    vec![a, mid + perp * w, b, mid - perp * w],
                    fill,
                    Stroke::new(1.3_f32, stroke),
                ));
            };
            let bone_fill = Color32::from_rgba_unmultiplied(94, 234, 212, 70);
            let bone_stroke = Color32::from_rgb(94, 234, 212);
            for [a, b] in [
                [hip, waist],
                [waist, neck],
                [neck, head],
                [neck, sh_l_s],
                [neck, sh_r_s],
                [sh_l_s, el_l_s],
                [el_l_s, hand_l_s],
                [sh_r_s, el_r_s],
                [el_r_s, hand_r_s],
            ] {
                draw_spine_bone(a, b, bone_fill, bone_stroke);
            }
            for j in [hip, waist, neck, head, sh_l_s, sh_r_s, el_l_s, el_r_s] {
                painter.circle_filled(j, 3.8, Color32::from_rgb(245, 185, 113));
                painter.circle_stroke(j, 5.2, Stroke::new(1.2_f32, Color32::from_rgb(20, 24, 32)));
            }
            // Glowing draggable Hand IK Target rings
            for (h_pos, active, lbl) in [
                (hand_l_s, self.dragging_ik == Some(true), "IK-L"),
                (hand_r_s, self.dragging_ik == Some(false), "IK-R"),
            ] {
                let col = if active {
                    Color32::from_rgb(94, 234, 212)
                } else {
                    Color32::from_rgb(245, 185, 113)
                };
                painter.circle_stroke(h_pos, 8.5, Stroke::new(1.8_f32, col));
                painter.circle_filled(h_pos, 3.5, col);
                painter.text(
                    Pos2::new(h_pos.x, h_pos.y + 13.0),
                    egui::Align2::CENTER_TOP,
                    lbl,
                    egui::FontId::monospace(9.5),
                    col,
                );
            }
        }

        // Overlay 4: XPBD Physics Chains & Head Collider (Gold Pendulum Arcs)
        if opts.show_physics {
            let to_screen = |p: [f32; 2]| Pos2::new(origin.x + p[0] * draw_w, origin.y + p[1] * draw_h);
            // Draw head collision ellipse
            let col = self.physics.head_collider;
            let col_stroke = Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(94, 234, 212, 165));
            let segs = 28_usize;
            for i in 0..segs {
                let a0 = (i as f32 / segs as f32) * std::f32::consts::TAU;
                let a1 = ((i + 1) as f32 / segs as f32) * std::f32::consts::TAU;
                let p0 = to_screen([
                    col.center[0] + a0.cos() * col.radius[0],
                    col.center[1] + a0.sin() * col.radius[1],
                ]);
                let p1 = to_screen([
                    col.center[0] + a1.cos() * col.radius[0],
                    col.center[1] + a1.sin() * col.radius[1],
                ]);
                painter.line_segment([p0, p1], col_stroke);
            }
            // Draw XPBD chains in champagne-gold with mint roots
            let link_stroke = Stroke::new(2.0_f32, Color32::from_rgb(245, 185, 113));
            for chain in &self.physics.chains {
                for i in 0..chain.nodes.len().saturating_sub(1) {
                    let p0 = to_screen(chain.nodes[i].pos);
                    let p1 = to_screen(chain.nodes[i + 1].pos);
                    painter.line_segment([p0, p1], link_stroke);
                }
                for (i, node) in chain.nodes.iter().enumerate() {
                    let p = to_screen(node.pos);
                    painter.circle_filled(
                        p,
                        if i == 0 { 4.2 } else { 3.0 },
                        if i == 0 {
                            Color32::from_rgb(94, 234, 212)
                        } else {
                            Color32::from_rgb(245, 185, 113)
                        },
                    );
                }
            }
        }

        self.last_stats = FrameAuditStats {
            layer_count: self.layers.len(),
            vertex_count: total_verts,
            triangle_count: total_tris,
            inverted_triangles: inverted_tris,
            active_physics_chains: self.physics.chains.len(),
            frame_ms: t0.elapsed().as_secs_f32() * 1000.0,
        };
    }

    /// Headless software 2.5D textured triangle rasterizer (for deterministic `--audit-25d` visual checks).
    pub fn render_software_frame(&mut self, out_w: u32, out_h: u32, bg: [u8; 4]) -> (RgbaImage, FrameAuditStats) {
        self.render_software_view(out_w, out_h, bg, [0.0, 0.0, 1.0, 1.0])
    }

    pub(crate) fn mesh_bindings(&self) -> Vec<(&str, PartGroup)> {
        self.layers.iter().map(|l| (l._name.as_str(), l.group)).collect()
    }

    pub(crate) fn render_software_view(
        &mut self,
        out_w: u32,
        out_h: u32,
        bg: [u8; 4],
        [left, top, right, bottom]: [f32; 4],
    ) -> (RgbaImage, FrameAuditStats) {
        let scale = (out_w as f32 / (self.canvas_w * (right - left).max(1e-4)))
            .min(out_h as f32 / (self.canvas_h * (bottom - top).max(1e-4)))
            * 0.96;
        let draw_w = self.canvas_w * scale;
        let draw_h = self.canvas_h * scale;
        let ox = (out_w as f32 - draw_w * (left + right)) * 0.5;
        let oy = (out_h as f32 - draw_h * (top + bottom)) * 0.5;
        self.render_software_at(out_w, out_h, bg, (draw_w, draw_h, ox, oy))
    }

    fn render_software_at(
        &mut self,
        out_w: u32,
        out_h: u32,
        bg: [u8; 4],
        (draw_w, draw_h, ox, oy): (f32, f32, f32, f32),
    ) -> (RgbaImage, FrameAuditStats) {
        let t0 = std::time::Instant::now();
        let mut fb = RgbaImage::from_pixel(out_w, out_h, Rgba(bg));
        if self.layers.is_empty() {
            return (fb, FrameAuditStats::default());
        }
        let ax = (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
        let ay = (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
        let edits = self.edits(ax, ay);
        let warp_handles = self.warp_lattice.sample_handles(ax, ay);

        let mut total_verts = 0_usize;
        let mut total_tris = 0_usize;
        let mut pts: Vec<[f32; 4]> = Vec::new();
        let mut inverted_tris = 0_usize;
        let mut base_pose = Vec::new();

        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let show_cavity = layer.group == PartGroup::MouthCavity && self.resolved.mouth_open > 0.05;
            let eye_alpha = eye_blink::alpha(
                layer.group,
                layer.visible,
                layer.opacity,
                &self.resolved,
                self.metrics.blinks,
            );
            let show_cheek = layer.group == PartGroup::Cheek && self.resolved.cheek_blush > 0.05;
            let show_tear = matches!(layer.group, PartGroup::TearL | PartGroup::TearR)
                && self.mixer.expression == ExpressionPreset::Sad;
            if !layer.visible && !show_cavity && eye_alpha.is_none() && !show_cheek && !show_tear {
                continue;
            }
            let alpha_mul = if show_cavity {
                ((self.resolved.mouth_open - 0.05) / 0.28).clamp(0.0, 1.0)
            } else if let Some(alpha) = eye_alpha {
                alpha
            } else if show_cheek && !layer.visible {
                (self.resolved.cheek_blush * 0.85).clamp(0.0, 1.0)
            } else if show_tear && !layer.visible {
                0.70
            } else {
                layer.opacity as f32 / 255.0
            };
            if alpha_mul <= 0.004 {
                continue;
            }

            pts.clear();
            let local = self.bindings.parts.get(&layer._name).map(|a| a.pose(ax, ay));
            self.automatic_pose(layer, &warp_handles, &mut base_pose);
            let tex_uvs = if layer.texture_uv.len() == base_pose.len() {
                &layer.texture_uv
            } else {
                &layer.vertices_uv
            };
            for ([px, py], &[tu, tv]) in base_pose.iter().zip(tex_uvs.iter()) {
                let (dx, dy) = edits.apply(layer, local.as_ref(), (*px, *py), [tu, tv]);
                pts.push([ox + dx * draw_w, oy + dy * draw_h, tu, tv]);
            }
            total_verts += pts.len();
            for &[a, b, c] in &layer.triangles {
                let pa = pts[a];
                let pb = pts[b];
                let pc = pts[c];
                let area2 = (pb[0] - pa[0]) * (pc[1] - pa[1]) - (pb[1] - pa[1]) * (pc[0] - pa[0]);
                if area2 <= 0.0 {
                    inverted_tris += 1;
                    continue;
                }
                rasterize_textured_triangle(&mut fb, &layer.crop_rgba, pa, pb, pc, area2, alpha_mul);
            }
            total_tris += layer.triangles.len();
        }

        let stats = FrameAuditStats {
            layer_count: self.layers.len(),
            vertex_count: total_verts,
            triangle_count: total_tris,
            inverted_triangles: inverted_tris,
            active_physics_chains: self.physics.chains.len(),
            frame_ms: t0.elapsed().as_secs_f32() * 1000.0,
        };
        self.last_stats = stats;
        (fb, stats)
    }

    pub(crate) fn mesh_envelope(&self) -> Result<[f32; 4], String> {
        let ax = (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
        let ay = (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
        let handles = self.warp_lattice.sample_handles(ax, ay);
        let edits = self.edits(ax, ay);
        let mut rect = [f32::INFINITY, f32::INFINITY, f32::NEG_INFINITY, f32::NEG_INFINITY];
        let mut base_pose = Vec::new();
        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let local = self.bindings.parts.get(&layer._name).map(|a| a.pose(ax, ay));
            self.automatic_pose(layer, &handles, &mut base_pose);
            let tex_uvs = if layer.texture_uv.len() == base_pose.len() {
                &layer.texture_uv
            } else {
                &layer.vertices_uv
            };
            for ([px, py], &[tu, tv]) in base_pose.iter().zip(tex_uvs.iter()) {
                let (x, y) = edits.apply(layer, local.as_ref(), (*px, *py), [tu, tv]);
                if !x.is_finite() || !y.is_finite() {
                    return Err(format!("{} 的网格坐标无效", layer._name));
                }
                rect = [rect[0].min(x), rect[1].min(y), rect[2].max(x), rect[3].max(y)];
            }
        }
        if rect[2] <= rect[0] || rect[3] <= rect[1] {
            return Err("未找到可渲染的图层网格".into());
        }
        Ok(rect)
    }
}

fn rasterize_textured_triangle(
    fb: &mut RgbaImage,
    tex: &RgbaImage,
    a: [f32; 4],
    b: [f32; 4],
    c: [f32; 4],
    area2: f32,
    alpha_mul: f32,
) {
    let (fw, fh) = fb.dimensions();
    let (tw, th) = tex.dimensions();
    if tw == 0 || th == 0 || fw == 0 || fh == 0 || area2.abs() < 1e-4 {
        return;
    }
    let min_x = a[0].min(b[0]).min(c[0]).floor().clamp(0.0, (fw - 1) as f32) as u32;
    let max_x = a[0].max(b[0]).max(c[0]).ceil().clamp(0.0, (fw - 1) as f32) as u32;
    let min_y = a[1].min(b[1]).min(c[1]).floor().clamp(0.0, (fh - 1) as f32) as u32;
    let max_y = a[1].max(b[1]).max(c[1]).ceil().clamp(0.0, (fh - 1) as f32) as u32;
    let inv = 1.0 / area2;

    for y in min_y..=max_y {
        let py = y as f32 + 0.5;
        for x in min_x..=max_x {
            let px = x as f32 + 0.5;
            let w0 = ((b[0] - px) * (c[1] - py) - (b[1] - py) * (c[0] - px)) * inv;
            let w1 = ((c[0] - px) * (a[1] - py) - (c[1] - py) * (a[0] - px)) * inv;
            let w2 = 1.0 - w0 - w1;
            if w0 < -1e-4 || w1 < -1e-4 || w2 < -1e-4 {
                continue;
            }
            let u = (w0 * a[2] + w1 * b[2] + w2 * c[2]).clamp(0.0, 1.0);
            let v = (w0 * a[3] + w1 * b[3] + w2 * c[3]).clamp(0.0, 1.0);
            let tx = (u * (tw - 1) as f32).clamp(0.0, (tw - 1) as f32);
            let ty = (v * (th - 1) as f32).clamp(0.0, (th - 1) as f32);
            let tx0 = tx.floor() as u32;
            let ty0 = ty.floor() as u32;
            let tx1 = (tx0 + 1).min(tw - 1);
            let ty1 = (ty0 + 1).min(th - 1);
            let fx = tx - tx0 as f32;
            let fy = ty - ty0 as f32;

            let s00 = tex.get_pixel(tx0, ty0).0;
            let s10 = tex.get_pixel(tx1, ty0).0;
            let s01 = tex.get_pixel(tx0, ty1).0;
            let s11 = tex.get_pixel(tx1, ty1).0;

            if (s00[3] | s10[3] | s01[3] | s11[3]) == 0 {
                continue;
            }
            let bilerp = |ch: usize| -> f32 {
                let top = s00[ch] as f32 * (1.0 - fx) + s10[ch] as f32 * fx;
                let bot = s01[ch] as f32 * (1.0 - fx) + s11[ch] as f32 * fx;
                top * (1.0 - fy) + bot * fy
            };
            let sa = (bilerp(3) / 255.0) * alpha_mul;
            if sa <= 0.004 {
                continue;
            }
            let dst = fb.get_pixel_mut(x, y);
            if sa == 1.0 {
                *dst = Rgba([bilerp(0) as u8, bilerp(1) as u8, bilerp(2) as u8, 255]);
                continue;
            }
            let da = dst.0[3] as f32 / 255.0;
            let out_a = sa + da * (1.0 - sa);
            if out_a <= 1e-5 {
                continue;
            }
            for ch in 0..3 {
                let sc = bilerp(ch);
                let dc = dst.0[ch] as f32;
                dst.0[ch] = ((sc * sa + dc * da * (1.0 - sa)) / out_a).clamp(0.0, 255.0) as u8;
            }
            dst.0[3] = (out_a * 255.0).clamp(0.0, 255.0) as u8;
        }
    }
}

fn depth_false_color(z: f32, alpha: u8) -> Color32 {
    let t = ((z + 1.0) * 0.5).clamp(0.0, 1.0);
    let r = (40.0 + 215.0 * t) as u8;
    let g = (90.0 + 130.0 * (1.0 - (t - 0.5).abs() * 2.0)) as u8;
    let b = (240.0 - 180.0 * t) as u8;
    Color32::from_rgba_unmultiplied(r, g, b, alpha)
}

fn smoothstep01(t: f32) -> f32 {
    let x = t.clamp(0.0, 1.0);
    x * x * (3.0 - 2.0 * x)
}

/// Shared weights are evaluated in canvas coordinates, so adjoining textures
/// cannot choose different transforms for the same point on a joint collar.
fn limb_child_weight(point: (f32, f32), root: (f32, f32), middle: (f32, f32), end: (f32, f32), aspect: f32, branch: Option<bool>) -> f32 {
    let physical = |p: (f32, f32)| (p.0 * aspect, p.1);
    let point = physical(point);
    let distance = |a: (f32, f32), b: (f32, f32)| {
        let a = physical(a);
        let b = physical(b);
        let (dx, dy) = (b.0 - a.0, b.1 - a.1);
        let t = (((point.0 - a.0) * dx + (point.1 - a.1) * dy) / (dx * dx + dy * dy).max(1e-9)).clamp(0.0, 1.0);
        (point.0 - a.0 - t * dx).hypot(point.1 - a.1 - t * dy)
    };
    let parent = distance(root, middle);
    let child = distance(middle, end);
    let length = |a: (f32, f32), b: (f32, f32)| ((a.0 - b.0) * aspect).hypot(a.1 - b.1);
    let radius = (length(root, middle).min(length(middle, end)) * 0.40).max(0.008);
    let radial = (point.0 - middle.0 * aspect).hypot(point.1 - middle.1);
    // Inside the shared collar both textures have the same half-angle.
    // Outside it, each connected bone region uses a radial twist. A radial
    // twist preserves signed area, unlike a pointwise angular weight gradient.
    let transition = smoothstep01((radial - radius) / radius);
    let branch = if branch.unwrap_or(child < parent) { 1.0 } else { 0.0 };
    0.5 + (branch - 0.5) * transition
}

fn shoulder_skin_weight(point: (f32, f32), root: (f32, f32), middle: (f32, f32), aspect: f32) -> f32 {
    let length = ((middle.0 - root.0) * aspect).hypot(middle.1 - root.1).max(0.025);
    let distance = ((point.0 - root.0) * aspect).hypot(point.1 - root.1);
    let radius = length * 0.15;
    smoothstep01((distance - radius) / (radius * 1.5))
}

/// Real anatomical per-vertex skinning weight relative to measured `FaceMetrics` joint pivots.
fn anatomical_skin_weight(
    group: PartGroup,
    cx: f32,
    cy: f32,
    _u: f32,
    v: f32,
    m: &FaceMetrics,
) -> f32 {
    match group {
        // Hair & cloth sway chains: pinned smoothly at skull root / waist, free at tips/hem
        PartGroup::HairFront | PartGroup::HairSideL | PartGroup::HairSideR | PartGroup::HairBack => {
            let crown_y = m.center_y - m.height * 0.55;
            let span = (m.height * 2.2).max(0.12);
            let t_root = ((cy - crown_y) / span).clamp(0.0, 1.0);
            0.10 + 0.90 * smoothstep01((v * 0.65 + t_root * 0.35).clamp(0.0, 1.0))
        }
        PartGroup::SkirtCloth | PartGroup::Tail => {
            let span = (1.0 - m.waist_y).max(0.15) * 0.45;
            let t_waist = ((cy - m.waist_y) / span).clamp(0.0, 1.0);
            0.12 + 0.88 * smoothstep01((v * 0.60 + t_waist * 0.40).clamp(0.0, 1.0))
        }
        // Neck & Collar: bottom pinned to Torso/Body, top smoothly transitions to Head hinge
        PartGroup::Neck | PartGroup::Collar => {
            let h_neck = (m.height * 0.45).max(0.04);
            let t = ((m.neck_pivot.1 + h_neck * 0.35 - cy) / h_neck).clamp(0.0, 1.0);
            0.18 + 0.82 * smoothstep01(t)
        }
        // Rigid head features & face dome: high head weight, gently tapering at lower jawline
        PartGroup::HeadBase | PartGroup::Cheek => {
            let chin_dist = ((m.neck_pivot.1 - cy) / m.height.max(0.06)).clamp(0.0, 1.0);
            0.72 + 0.28 * smoothstep01(chin_dist * 1.4)
        }
        PartGroup::Nose
        | PartGroup::EyeWhiteL
        | PartGroup::EyeWhiteR
        | PartGroup::IrisL
        | PartGroup::IrisR
        | PartGroup::EyelidL
        | PartGroup::EyelidR
        | PartGroup::BrowL
        | PartGroup::BrowR
        | PartGroup::Mouth
        | PartGroup::MouthCavity
        | PartGroup::TearL
        | PartGroup::TearR
        | PartGroup::EarL
        | PartGroup::EarR => 0.96,
        // Upper arms: proximal shoulder socket blends smoothly with torso
        PartGroup::ArmUpperL => {
            shoulder_skin_weight((cx, cy), m.shoulder_l, m.elbow_l, m.aspect)
        }
        PartGroup::ArmUpperR => {
            shoulder_skin_weight((cx, cy), m.shoulder_r, m.elbow_r, m.aspect)
        }
        // Forearms & hands: proximal elbow ring blends smoothly with upper arm
        PartGroup::ArmLowerL | PartGroup::HandL => {
            let d = (cx - m.elbow_l.0).hypot(cy - m.elbow_l.1);
            let seg = (m.elbow_l.0 - m.shoulder_l.0).hypot(m.elbow_l.1 - m.shoulder_l.1).max(0.06);
            0.45 + 0.55 * smoothstep01(d / (seg * 0.40))
        }
        PartGroup::ArmLowerR | PartGroup::HandR => {
            let d = (cx - m.elbow_r.0).hypot(cy - m.elbow_r.1);
            let seg = (m.elbow_r.0 - m.shoulder_r.0).hypot(m.elbow_r.1 - m.shoulder_r.1).max(0.06);
            0.45 + 0.55 * smoothstep01(d / (seg * 0.40))
        }
        PartGroup::Torso | PartGroup::Accessory => {
            let upper = ((m.hip_y - cy) / m.hip_y.max(0.1)).clamp(0.0, 1.0);
            0.22 + 0.48 * smoothstep01(upper)
        }
        PartGroup::Legs => 0.15,
        PartGroup::LegUpperL | PartGroup::LegUpperR => {
            let i = usize::from(group == PartGroup::LegUpperR);
            ((cy - m.hips[i].1) / (m.knees[i].1 - m.hips[i].1).max(0.04)).clamp(0.0, 1.0)
        }
        PartGroup::LegLowerL | PartGroup::LegLowerR | PartGroup::FootL | PartGroup::FootR => {
            let i = usize::from(matches!(group, PartGroup::LegLowerR | PartGroup::FootR));
            ((cy - m.knees[i].1) / (m.ankles[i].1 - m.knees[i].1).max(0.04)).clamp(0.0, 1.0)
        }
    }
}

fn weight_heatmap_color(w: f32, alpha: u8) -> Color32 {
    let t = w.clamp(0.0, 1.0);
    let r = (50.0 + 205.0 * t) as u8;
    let g = (210.0 * (1.0 - (t - 0.45).abs() * 1.8).max(0.0)) as u8;
    let b = (230.0 * (1.0 - t)) as u8;
    Color32::from_rgba_unmultiplied(r, g, b, alpha)
}

/// Core 2.5D stereoscopic deformation: 3D facial ellipsoid projection + perspective division
/// + sclera-clipped binocular gaze + independent L/R curved blink + mouth visemes + XPBD chains
/// + 3x3 editable warp deformer + hierarchical body/limb transforms.
#[allow(clippy::too_many_arguments)]
pub fn deform_vertex_25d(
    x: f32,
    y: f32,
    _u: f32,
    v: f32,
    group: PartGroup,
    m: &FaceMetrics,
    p: &RigParams,
    phys: &PygmalionPhysicsEngine,
    warp_handles: &[[f32; 2]; 9],
) -> (f32, f32) {
    let ax = (p.angle_x / 30.0).clamp(-1.0, 1.0);
    let ay = (p.angle_y / 30.0).clamp(-1.0, 1.0);
    let az_rad = p.angle_z.to_radians() * 0.55;
    let bx = (p.body_angle_x / 10.0).clamp(-1.0, 1.0);
    let by = (p.body_angle_y / 10.0).clamp(-1.0, 1.0);
    let bz_rad = p.body_angle_z.to_radians() * 0.42;
    let breath = p.breath.clamp(0.0, 1.0);

    use PartGroup::*;
    let mut ox = x;
    let mut oy = y;
    let aspect = m.aspect.max(0.01);
    let rotate = |point: (f32, f32), joint: (f32, f32), angle: f32| {
        // Rotate in pixel space. Applying rotation to raw normalized UV coordinates
        // used to stretch a vertical limb when it became horizontal on tall canvases.
        let (sn, cs) = angle.to_radians().sin_cos();
        let dx = (point.0 - joint.0) * aspect;
        let dy = point.1 - joint.1;
        (joint.0 + (dx * cs - dy * sn) / aspect, joint.1 + dx * sn + dy * cs)
    };
    let translated = |px: f32, py: f32| {
        (px + p.move_x * m.torso_length() / aspect, py + p.move_y * m.torso_length())
    };
    let limb = |root: (f32, f32), middle: (f32, f32), end: (f32, f32), angles: (f32, f32), branch: Option<bool>, channel:usize| {
        let [root, middle] = m.pose_fit.pivots(channel, root, middle);
        let angles = m.pose_fit.corrected(channel, angles);
        // An inverse bind can be close to a full turn for folded source arms.
        // Keep the two original material patches rigid around their shared pivot
        // in absolute mode. This avoids winding a narrow cuff around the elbow.
        let blend = if m.pose_fit.active[channel] && let Some(child) = branch {
            if child { 1.0 } else { 0.0 }
        } else { limb_child_weight((x, y), root, middle, end, aspect, branch) };
        let child = rotate((x, y), middle, angles.1 * blend);
        // Keep the parent transform rigid. A distance-dependent shoulder turn
        // distorted narrow shoulder triangles and accidentally pinned a raised
        // forearm when it passed close to the shoulder. The shared root pivot
        // and the subsequent full torso transform provide the attachment.
        rotate(child, root, angles.0)
    };

    if matches!(group, LegUpperL | LegUpperR | LegLowerL | LegLowerR | FootL | FootR) {
        let side = usize::from(matches!(group, LegUpperR | LegLowerR | FootR));
        let angles = if side == 0 {
            (p.leg_l_angle, p.calf_l_angle)
        } else {
            (-p.leg_r_angle, -p.calf_r_angle)
        };
        let branch = if m.merged_legs[side] { None } else { Some(!matches!(group, LegUpperL | LegUpperR)) };
        (ox, oy) = limb(m.hips[side], m.knees[side], m.ankles[side], angles, branch, 2+side);
    } else if group != Legs {
        // Transform each arm as a rigid two-bone chain, attaching the shoulder
        // to the same torso transform used for the clothing at that point.
        let arm = match group {
            ArmUpperL | ArmLowerL | HandL => Some((m.shoulder_l, m.elbow_l,
                (p.arm_l_angle, p.forearm_l_angle))),
            ArmUpperR | ArmLowerR | HandR => Some((m.shoulder_r, m.elbow_r,
                (-p.arm_r_angle, -p.forearm_r_angle))),
            _ => None,
        };
        if let Some((root, middle, angles)) = arm {
            let side = usize::from(matches!(group, ArmUpperR | ArmLowerR | HandR));
            let [shoulder, elbow] = m.pose_fit.pivots(side, root, middle);
            let angles = m.pose_fit.corrected(side, angles);
            // Continuous position-only field shared by sleeve, forearm, cuff and hand:
            // points on the same canvas location rotate identically across layer boundaries.
            let dx = (elbow.0 - shoulder.0) * aspect;
            let dy = elbow.1 - shoulder.1;
            let length = dx.hypot(dy).max(0.001);
            let ex = (x - elbow.0) * aspect;
            let ey = y - elbow.1;
            let across = (ex * dx + ey * dy) / (length * ex.hypot(ey).max(0.38 * length));
            let elbow_weight = smoothstep01((0.5 + 0.5 * across).clamp(0.0, 1.0));
            let radius = ((x - shoulder.0) * aspect).hypot(y - shoulder.1);
            let shoulder_weight = smoothstep01((radius / (length * 0.68)).clamp(0.0, 1.0));
            let wrist = rotate((x, y), elbow, angles.1 * elbow_weight);
            (ox, oy) = rotate(wrist, shoulder, angles.0 * shoulder_weight);
        }
        let upper_w = ((m.hip_y - oy) / m.hip_y.max(0.1)).clamp(0.0, 1.15);
        let dx_body = ox - m.center_x;
        let body_yaw = (bx * 12.0).to_radians();
        let body_z = -dx_body * body_yaw.sin();
        let body_p = 1.0 + body_z * 0.45;
        ox = m.center_x + dx_body * body_yaw.cos() * body_p + bx * m.width * 0.08 * upper_w;
        oy -= by * m.height * 0.04 * upper_w;
        oy -= breath * 0.0045 * upper_w;

        if matches!(group, Torso | Collar) || arm.is_some() {
            ox += (ox - m.center_x) * breath * 0.015 * upper_w;
        }
        // Skirt / Cape / Ribbon XPBD flexible chain
        if group == PartGroup::SkirtCloth {
            let t_cloth = ((v - 0.12) / 0.88).clamp(0.0, 1.0);
            let (pdx, pdy) = phys.sample("cloth_skirt", t_cloth);
            ox += pdx * 0.95;
            oy += pdy * 0.55;
        } else if group == PartGroup::Tail {
            let t_tail = v.clamp(0.0, 1.0);
            let (pdx, pdy) = phys.sample("tail", t_tail);
            ox += pdx * 1.1;
            oy += pdy * 0.8;
        }

        // Subtle torso roll around hip pivot
        let rx = ox - m.center_x;
        let ry = oy - m.hip_y;
        let (s, c) = (bz_rad * upper_w.min(1.0)).sin_cos();
        ox = m.center_x + rx * c - ry * s;
        oy = m.hip_y + rx * s + ry * c;
    }

    // ------------------------------------------------------------------
    // 2. Neck smooth raised-cosine coupling (bridges torso <-> head without gap)
    // ------------------------------------------------------------------
    if group == PartGroup::Neck {
        let top_w = 0.5 * (1.0 + ((1.0 - v.clamp(0.0, 1.0)) * std::f32::consts::PI).cos());
        let follow = 1.0 - top_w; // 1.0 at top near chin, 0.0 at bottom near collar
        ox += ax * m.width * 0.06 * follow + p.head_pos_x * m.width * 0.08 * follow;
        oy -= ay * m.height * 0.045 * follow - p.head_pos_y * m.height * 0.06 * follow;
        let rx = ox - m.neck_pivot.0;
        let ry = oy - m.neck_pivot.1;
        let (s, c) = (az_rad * 0.45 * follow).sin_cos();
        ox = m.neck_pivot.0 + rx * c - ry * s;
        oy = m.neck_pivot.1 + rx * s + ry * c;
        return translated(ox, oy);
    }

    // ------------------------------------------------------------------
    // 3. True 3D Facial Ellipsoid + Perspective + Eye/Mouth Deformers + XPBD Hair
    // ------------------------------------------------------------------
    if group.is_head_group() {
        let fw = m.width;
        let fh = m.height;
        let dx0 = ox - m.center_x;
        let dy0 = oy - m.center_y;
        let u_face = (dx0 / (fw * 0.5)).clamp(-2.4, 2.4);
        let v_face = (dy0 / (fh * 0.5)).clamp(-2.4, 2.4);

        // 3a. Local feature deformation BEFORE 3D head projection (in canonical frontal face space)
        let mut lx = ox;
        let mut ly = oy;

        match group {
            PartGroup::EyeWhiteL | PartGroup::EyeWhiteR => {
                let (rect, open, smile) = if group == PartGroup::EyeWhiteL {
                    (m.eye_l_rect, p.eye_l_open, p.eye_l_smile)
                } else {
                    (m.eye_r_rect, p.eye_r_open, p.eye_r_smile)
                };
                let ecx = 0.5 * (rect[0] + rect[2]);
                let ecy = 0.5 * (rect[1] + rect[3]);
                let erx = (0.5 * (rect[2] - rect[0])).max(0.006);
                let ery = (0.5 * (rect[3] - rect[1])).max(0.005);
                let eu = ((lx - ecx) / erx).clamp(-1.3, 1.3);
                // Strictly monotonic vertical compression around arched close_y (d(ly)/dy >= 0.14 => 0 inverted tris!)
                let close_y = ecy + ery * (0.20 - 0.10 * (1.0 - eu * eu).max(0.0));
                let open_scale = 0.14 + 0.86 * open.clamp(0.0, 1.0);
                let smile_lift = smile * ery * 0.24 * (1.0 - 0.65 * eu * eu).max(0.0);
                let fit = m.blinks[usize::from(group == PartGroup::EyeWhiteR)];
                ly = fit.map_or(close_y + (ly - close_y) * open_scale, |b| b.compress(ly, open)) - smile_lift;
            }
            PartGroup::IrisL | PartGroup::IrisR => {
                let (rect, open, gaze_x, smile) = if group == PartGroup::IrisL {
                    (m.eye_l_rect, p.eye_l_open, p.eyeball_l_x, p.eye_l_smile)
                } else {
                    (m.eye_r_rect, p.eye_r_open, p.eyeball_r_x, p.eye_r_smile)
                };
                let ecx = 0.5 * (rect[0] + rect[2]);
                let ecy = 0.5 * (rect[1] + rect[3]);
                let erx = (0.5 * (rect[2] - rect[0])).max(0.006);
                let ery = (0.5 * (rect[3] - rect[1])).max(0.005);

                let open_clamped = open.clamp(0.0, 1.0);
                let fit = m.blinks[usize::from(group == PartGroup::IrisR)];
                let blink = if fit.is_some() { 0.0 } else { 1.0 - open_clamped };
                let motion = (gaze_x.abs() + p.eyeball_y.abs() + blink + smile).clamp(0.0, 1.0);
                if let Some(b) = fit {
                    ly = b.compress(ly, open_clamped);
                }
                if motion > 1e-4 {
                    // Expressive gaze travel scaled safely inside sclera bounds
                    lx += gaze_x.clamp(-1.0, 1.0) * erx * 0.34;
                    ly -= p.eyeball_y.clamp(-1.0, 1.0) * ery * 0.28 * if fit.is_some() { open_clamped } else { 1.0 };

                    // Monotonic blink compression
                    let close_y = ecy + ery * 0.18;
                    let open_scale = 0.18 + 0.82 * open_clamped;
                    if fit.is_none() {
                        ly = close_y + (ly - close_y) * open_scale;
                    }

                    // C^1 DIFFEOMORPHIC SCLERA CONTAINMENT: f(n) = n / (1 + n^4)^(1/4)
                    // Strictly monotonic (f'(n) > 0 everywhere => ZERO inverted triangles!) AND |f(n)| < 1 strictly!
                    let clip_rx = erx * 0.98;
                    let clip_ry = (ery * (0.24 + 0.74 * open_clamped) * (1.0 - smile * 0.20)).max(0.003);
                    let clip_cy = ecy + ery * 0.16 * (1.0 - open_clamped) - smile * ery * 0.10;
                    let nx = (lx - ecx) / clip_rx;
                    let ny = (ly - clip_cy) / clip_ry;
                    let sx = nx / (1.0 + nx.powi(4)).powf(0.25);
                    let sy = ny / (1.0 + ny.powi(4)).powf(0.25);
                    let blend = (motion * 1.4).clamp(0.0, 1.0);
                    let target_x = ecx + sx * clip_rx;
                    let target_y = clip_cy + sy * clip_ry;
                    lx += (target_x - lx) * blend;
                    ly += (target_y - ly) * blend;
                }
            }
            PartGroup::EyelidL | PartGroup::EyelidR => {
                let (rect, smile) = if group == PartGroup::EyelidL {
                    (m.eye_l_rect, p.eye_l_smile)
                } else {
                    (m.eye_r_rect, p.eye_r_smile)
                };
                let ecx = 0.5 * (rect[0] + rect[2]);
                let erx = (0.5 * (rect[2] - rect[0])).max(0.006);
                let ery = (0.5 * (rect[3] - rect[1])).max(0.005);
                let eu = ((lx - ecx) / erx).clamp(-1.2, 1.2);
                // Keep closed-eyelid patch crisp and intact; curve gently upward on happy/smile
                let arch = smile * 0.24 * ery * (1.0 - eu * eu).max(0.0);
                ly -= arch;
            }
            PartGroup::BrowL | PartGroup::BrowR => {
                let (rect, brow_y, brow_ang) = if group == PartGroup::BrowL {
                    (m.eye_l_rect, p.brow_l_y, p.brow_l_angle)
                } else {
                    (m.eye_r_rect, p.brow_r_y, p.brow_r_angle)
                };
                let bcx = 0.5 * (rect[0] + rect[2]);
                let bcy = rect[1] - fh * 0.08;
                let side_sign = if group == PartGroup::BrowL { 1.0 } else { -1.0 };
                let rot = (brow_ang * side_sign * 14.0).to_radians();
                let (s, c) = rot.sin_cos();
                let rx = lx - bcx;
                let ry = ly - bcy;
                lx = bcx + rx * c - ry * s;
                ly = bcy + rx * s + ry * c - brow_y * fh * 0.085;
            }
            PartGroup::Mouth | PartGroup::MouthCavity => {
                let mcx = 0.5 * (m.mouth_rect[0] + m.mouth_rect[2]);
                let m_top = m.mouth_rect[1];
                let mrx = (0.5 * (m.mouth_rect[2] - m.mouth_rect[0])).max(0.006);
                let mry = (0.5 * (m.mouth_rect[3] - m.mouth_rect[1])).max(0.004);
                let mu = ((lx - mcx) / mrx).clamp(-1.4, 1.4);

                let width_scale = 1.0
                    + p.vowel_i * 0.28
                    + p.vowel_e * 0.16
                    + p.vowel_a * 0.12
                    - p.vowel_u * 0.26
                    - p.vowel_o * 0.18
                    + p.mouth_form * 0.14;
                let open_h = p.mouth_open * (1.0 + p.vowel_a * 0.35 + p.vowel_o * 0.42 - p.vowel_i * 0.32);

                lx = mcx + (lx - mcx) * width_scale.clamp(0.66, 1.38);
                let corner_curve = -p.mouth_form * mry * 0.85 * (mu * mu).min(1.4);
                // Anchor vertical opening at upper lip edge so opening expands downward toward chin, never up into nose
                ly = m_top + (ly - m_top) * (1.0 + open_h * 0.92) + corner_curve;
            }
            PartGroup::HeadBase => {
                let cheek_zone = (1.0 - (v_face - 0.35).abs() * 1.4).clamp(0.0, 1.0);
                lx += u_face.signum() * p.cheek_puff * fw.min(0.24) * 0.04 * cheek_zone;
                let jaw_zone = v_face.clamp(0.0, 1.0);
                lx += p.jaw_shift * fw.min(0.24) * 0.035 * jaw_zone;
                // Artist-grade 3/4 cheek contour tuck & jawline turn sculpt (C^inf smooth, Jacobian > 0.85 everywhere)
                let turn_n = (p.angle_x / 30.0).clamp(-1.0, 1.0);
                if turn_n.abs() > 1e-4 {
                    let eff = fw.min(0.24);
                    // Far-side outer cheek gently contours inward while chin point leads slightly into the turn
                    let cheek_env = (-((v_face - 0.30) * 1.35).powi(2)).exp();
                    let rim_pull = (1.0 - (-u_face * u_face * 0.9).exp()) * cheek_env;
                    let far_weight = 0.5 * (1.0 - (u_face * turn_n * 1.8).tanh());
                    lx -= u_face.signum() * turn_n.abs() * far_weight * rim_pull * eff * 0.048;
                    let chin_env = (-(u_face * 1.25).powi(2)).exp() * jaw_zone;
                    lx += turn_n * chin_env * eff * 0.042;
                }
            }
            _ => {}
        }

        // 3b. Diffeomorphic C^inf Gaussian 3D Facial Dome + Chin-Anchored Pitch + Rest-Normalized Perspective
        // Scale effective skull depth safely for both standard anime and 2.5-head chibi proportions!
        let eff_w = fw.min(0.24);
        let eff_h = fh.min(0.24);
        let rdx = lx - m.center_x;
        let rdy = ly - m.center_y;
        let u_e = rdx / (eff_w * 0.68);
        let v_e = rdy / (eff_h * 0.68);
        // Smooth C^inf Gaussian dome: bounded derivative guarantees zero back-face mesh folding at ±30°!
        let dome = (-0.38 * (u_e * u_e + v_e * v_e)).exp();
        let rz = eff_w.min(eff_h * 1.15) * 0.54;

        // Smoothly taper 3D rigid depth near chin/lower draped hair so head NEVER detaches from neck/collar!
        let chin_y = m.center_y + fh * 0.42;
        let crown_weight = (1.0 - ((ly - chin_y) / (eff_h * 0.80)).clamp(0.0, 1.0)).powi(2);

        // Per-part anatomical 3D depth Z (positive = closer to camera, negative = behind skull)
        let z_rest = match group {
            PartGroup::Nose => rz * 1.32,
            PartGroup::HairFront => {
                let bang_front = (1.0 - (v_face + 0.30).abs() * 0.45).clamp(0.25, 1.0);
                rz * (0.24 + 0.68 * dome * bang_front) * (0.25 + 0.75 * crown_weight)
            }
            PartGroup::HairSideL | PartGroup::HairSideR => rz * (0.16 + 0.42 * dome) * (0.20 + 0.80 * crown_weight),
            PartGroup::BrowL | PartGroup::BrowR => rz * (0.86 + 0.24 * dome),
            PartGroup::EyeWhiteL | PartGroup::EyeWhiteR | PartGroup::EyelidL | PartGroup::EyelidR | PartGroup::TearL | PartGroup::TearR => {
                rz * (0.80 + 0.24 * dome)
            }
            PartGroup::IrisL | PartGroup::IrisR => rz * (0.84 + 0.24 * dome),
            PartGroup::Mouth | PartGroup::MouthCavity => rz * (0.88 + 0.22 * dome),
            PartGroup::HeadBase | PartGroup::Cheek => rz * (0.14 + 0.60 * dome) * (0.30 + 0.70 * crown_weight),
            PartGroup::EarL | PartGroup::EarR => -rz * 0.30,
            PartGroup::Accessory => rz * (0.48 + 0.30 * dome) * crown_weight,
            PartGroup::HairBack => {
                // Upper skull back hair counter-parallaxes cleanly; lower shoulder hair stays anchored for XPBD sway!
                -rz * 0.36 * crown_weight
            }
            _ => 0.0,
        };

        // True 3D pitch (X-axis) then yaw (Y-axis) rotation around 3D head center
        let yaw = (p.angle_x * 0.78).to_radians();
        let pitch = (p.angle_y * 0.66).to_radians();
        let (sy, cy) = yaw.sin_cos();
        let (sp, cp) = pitch.sin_cos();

        // Chin-anchored pitch: facial features move over the dome while bottom chin rim stays connected to neck!
        let pitch_z = if matches!(group, PartGroup::HeadBase | PartGroup::HairBack | PartGroup::HairFront) {
            z_rest * (0.35 + 0.65 * crown_weight)
        } else {
            z_rest
        };
        let y1 = rdy * cp - pitch_z * sp;
        let z1 = rdy * sp + z_rest * cp;
        let x2 = rdx * cy + z1 * sy;
        let z2 = -rdx * sy + z1 * cy;

        // Rest-normalized perspective projection:
        // Neutral pose (yaw=0, pitch=0): z2 == z_rest => persp_rel == 1.0 (exact identity!).
        // During turn: near eye enlarges subtly, far eye foreshortens authentically!
        let focal = (eff_w * 3.55) / (1.0 + p.perspective_boost * 0.35).clamp(0.55, 1.6);
        let denom_rest = (focal - z_rest).max(focal * 0.55);
        let denom_now = (focal - z2).max(focal * 0.55);
        let persp_rel = denom_rest / denom_now;

        ox = m.center_x + x2 * persp_rel;
        oy = m.center_y + y1 * persp_rel;

        // Subtle ear tuck on far side (smooth, zero mesh kink)
        if matches!(group, PartGroup::EarL | PartGroup::EarR) {
            let is_far_ear = (group == PartGroup::EarL && ax > 0.0) || (group == PartGroup::EarR && ax < 0.0);
            if is_far_ear {
                ox -= ax * eff_w * 0.05;
            }
        }

        // 3d. Apply editable 3x3 Warp Deformer lattice (9-direction sculpted overrides)
        let wu = ((x - (m.center_x - fw * 1.15)) / (fw * 2.30)).clamp(0.0, 1.0);
        let wv = ((y - (m.center_y - fh * 1.15)) / (fh * 2.30)).clamp(0.0, 1.0);
        let (wdx, wdy) = WarpLattice3x3::eval_warp(warp_handles, wu, wv);
        ox += wdx * eff_w;
        oy += wdy * eff_h;

        // 3e. 9-DOF spatial head translation (`head_pos_x/y/z`)
        ox += p.head_pos_x * eff_w * 0.14;
        oy += p.head_pos_y * eff_h * 0.12;
        if p.head_pos_z.abs() > 1e-4 {
            let z_scale = 1.0 + p.head_pos_z * 0.08;
            ox = m.center_x + (ox - m.center_x) * z_scale;
            oy = m.center_y + (oy - m.center_y) * z_scale;
        }

        // 3f. Multi-segment XPBD Physics Chains (crown pinned, tips flow in S-waves!)
        match group {
            PartGroup::HairFront => {
                let t_tip = ((v - 0.34) / 0.66).clamp(0.0, 1.0);
                let (pdx, pdy) = phys.sample("hair_front", t_tip);
                ox += pdx * 0.85;
                oy += pdy * 0.45;
            }
            PartGroup::HairSideL => {
                let t_tip = ((v - 0.18) / 0.82).clamp(0.0, 1.0);
                let (pdx, pdy) = phys.sample("hair_side_l", t_tip);
                ox += pdx * 0.95;
                oy += pdy * 0.55;
            }
            PartGroup::HairSideR => {
                let t_tip = ((v - 0.18) / 0.82).clamp(0.0, 1.0);
                let (pdx, pdy) = phys.sample("hair_side_r", t_tip);
                ox += pdx * 0.95;
                oy += pdy * 0.55;
            }
            PartGroup::HairBack => {
                let t_tip = ((v - 0.18) / 0.82).clamp(0.0, 1.0);
                let blend_l = ((x - (m.center_x - fw * 0.4)) / (fw * 0.8)).clamp(0.0, 1.0);
                let (ldx, ldy) = phys.sample("hair_back_l", t_tip);
                let (rdx_p, rdy_p) = phys.sample("hair_back_r", t_tip);
                ox += (rdx_p * (1.0 - blend_l) + ldx * blend_l) * 0.95;
                oy += (rdy_p * (1.0 - blend_l) + ldy * blend_l) * 0.55;
            }
            PartGroup::EarL => {
                let (pdx, pdy) = phys.sample("ear_l", 1.0 - v);
                ox += pdx * 0.7;
                oy += pdy * 0.7;
            }
            PartGroup::EarR => {
                let (pdx, pdy) = phys.sample("ear_r", 1.0 - v);
                ox += pdx * 0.7;
                oy += pdy * 0.7;
            }
            _ => {}
        }

        // 3g. Head Angle Z rotation cleanly around anatomical neck pivot
        let (px, py) = m.neck_pivot;
        let rx = ox - px;
        let ry = oy - py;
        let (s, c) = az_rad.sin_cos();
        ox = px + rx * c - ry * s;
        oy = py + rx * s + ry * c;
    }

    translated(ox, oy)
}

/// Analytical 2-bone Spine-style Arm IK solver (Law of Cosines).
/// Returns `(arm_angle_deg, forearm_angle_deg)` matching `deform_vertex_25d` sign conventions.
pub fn solve_two_bone_arm_ik(
    shoulder: (f32, f32),
    elbow_rest: (f32, f32),
    lower_rest: (f32, f32),
    target: (f32, f32),
    is_left: bool,
) -> (f32, f32) {
    let wrap_pi = |mut r: f32| {
        while r > std::f32::consts::PI {
            r -= std::f32::consts::TAU;
        }
        while r < -std::f32::consts::PI {
            r += std::f32::consts::TAU;
        }
        r
    };
    let u0 = (elbow_rest.0 - shoulder.0, elbow_rest.1 - shoulder.1);
    let l1 = (u0.0 * u0.0 + u0.1 * u0.1).sqrt().max(1e-4);
    let l2 = (lower_rest.0 * lower_rest.0 + lower_rest.1 * lower_rest.1).sqrt().max(1e-4);
    let tv = (target.0 - shoulder.0, target.1 - shoulder.1);
    let raw_dist = (tv.0 * tv.0 + tv.1 * tv.1).sqrt();
    let min_d = (l1 - l2).abs() + 1e-4;
    let max_d = (l1 + l2) - 1e-4;
    let dist = raw_dist.clamp(min_d, max_d);
    let theta_t = tv.1.atan2(tv.0);

    let cos_alpha = ((l1 * l1 + dist * dist - l2 * l2) / (2.0 * l1 * dist)).clamp(-1.0, 1.0);
    let alpha = cos_alpha.acos();
    let cos_gamma = ((l1 * l1 + l2 * l2 - dist * dist) / (2.0 * l1 * l2)).clamp(-1.0, 1.0);
    let bend = std::f32::consts::PI - cos_gamma.acos();

    // Viewer's right (character Left) bends forearm inward (+bend); viewer's left (character Right) bends inward (-bend).
    let (theta_u, theta_f) = if is_left {
        (theta_t - alpha, theta_t - alpha + bend)
    } else {
        (theta_t + alpha, theta_t + alpha - bend)
    };

    let theta_rest_u = u0.1.atan2(u0.0);
    let theta_rest_l = lower_rest.1.atan2(lower_rest.0);
    let raw_d1 = wrap_pi(theta_u - theta_rest_u).to_degrees();
    let raw_d2 = wrap_pi((theta_f - theta_rest_l) - (theta_u - theta_rest_u)).to_degrees();

    let sign = if is_left { 1.0 } else { -1.0 };
    ((raw_d1 * sign).clamp(-85.0, 85.0), (raw_d2 * sign).clamp(-125.0, 125.0))
}

// An outstretched arm has a vertical seam, unlike a hanging sleeve. Match the
// builder by placing the elbow at the median of the two overlapping alpha masks.
fn lateral_elbow(
    layers: &[CachedLayer], upper: PartGroup, lower: PartGroup,
    width: f32, height: f32,
) -> Option<(f32, (f32, f32))> {
    let largest = |group| layers.iter().filter(|part| part.group == group)
        .max_by_key(|part| u64::from(part.crop_rgba.width()) * u64::from(part.crop_rgba.height()));
    let (u, l) = (largest(upper)?, largest(lower)?);
    let overlap = u.ny1.min(l.ny1) - u.ny0.max(l.ny0);
    if overlap <= 0.65 * (u.ny1 - u.ny0).max(l.ny1 - l.ny0) {return None;}
    let origin = |p: &CachedLayer| ((p.nx0 * width).round() as u32,(p.ny0 * height).round() as u32);
    let ((ux,uy),(lx,ly)) = (origin(u), origin(l));
    let left=ux.max(lx);
    let top=uy.max(ly);
    let right=(ux+u.crop_rgba.width()).min(lx+l.crop_rgba.width());
    let bottom=(uy+u.crop_rgba.height()).min(ly+l.crop_rgba.height());
    if left>=right || top>=bottom {return None;}
    let mut cols=vec![0usize;(right-left) as usize];
    let mut rows=vec![0usize;(bottom-top) as usize];
    let mut total=0;
    for y in top..bottom {
        for x in left..right {
            if u.crop_rgba.get_pixel(x-ux,y-uy)[3]>127 && l.crop_rgba.get_pixel(x-lx,y-ly)[3]>127 {
                cols[(x-left) as usize]+=1;
                rows[(y-top) as usize]+=1;
                total+=1;
            }
        }
    }
    let span=|a:&[usize]| a.iter().rposition(|n|*n>0).unwrap_or(0)-a.iter().position(|n|*n>0).unwrap_or(0);
    if total<=40 || span(&rows)<=2*span(&cols).max(1) {return None;}
    let median=|bins:&[usize]| {
        let mut count=0;
        bins.iter().position(|&n| {count+=n;count>total/2}).unwrap_or(0) as f32
    };
    Some((u.ny0+0.35*(u.ny1-u.ny0), ((left as f32+median(&cols))/width,(top as f32+median(&rows))/height)))
}

#[test]
fn raised_arm_uses_shared_vertical_seam() {
    let dir=tempfile::tempdir().unwrap();
    for (name,left,right) in [("arm_upper_L",60,89),("arm_lower_L",81,117)] {
        let mut img=RgbaImage::new(128,96);
        for x in left..right {for y in 24..56 {img.put_pixel(x,y,Rgba([182,121,72,255]));}}
        img.save(dir.path().join(format!("{name}.png"))).unwrap();
    }
    let mut view=LivePreview::default();
    view.load_segmentation_headless(&Segmentation::import_png_folder(dir.path()).unwrap());
    assert!((view.metrics.elbow_l.0*128.-85.).abs()<1.);
    assert!((view.metrics.elbow_l.1*96.-40.).abs()<1.);
}

fn non_empty_bbox(img: &RgbaImage) -> Option<(u32, u32, u32, u32)> {
    let (w, h) = img.dimensions();
    let mut min_x = w;
    let mut min_y = h;
    let mut max_x = 0_u32;
    let mut max_y = 0_u32;
    let mut found = false;
    for y in 0..h {
        for x in 0..w {
            if img.get_pixel(x, y).0[3] > 4 {
                found = true;
                if x < min_x {
                    min_x = x;
                }
                if y < min_y {
                    min_y = y;
                }
                if x > max_x {
                    max_x = x;
                }
                if y > max_y {
                    max_y = y;
                }
            }
        }
    }
    found.then_some((min_x, min_y, max_x, max_y))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn neutral_pose_is_identity() {
        let p = RigParams::default();
        let phys = PygmalionPhysicsEngine::default();
        let m = FaceMetrics::default();
        let handles = [[0.0; 2]; 9];
        let (dx, dy) = deform_vertex_25d(0.48, 0.18, 0.5, 0.5, PartGroup::HeadBase, &m, &p, &phys, &handles);
        assert!((dx - 0.48).abs() < 1e-4, "dx={dx}");
        assert!((dy - 0.18).abs() < 1e-4, "dy={dy}");
    }

    #[test]
    fn ellipsoid_3d_turn_produces_true_parallax_and_far_eye_foreshortening() {
        let mut p = RigParams::default();
        p.angle_x = 30.0;
        let phys = PygmalionPhysicsEngine::default();
        let m = FaceMetrics::default();
        let handles = [[0.0; 2]; 9];

        let (nose_x, _) = deform_vertex_25d(m.center_x, m.center_y, 0.5, 0.5, PartGroup::Nose, &m, &p, &phys, &handles);
        let (face_x, _) = deform_vertex_25d(m.center_x, m.center_y, 0.5, 0.5, PartGroup::HeadBase, &m, &p, &phys, &handles);
        let (back_x, _) = deform_vertex_25d(m.center_x, m.center_y, 0.5, 0.6, PartGroup::HairBack, &m, &p, &phys, &handles);
        assert!(nose_x > face_x, "nose ({nose_x}) must protrude further right than face ({face_x})");
        assert!(back_x < m.center_x, "back hair ({back_x}) must counter-parallax left behind skull");

        // Far eye (right side of screen = EyeWhiteL) should have narrower horizontal span than near eye (EyeWhiteR)
        let (l0, _) = deform_vertex_25d(m.eye_l_rect[0], 0.165, 0.0, 0.5, PartGroup::EyeWhiteL, &m, &p, &phys, &handles);
        let (l1, _) = deform_vertex_25d(m.eye_l_rect[2], 0.165, 1.0, 0.5, PartGroup::EyeWhiteL, &m, &p, &phys, &handles);
        let (r0, _) = deform_vertex_25d(m.eye_r_rect[0], 0.165, 0.0, 0.5, PartGroup::EyeWhiteR, &m, &p, &phys, &handles);
        let (r1, _) = deform_vertex_25d(m.eye_r_rect[2], 0.165, 1.0, 0.5, PartGroup::EyeWhiteR, &m, &p, &phys, &handles);
        let far_w = (l1 - l0).abs();
        let near_w = (r1 - r0).abs();
        assert!(far_w < near_w, "3D perspective must foreshorten far eye ({far_w}) < near eye ({near_w})");
    }

    #[test]
    fn iris_is_strictly_clipped_inside_sclera_at_extreme_gaze_and_blink() {
        let mut p = RigParams::default();
        p.eyeball_l_x = 1.0;
        p.eyeball_y = 1.0;
        p.eye_l_open = 0.25;
        let phys = PygmalionPhysicsEngine::default();
        let m = FaceMetrics::default();
        let handles = [[0.0; 2]; 9];
        // Extreme iris corner
        let (ix, iy) = deform_vertex_25d(m.eye_l_rect[2], m.eye_l_rect[1], 1.0, 0.0, PartGroup::IrisL, &m, &p, &phys, &handles);
        assert!(ix <= m.eye_l_rect[2] + 1e-4, "iris escaped right sclera edge: {ix} > {}", m.eye_l_rect[2]);
        assert!(iy >= m.eye_l_rect[1] - 1e-4, "iris escaped top sclera edge: {iy} < {}", m.eye_l_rect[1]);
    }

    #[test]
    fn bilingual_and_52_slot_classifier_separates_all_parts() {
        assert_eq!(classify_part_with_pos("01_后发_HairBack", Some(0.5), 0.5), PartGroup::HairBack);
        assert_eq!(classify_part_with_pos("34_左眼白_EyeWhite_Left", Some(0.55), 0.5), PartGroup::EyeWhiteL);
        assert_eq!(classify_part_with_pos("33_右眼白_EyeWhite_Right", Some(0.45), 0.5), PartGroup::EyeWhiteR);
        assert_eq!(classify_part_with_pos("05_脖子_Neck", Some(0.5), 0.5), PartGroup::Neck);
        assert_eq!(classify_part_with_pos("Lash_Upper_Right", Some(0.45), 0.5), PartGroup::EyelidR);
        assert_eq!(classify_part_with_pos("skirt_hem_L", Some(0.55), 0.5), PartGroup::SkirtCloth);
    }

    #[test]
    fn rig_groups_use_complete_part_names() {
        assert_eq!(classify_part_with_pos("forearm_R",None,0.5),PartGroup::ArmLowerR);
        assert_eq!(classify_part_with_pos("tear_L",None,0.5),PartGroup::TearL);
        assert_eq!(classify_part_with_pos("ear_L",None,0.5),PartGroup::EarL);
    }

    #[test]
    fn nine_direction_poses_produce_zero_inverted_triangles() {
        let mut img = RgbaImage::new(128, 192);
        for y in 20..160 {
            for x in 32..96 {
                img.put_pixel(x, y, Rgba([180, 140, 220, 255]));
            }
        }
        let dir = tempfile::tempdir().unwrap();
        img.save(dir.path().join("face.png")).unwrap();
        let seg = Segmentation::import_png_folder(dir.path()).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        preview.auto_showcase = false;
        preview.auto_breath_blink = false;
        for ax in [-30.0_f32, -15.0, 0.0, 15.0, 30.0] {
            for ay in [-30.0_f32, -15.0, 0.0, 15.0, 30.0] {
                preview.params.angle_x = ax;
                preview.params.angle_y = ay;
                preview.step_simulation(1.0 / 60.0, true);
                let (_, stats) = preview.render_software_frame(128, 192, [0, 0, 0, 0]);
                assert_eq!(
                    stats.inverted_triangles, 0,
                    "inverted triangles at ({ax}, {ay}): {}",
                    stats.inverted_triangles
                );
            }
        }
    }

    #[test]
    fn adaptive_mesh_compacts_snaps_silhouette_without_inversions() {
        // Circular oval mask inside 96x96 crop: corners are fully transparent
        let mut crop = RgbaImage::new(96, 96);
        for y in 0..96_u32 {
            for x in 0..96_u32 {
                let dx = (x as f32 - 48.0) / 36.0;
                let dy = (y as f32 - 48.0) / 40.0;
                if dx * dx + dy * dy <= 1.0 {
                    crop.put_pixel(x, y, Rgba([220, 190, 175, 255]));
                }
            }
        }
        let (verts, tris) = build_adaptive_mesh(&crop, 10, 10, true);
        assert!(!tris.is_empty());
        // Compaction removes unused transparent corner vertices (< 11*11 = 121)
        assert!(verts.len() < 121, "expected active compaction, got {}", verts.len());
        for t in &tris {
            assert!(
                tri_area2_uv(&verts, *t) > 1e-6,
                "triangle {t:?} inverted after silhouette snap & Laplacian relax"
            );
        }
    }

    #[test]
    fn anatomical_skin_weight_reflects_joint_falloff() {
        let m = FaceMetrics::default();
        let w_shoulder = anatomical_skin_weight(PartGroup::ArmUpperL, m.shoulder_l.0, m.shoulder_l.1, 0.5, 0.0, &m);
        let w_bicep = anatomical_skin_weight(PartGroup::ArmUpperL, m.elbow_l.0, m.elbow_l.1, 0.5, 1.0, &m);
        assert!(w_bicep > w_shoulder + 0.4, "arm weight must ramp from shoulder ({w_shoulder}) to distal ({w_bicep})");

        let w_neck_bot = anatomical_skin_weight(PartGroup::Neck, m.neck_pivot.0, m.neck_pivot.1 + m.height * 0.3, 0.5, 1.0, &m);
        let w_neck_top = anatomical_skin_weight(PartGroup::Neck, m.neck_pivot.0, m.neck_pivot.1 - m.height * 0.2, 0.5, 0.0, &m);
        assert!(w_neck_top > w_neck_bot + 0.4, "neck weight must blend from torso ({w_neck_bot}) to head ({w_neck_top})");
    }

    #[test]
    fn cubism_warp_mirror_and_corner_synthesis_are_exact() {
        let mut lat = WarpLattice3x3::default();
        // Edit Left keyform (idx 3): shift top-left handle (0) by (+0.12, -0.05)
        lat.keyform_deltas[3][0] = [0.12, -0.05];
        // Edit Up keyform (idx 1): shift top-center handle (1) by (0.0, -0.08)
        lat.keyform_deltas[1][1] = [0.0, -0.08];
        lat.mirror_left_to_right();
        // Mirroring Left (3) -> Right (5) flips col 0 -> col 2 and negates dx
        assert!((lat.keyform_deltas[5][2][0] - (-0.12)).abs() < 1e-5);
        assert!((lat.keyform_deltas[5][2][1] - (-0.05)).abs() < 1e-5);

        lat.synthesize_corners();
        // Up-Left corner (0) = Left (3) + Up (1) - Center (4)
        assert!((lat.keyform_deltas[0][0][0] - 0.12).abs() < 1e-5);
        assert!((lat.keyform_deltas[0][1][1] - (-0.08)).abs() < 1e-5);
        // Up-Right corner (2) = Right (5) + Up (1) - Center (4)
        assert!((lat.keyform_deltas[2][2][0] - (-0.12)).abs() < 1e-5);
        assert!((lat.keyform_deltas[2][1][1] - (-0.08)).abs() < 1e-5);
    }

    #[test]
    fn spine_two_bone_arm_ik_reaches_reachable_target() {
        let sh_l = (0.58_f32, 0.34_f32);
        let el_l = (0.62_f32, 0.48_f32);
        let upper = (el_l.0 - sh_l.0, el_l.1 - sh_l.1);
        let lower = (upper.0 * 0.78, upper.1 * 0.85);
        let target = (0.56_f32, 0.50_f32);
        let (a1, a2) = solve_two_bone_arm_ik(sh_l, el_l, lower, target, true);
        let rot = |(vx, vy): (f32, f32), deg: f32| {
            let (s, c) = deg.to_radians().sin_cos();
            (vx * c - vy * s, vx * s + vy * c)
        };
        let u = rot(upper, a1);
        let f = rot(lower, a1 + a2);
        let hand = (sh_l.0 + u.0 + f.0, sh_l.1 + u.1 + f.1);
        let err = ((hand.0 - target.0).powi(2) + (hand.1 - target.1).powi(2)).sqrt();
        assert!(err < 1e-3, "IK hand ({hand:?}) missed target ({target:?}) by {err}");
    }
}
