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

use std::sync::Arc;

use eframe::egui::{self, Color32, Mesh, Pos2, Rect, Shape, Stroke, TextureHandle, TextureOptions};
use image::{Rgba, RgbaImage};

mod mesh_document;
mod eye_blink;
mod mouth_fit;
mod pose_fit;
mod hair_attachment;
mod subdivision;
#[cfg(test)]
mod mesh_document_tests;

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
#[derive(Clone, Debug)]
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
}

/// Real-time visualization overlay flags (Section 24).
#[derive(Clone, Copy, Debug, Default)]
pub struct OverlayOptions {
    pub show_mesh: bool,
    pub show_deformer: bool,
    pub show_skeleton_weights: bool,
    pub show_physics: bool,
    pub show_depth: bool,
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

struct CachedLayer {
    id: String,
    _name: String,
    group: PartGroup,
    base_group: PartGroup,
    visible: bool,
    opacity: u8,
    texture: Option<TextureHandle>,
    /// CPU RGBA crop kept for headless software rasterizer & accurate alpha culling
    crop_rgba: RgbaImage,
    /// Normalized `[0..1]` bbox in canvas coordinates
    nx0: f32,
    ny0: f32,
    nx1: f32,
    ny1: f32,
    /// Active-compacted, silhouette-conforming adaptive vertex coordinates `(u, v) in [0..1]`
    vertices_uv: Vec<[f32; 2]>,
    texture_uv: Vec<[f32; 2]>,
    keyforms: Option<mesh_document::Keyforms>,
    /// Active triangle indices `(a, b, c)` referencing `vertices_uv`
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
    pre_bind_metrics: FaceMetrics,
    pub fit_video_pose: bool,
    layers: Vec<CachedLayer>,
    native_document: Option<serde_json::Value>,
    /// Base/manual parameters (edited by 9-dir pad, sliders, or showcase)
    pub params: RigParams,
    /// Resolved output parameters after mixing Timeline + FaceCapture + Gaze + Expression + LipSync + Idle
    pub resolved: RigParams,
    pub mixer: ParamMixer,
    pub physics: PygmalionPhysicsEngine,
    pub warp_lattice: WarpLattice3x3,
    pub overlays: OverlayOptions,
    pub last_stats: FrameAuditStats,
    pub auto_showcase: bool,
    pub auto_breath_blink: bool,
    pub time: f32,
    gaze: GazeController,
    gaze_enabled: bool,
    dragging_handle: Option<usize>,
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
            pre_bind_metrics: FaceMetrics::default(),
            fit_video_pose: false,
            layers: Vec::new(),
            native_document: None,
            params: RigParams::default(),
            resolved: RigParams::default(),
            mixer: ParamMixer::default(),
            physics: PygmalionPhysicsEngine::default(),
            warp_lattice: WarpLattice3x3::default(),
            overlays: OverlayOptions::default(),
            last_stats: FrameAuditStats::default(),
            auto_showcase: true,
            auto_breath_blink: true,
            time: 0.0,
            gaze: GazeController::default(),
            gaze_enabled: true,
            dragging_handle: None,
            last_frame_secs: None,
        }
    }
}

fn layer_signature(seg: &Segmentation) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for l in &seg.layers {
        for b in l.name.as_bytes() {
            hash ^= *b as u64;
            hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
        }
        hash ^= (l.visible as u64) << 9 | (l.group_visible() as u64) << 8 | l.preview_opacity() as u64;
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

impl LivePreview {
    pub fn has_layers(&self) -> bool {
        !self.layers.is_empty()
    }

    pub fn invalidate(&mut self) {
        self.cache_generation = self.cache_generation.wrapping_add(1);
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
        self.dragging_handle.is_some()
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
        let sig = layer_signature(seg) ^ self.cache_generation;
        let key = (Arc::as_ptr(seg) as usize, seg.layers.len(), sig);
        if self.cache_key == key && !self.layers.is_empty() {
            // Rebuild can omit empty layers or change draw order. The signature
            // already covers visibility and opacity, so a positional zip is unsafe.
            return;
        }
        self.rebuild_layers(Some(ctx), seg);
        self.cache_key = key;
    }

    /// Load segmentation without an egui context (for headless `--audit-25d` verification).
    pub fn load_segmentation_headless(&mut self, seg: &Segmentation) {
        self.rebuild_layers(None, seg);
    }

    fn rebuild_layers(&mut self, ctx: Option<&egui::Context>, seg: &Segmentation) {
        self.layers.clear();
        self.metrics = FaceMetrics::default();
        let cw = seg.image.width().max(1);
        let ch = seg.image.height().max(1);
        self.canvas_w = cw as f32;
        self.canvas_h = ch as f32;

        // Pass 1: find face bbox first so L/R side classification uses exact face centerline
        let mut face_bbox: Option<(f32, f32, f32, f32)> = None;
        let mut raw_bboxes: Vec<Option<(u32, u32, u32, u32)>> = Vec::with_capacity(seg.layers.len());
        let mut raw_images: Vec<RgbaImage> = Vec::with_capacity(seg.layers.len());

        for (idx, layer) in seg.layers.iter().enumerate() {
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
                }
            }
            raw_bboxes.push(bb);
            raw_images.push(rgba);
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
            let Some((x0, y0, x1, y1)) = raw_bboxes[idx] else {
                continue;
            };
            let rgba = &raw_images[idx];
            let pad = 2_u32;
            let px0 = x0.saturating_sub(pad);
            let py0 = y0.saturating_sub(pad);
            let px1 = (x1 + pad).min(cw - 1);
            let py1 = (y1 + pad).min(ch - 1);
            let sub_w = (px1 - px0 + 1) as usize;
            let sub_h = (py1 - py0 + 1) as usize;

            let mut crop = RgbaImage::new(sub_w as u32, sub_h as u32);
            let mut pixels = Vec::with_capacity(sub_w * sub_h * 4);
            for y in py0..=py1 {
                for x in px0..=px1 {
                    let p = *rgba.get_pixel(x, y);
                    crop.put_pixel(x - px0, y - py0, p);
                    pixels.extend_from_slice(&p.0);
                }
            }

            let texture = ctx.map(|c| {
                let color_image = egui::ColorImage::from_rgba_unmultiplied([sub_w, sub_h], &pixels);
                c.load_texture(
                    format!("live2d-v3-{idx}-{}-{}", layer.name, self.cache_generation),
                    color_image,
                    TextureOptions::LINEAR,
                )
            });

            let nx0 = px0 as f32 / cw as f32;
            let ny0 = py0 as f32 / ch as f32;
            let nx1 = (px1 + 1) as f32 / cw as f32;
            let ny1 = (py1 + 1) as f32 / ch as f32;
            let bbox_cx = 0.5 * (nx0 + nx1);
            let bbox_cy = 0.5 * (ny0 + ny1);
            let mut group = classify_part_with_pos(&layer.name, Some(bbox_cx), face_cx);
            if let Some((fx0, fy0, fx1, fy1)) = face_bbox {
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
                PartGroup::ArmUpperL => arm_ul_rect = Some(rect4),
                PartGroup::ArmUpperR => arm_ur_rect = Some(rect4),
                PartGroup::ArmLowerL => arm_ll_rect = Some(rect4),
                PartGroup::ArmLowerR => arm_lr_rect = Some(rect4),
                _ => {}
            }

            // Part-aware adaptive grid resolution: denser on high-curvature & deforming parts
            let (gx, gy, cluster) = match group {
                PartGroup::HeadBase => (14_usize, 16_usize, true),
                PartGroup::HairFront | PartGroup::HairSideL | PartGroup::HairSideR => (12, 14, true),
                PartGroup::HairBack => (14, 16, true),
                PartGroup::EyeWhiteL | PartGroup::EyeWhiteR | PartGroup::EyelidL | PartGroup::EyelidR => (8, 6, true),
                PartGroup::IrisL | PartGroup::IrisR | PartGroup::Mouth | PartGroup::MouthCavity => (6, 6, false),
                PartGroup::SkirtCloth | PartGroup::Tail => (10, 12, true),
                PartGroup::Torso | PartGroup::Collar | PartGroup::Neck => (10, 10, false),
                _ => (8, 10, false),
            };
            let (mut vertices_uv, mut triangles) = build_adaptive_mesh(&crop, gx, gy, cluster);
            if matches!(group, PartGroup::ArmUpperL | PartGroup::ArmUpperR
                | PartGroup::ArmLowerL | PartGroup::ArmLowerR | PartGroup::HandL | PartGroup::HandR
                | PartGroup::LegUpperL | PartGroup::LegUpperR | PartGroup::LegLowerL | PartGroup::LegLowerR) {
                subdivision::subdivide(&mut vertices_uv, &mut triangles, 3);
            }

            self.layers.push(CachedLayer {
                id: layer.id.clone(),
                _name: layer.name.clone(),
                group,
                base_group: group,
                visible: layer.visible,
                opacity: layer.preview_opacity(),
                texture,
                crop_rgba: crop,
                nx0,
                ny0,
                nx1,
                ny1,
                texture_uv: vertices_uv.clone(),
                vertices_uv,
                keyforms: None,
                triangles,
            });
        }

        self.fit_new_cavity(seg);
        self.reapply_native_meshes();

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
                blinks,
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
                ..FaceMetrics::default()
            };
            self.physics.configure_for_anchors([fcx, fcy], [fw.min(0.24), fh.min(0.24)], waist_y);
        }
        self.metrics.aspect = self.canvas_w / self.canvas_h;
        self.pre_bind_metrics = self.metrics;
        self.metrics.bind_limbs(&self.layers);
        self.bind_pose_fit();
    }

    /// Advance animation clock, multi-input mixer, gaze, and XPBD physics.
    pub fn tick(&mut self, ctx: &egui::Context, external_driven: bool) {
        let now = ctx.input(|i| i.time);
        let dt = self
            .last_frame_secs
            .map_or(1.0 / 60.0, |prev| ((now - prev) as f32).clamp(1.0 / 240.0, 0.05));
        self.last_frame_secs = Some(now);
        self.step_simulation(dt, external_driven);
        ctx.request_repaint();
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

        self.physics.step(
            dt,
            self.resolved.angle_x,
            self.resolved.angle_y,
            self.resolved.angle_z,
            self.resolved.body_angle_x,
            self.resolved.body_angle_z,
        );
    }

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
        let scale = (rect.width() / self.canvas_w).min(rect.height() / self.canvas_h) * zoom * 0.94;
        let draw_w = self.canvas_w * scale;
        let draw_h = self.canvas_h * scale;
        let origin = Pos2::new(
            rect.center().x - draw_w * 0.5,
            rect.center().y - draw_h * 0.5,
        );

        let ax = (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
        let ay = (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
        let warp_handles = self.warp_lattice.sample_handles(ax, ay);

        let mut total_verts = 0_usize;
        let mut total_tris = 0_usize;
        let mut inverted_tris = 0_usize;

        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let Some(tex) = &layer.texture else {
                continue;
            };
            let show_cavity = layer.group == PartGroup::MouthCavity && self.resolved.mouth_open > 0.05;
            let eye_alpha = eye_blink::alpha(layer.group, layer.visible, layer.opacity, &self.resolved, self.metrics.blinks);
            let show_cheek = layer.group == PartGroup::Cheek && self.resolved.cheek_blush > 0.05;
            let show_tear = matches!(layer.group, PartGroup::TearL | PartGroup::TearR)
                && self.mixer.expression == ExpressionPreset::Sad;

            if !layer.visible && !show_cavity && eye_alpha.is_none() && !show_cheek && !show_tear {
                continue;
            }
            let alpha = if show_cavity {
                (((self.resolved.mouth_open - 0.05) / 0.28 * 255.0).clamp(0.0, 255.0)) as u8
            } else if let Some(alpha) = eye_alpha {
                (alpha * 255.0).round() as u8
            } else if show_cheek && !layer.visible {
                ((self.resolved.cheek_blush * 220.0).clamp(0.0, 220.0)) as u8
            } else if show_tear && !layer.visible {
                180
            } else {
                layer.opacity
            };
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
            let hair_root = hair_attachment::Root::find(layer, &self.layers, self.canvas_w, self.canvas_h);

            for (i, [u, v]) in layer.positions(&self.resolved).into_iter().enumerate() {
                let cx = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                let cy = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                let (dx, dy) = self.deform_layer_vertex(layer, hair_root, [cx, cy], [u, v], &warp_handles);
                let pos = Pos2::new(origin.x + dx * draw_w, origin.y + dy * draw_h);
                screen_pts.push(pos);
                let v_color = if opts.show_skeleton_weights {
                    weight_heatmap_color(
                        anatomical_skin_weight(layer.group, cx, cy, u, v, &self.metrics),
                        alpha,
                    )
                } else {
                    tint
                };
                mesh.vertices.push(egui::epaint::Vertex {
                    pos,
                    uv: Pos2::new(layer.texture_uv[i][0], layer.texture_uv[i][1]),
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

            if opts.show_mesh {
                let wire = Stroke::new(0.65_f32, Color32::from_rgba_unmultiplied(125, 211, 252, 85));
                for &[a, b, c] in &layer.triangles {
                    painter.line_segment([screen_pts[a], screen_pts[b]], wire);
                    painter.line_segment([screen_pts[b], screen_pts[c]], wire);
                    painter.line_segment([screen_pts[c], screen_pts[a]], wire);
                }
                if !layer_inverted.is_empty() {
                    let red = Stroke::new(1.5_f32, Color32::from_rgb(248, 113, 113));
                    for [a, b, c] in layer_inverted {
                        painter.line_segment([screen_pts[a], screen_pts[b]], red);
                        painter.line_segment([screen_pts[b], screen_pts[c]], red);
                        painter.line_segment([screen_pts[c], screen_pts[a]], red);
                    }
                }
            }
        }

        // Overlay 2: Interactive 3x3 Warp Deformer Lattice
        if opts.show_deformer {
            let fw = self.metrics.width;
            let fh = self.metrics.height;
            let box_x0 = self.metrics.center_x - fw * 1.15;
            let box_y0 = self.metrics.center_y - fh * 1.15;
            let box_w = fw * 2.30;
            let box_h = fh * 2.30;
            let mut pts = [Pos2::ZERO; 9];
            for row in 0..3 {
                for col in 0..3 {
                    let h = row * 3 + col;
                    let u = col as f32 * 0.5;
                    let v = row as f32 * 0.5;
                    let base_x = box_x0 + box_w * u + warp_handles[h][0] * fw;
                    let base_y = box_y0 + box_h * v + warp_handles[h][1] * fh;
                    let (dx, dy) = deform_vertex_25d(
                        base_x,
                        base_y,
                        u,
                        v,
                        PartGroup::HeadBase,
                        &self.metrics,
                        &self.resolved,
                        &self.physics,
                        &[[0.0; 2]; 9],
                    );
                    pts[h] = Pos2::new(origin.x + dx * draw_w, origin.y + dy * draw_h);
                }
            }
            // Interactive handle dragging for current 9-dir keyform
            if let Some(resp) = ui_response {
                if resp.drag_started()
                    && let Some(pos) = resp.interact_pointer_pos()
                {
                    self.dragging_handle = pts
                        .iter()
                        .enumerate()
                        .find(|(_, p)| p.distance(pos) <= 10.0)
                        .map(|(i, _)| i);
                }
                if resp.dragged()
                    && let Some(h_idx) = self.dragging_handle
                {
                    let delta = resp.drag_delta();
                    let kf = WarpLattice3x3::nearest_keyform(self.resolved.angle_x, self.resolved.angle_y);
                    self.warp_lattice.keyform_deltas[kf][h_idx][0] =
                        (self.warp_lattice.keyform_deltas[kf][h_idx][0] + delta.x / (fw * draw_w).max(1.0))
                            .clamp(-0.35, 0.35);
                    self.warp_lattice.keyform_deltas[kf][h_idx][1] =
                        (self.warp_lattice.keyform_deltas[kf][h_idx][1] + delta.y / (fh * draw_h).max(1.0))
                            .clamp(-0.35, 0.35);
                    self.auto_showcase = false;
                }
                if resp.drag_stopped() {
                    self.dragging_handle = None;
                }
            }

            let cage = Stroke::new(1.3_f32, Color32::from_rgba_unmultiplied(192, 132, 252, 210));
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
                    if active { 5.5 } else { 4.0 },
                    if active {
                        Color32::from_rgb(244, 114, 182)
                    } else {
                        Color32::from_rgb(56, 189, 248)
                    },
                );
            }
        }

        // Overlay 3: Anatomical Skeleton Hierarchy & Pivots
        if opts.show_skeleton_weights {
            let joint = |point: (f32, f32), group| {
                let (x, y) = deform_vertex_25d(
                    point.0, point.1, 0.5, 0.5, group, &self.metrics, &self.resolved,
                    &self.physics, &warp_handles,
                );
                Pos2::new(origin.x + x * draw_w, origin.y + y * draw_h)
            };
            let m = &self.metrics;
            let hip = joint((m.center_x, m.hip_y), PartGroup::Legs);
            let waist = joint((m.center_x, m.waist_y), PartGroup::Torso);
            let neck = joint(m.neck_pivot, PartGroup::Neck);
            let head = joint((m.center_x, m.center_y), PartGroup::HeadBase);
            let sh_l = joint(m.shoulder_l, PartGroup::ArmUpperL);
            let sh_r = joint(m.shoulder_r, PartGroup::ArmUpperR);
            let el_l = joint(m.elbow_l, PartGroup::ArmLowerL);
            let el_r = joint(m.elbow_r, PartGroup::ArmLowerR);
            let bone_stroke = Stroke::new(2.0_f32, Color32::from_rgb(52, 211, 153));
            for [a, b] in [
                [hip, waist],
                [waist, neck],
                [neck, head],
                [neck, sh_l],
                [neck, sh_r],
                [sh_l, el_l],
                [sh_r, el_r],
            ] {
                painter.line_segment([a, b], bone_stroke);
            }
            for j in [hip, waist, neck, head, sh_l, sh_r, el_l, el_r] {
                painter.circle_filled(j, 4.0, Color32::from_rgb(250, 204, 21));
                painter.circle_stroke(j, 5.5, Stroke::new(1.2_f32, Color32::from_rgb(16, 15, 30)));
            }
            for (side, upper, lower) in [
                (0, PartGroup::LegUpperL, PartGroup::LegLowerL),
                (1, PartGroup::LegUpperR, PartGroup::LegLowerR),
            ] {
                if !self.layers.iter().any(|l| l.group == upper && l.visible) {
                    continue;
                }
                let root = joint(m.hips[side], upper);
                let knee = joint(m.knees[side], lower);
                let ankle = joint(m.ankles[side], lower);
                for segment in [[hip, root], [root, knee], [knee, ankle]] {
                    painter.line_segment(segment, bone_stroke);
                }
                for point in [root, knee, ankle] {
                    painter.circle_filled(point, 4.0, Color32::from_rgb(250, 204, 21));
                }
            }
        }

        // Overlay 4: XPBD Physics Chains & Head Collider
        if opts.show_physics {
            let to_screen = |p: [f32; 2]| Pos2::new(origin.x + p[0] * draw_w, origin.y + p[1] * draw_h);
            // Draw head collision ellipse
            let col = self.physics.head_collider;
            let col_stroke = Stroke::new(1.2_f32, Color32::from_rgba_unmultiplied(251, 191, 36, 175));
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
            // Draw XPBD chains
            let link_stroke = Stroke::new(1.8_f32, Color32::from_rgb(244, 114, 182));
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
                        if i == 0 { 4.0 } else { 3.0 },
                        if i == 0 {
                            Color32::from_rgb(52, 211, 153)
                        } else {
                            Color32::from_rgb(56, 189, 248)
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

    /// Conservative normalized mesh envelope, including intermittent expression
    /// pieces. One camera can then cover a whole dance without tracking the root.
    pub(crate) fn mesh_envelope(&self) -> Result<[f32; 4], String> {
        let handles = self.warp_lattice.sample_handles(
            (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0),
            (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0),
        );
        let mut rect = [f32::INFINITY, f32::INFINITY, f32::NEG_INFINITY, f32::NEG_INFINITY];
        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let hair_root = hair_attachment::Root::find(layer, &self.layers, self.canvas_w, self.canvas_h);
            for [u, v] in layer.positions(&self.resolved) {
                let x = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                let y = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                let (x, y) = self.deform_layer_vertex(layer, hair_root, [x, y], [u, v], &handles);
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

    pub(crate) fn mesh_bindings(&self) -> Vec<(&str, PartGroup)> {
        self.layers.iter().map(|l| (l._name.as_str(), l.group)).collect()
    }

    pub(crate) fn render_software_view(
        &mut self, out_w: u32, out_h: u32, bg: [u8; 4], [left, top, right, bottom]: [f32; 4],
    ) -> (RgbaImage, FrameAuditStats) {
        let t0 = std::time::Instant::now();
        let mut fb = RgbaImage::from_pixel(out_w, out_h, Rgba(bg));
        if self.layers.is_empty() {
            return (fb, FrameAuditStats::default());
        }
        let scale = (out_w as f32 / (self.canvas_w * (right - left)))
            .min(out_h as f32 / (self.canvas_h * (bottom - top))) * 0.96;
        let draw_w = self.canvas_w * scale;
        let draw_h = self.canvas_h * scale;
        let ox = (out_w as f32 - draw_w * (left + right)) * 0.5;
        let oy = (out_h as f32 - draw_h * (top + bottom)) * 0.5;

        let ax = (self.resolved.angle_x / 30.0).clamp(-1.0, 1.0);
        let ay = (self.resolved.angle_y / 30.0).clamp(-1.0, 1.0);
        let warp_handles = self.warp_lattice.sample_handles(ax, ay);

        let mut total_verts = 0_usize;
        let mut total_tris = 0_usize;
        let mut inverted_tris = 0_usize;

        for layer in &self.layers {
            let recovered = eye_blink::recover_mesh(layer, self.metrics.blinks);
            let layer = recovered.as_ref().unwrap_or(layer);
            let show_cavity = layer.group == PartGroup::MouthCavity && self.resolved.mouth_open > 0.05;
            let eye_alpha = eye_blink::alpha(layer.group, layer.visible, layer.opacity, &self.resolved, self.metrics.blinks);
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

            let mut pts: Vec<[f32; 4]> = Vec::with_capacity(layer.vertices_uv.len()); // sx, sy, u, v
            let hair_root = hair_attachment::Root::find(layer, &self.layers, self.canvas_w, self.canvas_h);
            for (i, [u, v]) in layer.positions(&self.resolved).into_iter().enumerate() {
                let cx = layer.nx0 + (layer.nx1 - layer.nx0) * u;
                let cy = layer.ny0 + (layer.ny1 - layer.ny0) * v;
                let (dx, dy) = self.deform_layer_vertex(layer, hair_root, [cx, cy], [u, v], &warp_handles);
                pts.push([ox + dx * draw_w, oy + dy * draw_h, layer.texture_uv[i][0], layer.texture_uv[i][1]]);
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
    if tw == 0 || th == 0 || area2.abs() < 1e-4 {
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
            (p.thigh_l_angle, p.calf_l_angle)
        } else {
            (-p.thigh_r_angle, -p.calf_r_angle)
        };
        let branch = if m.merged_legs[side] { None } else { Some(!matches!(group, LegUpperL | LegUpperR)) };
        (ox, oy) = limb(m.hips[side], m.knees[side], m.ankles[side], angles, branch, 2+side);
    } else if group != Legs {
        // Transform each arm as a rigid two-bone chain, attaching the shoulder
        // to the same torso transform used for the clothing at that point.
        let arm = match group {
            ArmUpperL | ArmLowerL | HandL => Some((m.shoulder_l, m.elbow_l,
                m.wrists[0], (p.arm_l_angle, p.forearm_l_angle))),
            ArmUpperR | ArmLowerR | HandR => Some((m.shoulder_r, m.elbow_r,
                m.wrists[1], (-p.arm_r_angle, -p.forearm_r_angle))),
            _ => None,
        };
        if let Some((root, middle, end, angles)) = arm {
            let side=usize::from(matches!(group, ArmUpperR | ArmLowerR | HandR));
            let branch=if matches!(group, HandL | HandR) { Some(true) }
                else if m.merged_arms[side] { None }
                else { Some(!matches!(group, ArmUpperL | ArmUpperR)) };
            (ox, oy) = limb(root, middle, end, angles, branch, side);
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

    fn test_layer(group: PartGroup, image: RgbaImage) -> CachedLayer {
        CachedLayer { id: format!("{group:?}"), _name: format!("{group:?}"), group, base_group: group,
            visible: true, opacity: 255, texture: None, crop_rgba: image,
            nx0:0.0, ny0:0.0, nx1:1.0, ny1:1.0, vertices_uv:Vec::new(),
            texture_uv:Vec::new(), keyforms:None, triangles:Vec::new() }
    }

    #[test]
    fn folded_alpha_path_finds_bend_across_horizontal_layer_split() {
        let (root, elbow, tip) = ((0.70,0.15),(0.70,0.74),(0.39,0.29));
        let distance=|p:(f32,f32),a:(f32,f32),b:(f32,f32)| {
            let (dx,dy)=(b.0-a.0,b.1-a.1);
            let t=(((p.0-a.0)*dx+(p.1-a.1)*dy)/(dx*dx+dy*dy)).clamp(0.0,1.0);
            (p.0-a.0-t*dx).hypot(p.1-a.1-t*dy)
        };
        let mut upper=RgbaImage::new(240,240);
        let mut lower=upper.clone();
        let mut hand=upper.clone();
        for y in 0..240 { for x in 0..240 {
            let p=((x as f32+0.5)/240.0,(y as f32+0.5)/240.0);
            if distance(p,root,elbow).min(distance(p,elbow,tip)) < 0.035 {
                if y<136 { upper.put_pixel(x,y,Rgba([220,200,180,255])); }
                if y>=126 { lower.put_pixel(x,y,Rgba([220,200,180,255])); }
            }
            if (p.0-tip.0).hypot(p.1-tip.1)<0.035 { hand.put_pixel(x,y,Rgba([220,200,180,255])); }
        }}
        let (upper,lower,hand)=(test_layer(PartGroup::ArmUpperL,upper),
            test_layer(PartGroup::ArmLowerL,lower),test_layer(PartGroup::HandL,hand));
        let (bend,end)=limb_joints(&[&upper,&lower,&hand],root,(0.55,0.54),1.0).unwrap();
        assert!((bend.0-elbow.0).hypot(bend.1-elbow.1)<0.085,"bend {bend:?}");
        assert!((end.0-tip.0).hypot(end.1-tip.1)<0.055,"distal {end:?}");
    }

    #[test]
    fn curved_sleeve_keeps_semantic_elbow_for_nearly_straight_anatomy() {
        let (root,corner,tip,fallback)=((0.30,0.16),(0.28,0.40),(0.60,0.86),(0.45,0.60));
        let mut upper=RgbaImage::new(200,200);
        let mut lower=upper.clone();
        let distance=|p:(f32,f32),a:(f32,f32),b:(f32,f32)| {
            let (dx,dy)=(b.0-a.0,b.1-a.1);
            let t=(((p.0-a.0)*dx+(p.1-a.1)*dy)/(dx*dx+dy*dy)).clamp(0.0,1.0);
            (p.0-a.0-t*dx).hypot(p.1-a.1-t*dy)
        };
        for y in 0..200 { for x in 0..200 {
            let p=((x as f32+0.5)/200.0,(y as f32+0.5)/200.0);
            if distance(p,root,corner).min(distance(p,corner,tip))<0.035 {
                if y<126 {upper.put_pixel(x,y,Rgba([1,1,1,255]));}
                if y>=116 {lower.put_pixel(x,y,Rgba([1,1,1,255]));}
            }
        }}
        let (upper,lower)=(test_layer(PartGroup::ArmUpperL,upper),test_layer(PartGroup::ArmLowerL,lower));
        let (elbow,_)=limb_joints(&[&upper,&lower],root,fallback,1.0).unwrap();
        assert_eq!(elbow,fallback,"contour kink was mistaken for anatomical hinge");
    }

    #[test]
    fn joint_collar_coordinates_match_on_adjoining_textures() {
        let mut m=FaceMetrics::default();
        m.aspect=0.7;
        let phys=PygmalionPhysicsEngine::default();
        for angle in [-120.0,-65.0,0.0,75.0,120.0] {
            let mut p=RigParams::default();
            p.forearm_l_angle=angle;p.forearm_r_angle=angle;
            p.calf_l_angle=angle;p.calf_r_angle=angle;
            p.arm_l_angle=65.0;p.arm_r_angle=-55.0;
            p.body_angle_x=8.0;p.body_angle_y=-6.0;p.body_angle_z=10.0;p.breath=0.7;
            for (joint,groups) in [(m.elbow_l,[PartGroup::ArmUpperL,PartGroup::ArmLowerL,PartGroup::HandL]),
                (m.elbow_r,[PartGroup::ArmUpperR,PartGroup::ArmLowerR,PartGroup::HandR]),
                (m.knees[0],[PartGroup::LegUpperL,PartGroup::LegLowerL,PartGroup::FootL]),
                (m.knees[1],[PartGroup::LegUpperR,PartGroup::LegLowerR,PartGroup::FootR])] {
                for i in 0..16 {
                    let a=i as f32*std::f32::consts::TAU/16.0;
                    let (x,y)=(joint.0+a.cos()*0.004/m.aspect,joint.1+a.sin()*0.004);
                    let transform=|group|deform_vertex_25d(x,y,0.2,0.8,group,&m,&p,&phys,&[[0.0;2];9]);
                    let a=transform(groups[0]);
                    for group in &groups[1..] {
                        let b=transform(*group);
                        assert!((a.0-b.0).hypot(a.1-b.1)<1e-6,"{group:?} {a:?} {b:?}");
                    }
                }
            }
        }
    }

    #[test]
    fn shoulder_pivot_uses_exact_torso_transform() {
        let m=FaceMetrics::default();
        let phys=PygmalionPhysicsEngine::default();
        let mut p=RigParams::default();
        p.arm_l_angle=110.0;p.forearm_l_angle=90.0;
        p.arm_r_angle=-105.0;p.forearm_r_angle=-110.0;
        p.body_angle_x=9.0;p.body_angle_y=8.0;p.body_angle_z=-12.0;p.breath=0.9;
        p.move_x=0.3;p.move_y=-0.1;
        for (root,group) in [(m.shoulder_l,PartGroup::ArmUpperL),(m.shoulder_r,PartGroup::ArmUpperR)] {
            {
                let (x,y)=root;
                let transform=|g|deform_vertex_25d(x,y,0.5,0.5,g,&m,&p,&phys,&[[0.0;2];9]);
                let (a,b)=(transform(group),transform(PartGroup::Torso));
                assert!((a.0-b.0).hypot(a.1-b.1)<1e-6,"{group:?} socket {a:?} {b:?}");
            }
        }
    }

    #[test]
    fn shoulder_socket_selects_torso_adjacent_run_in_folded_alpha() {
        let mut upper=RgbaImage::new(200,200);
        let mut torso=upper.clone();
        for y in 50..160 { for x in 105..150 { torso.put_pixel(x,y,Rgba([1,1,1,255])); } }
        for y in 50..120 {
            for x in 50..65 { upper.put_pixel(x,y,Rgba([1,1,1,255])); }
            for x in 90..105 { upper.put_pixel(x,y,Rgba([1,1,1,255])); }
        }
        let upper=test_layer(PartGroup::ArmUpperR,upper);
        let torso=test_layer(PartGroup::Torso,torso);
        let socket=shoulder_socket(&upper,Some(&torso),(0.39,0.25),1.0);
        assert!(socket.0>0.46 && socket.0<0.53,"averaged separate forearm into socket {socket:?}");
        assert!(socket.1>=0.25 && socket.1<0.39);
    }

    #[test]
    fn distal_bone_keeps_complete_requested_rotation() {
        let mut m=FaceMetrics::default();
        m.shoulder_l=(0.7,0.3);m.elbow_l=(0.7,0.55);m.wrists[0]=(0.6,0.32);
        let phys=PygmalionPhysicsEngine::default();
        let rotate=|p:(f32,f32),root:(f32,f32),angle:f32| {
            let (s,c)=angle.to_radians().sin_cos();
            let (dx,dy)=((p.0-root.0)*m.aspect,p.1-root.1);
            (root.0+(dx*c-dy*s)/m.aspect,root.1+dx*s+dy*c)
        };
        for angle in [-120.0,-45.0,20.0,90.0,120.0] {
            let mut p=RigParams::default();
            p.thigh_l_angle=35.0;p.calf_l_angle=angle;
            let sample=m.ankles[0];
            let expected=rotate(rotate(sample,m.knees[0],angle),m.hips[0],35.0);
            let actual=deform_vertex_25d(sample.0,sample.1,0.5,1.0,PartGroup::FootL,&m,&p,&phys,&[[0.0;2];9]);
            assert!((actual.0-expected.0).hypot(actual.1-expected.1)<1e-6,"angle {angle} {actual:?} {expected:?}");
            p.arm_l_angle=35.0;p.forearm_l_angle=angle;
            let sample=m.wrists[0];
            let expected=rotate(rotate(sample,m.elbow_l,angle),m.shoulder_l,35.0);
            let actual=deform_vertex_25d(sample.0,sample.1,0.5,1.0,PartGroup::HandL,&m,&p,&phys,&[[0.0;2];9]);
            assert!((actual.0-expected.0).hypot(actual.1-expected.1)<1e-6,"arm angle {angle} {actual:?} {expected:?}");
        }
    }

    #[test]
    #[ignore = "requires explicit local character layers and motion render report"]
    fn local_limb_fixture_diagnostic() {
        let layers = std::env::var("STUDIO_LIMB_FIXTURE").expect("STUDIO_LIMB_FIXTURE");
        let report = std::env::var("STUDIO_LIMB_REPORT").expect("STUDIO_LIMB_REPORT");
        let seg = Segmentation::reopen(std::path::Path::new(&layers)).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        if std::env::var("STUDIO_LIMB_ALTERNATE").as_deref()==Ok("merged") {
            preview.metrics.merged_arms=[true;2];
        }
        let source: serde_json::Value = serde_json::from_slice(&std::fs::read(report).unwrap()).unwrap();
        let phys = PygmalionPhysicsEngine::default();
        let mut counts = std::collections::BTreeMap::<String, [usize; 2]>::new();
        let mut overlaps=Vec::new();
        for (upper,lower) in [(PartGroup::ArmUpperL,PartGroup::ArmLowerL),(PartGroup::ArmUpperR,PartGroup::ArmLowerR),
            (PartGroup::LegUpperL,PartGroup::LegLowerL),(PartGroup::LegUpperR,PartGroup::LegLowerR)] {
            let a=preview.layers.iter().find(|l|l.group==upper);
            let b=preview.layers.iter().find(|l|l.group==lower);
            if let (Some(a),Some(b))=(a,b) {
                let mut points=Vec::new();
                for (x,y,px) in a.crop_rgba.enumerate_pixels() {
                    if px[3]<32 || (x+y)%4!=0 { continue; }
                    let nx=a.nx0+(x as f32+0.5)/a.crop_rgba.width() as f32*(a.nx1-a.nx0);
                    let ny=a.ny0+(y as f32+0.5)/a.crop_rgba.height() as f32*(a.ny1-a.ny0);
                    let u=(nx-b.nx0)/(b.nx1-b.nx0);let v=(ny-b.ny0)/(b.ny1-b.ny0);
                    if !(0.0..1.0).contains(&u) || !(0.0..1.0).contains(&v) { continue; }
                    if b.crop_rgba.get_pixel((u*b.crop_rgba.width() as f32) as u32,(v*b.crop_rgba.height() as f32) as u32)[3]>=32 {
                        points.push((nx,ny));
                    }
                }
                overlaps.push((upper,lower,points,Vec::new()));
            }
        }
        for frame in source["frames"].as_array().unwrap() {
            let p: RigParams = serde_json::from_value(frame["resolved"].clone()).unwrap();
            for (upper,lower,points,gaps) in &mut overlaps {
                for &(x,y) in points.iter() {
                    let transform=|g|deform_vertex_25d(x,y,0.5,0.5,g,&preview.metrics,&p,&phys,&[[0.0;2];9]);
                    let (a,b)=(transform(*upper),transform(*lower));
                    gaps.push(((a.0-b.0)*preview.metrics.aspect).hypot(a.1-b.1)*preview.canvas_h);
                }
            }
            for layer in &preview.layers {
                if !layer.visible { continue; }
                let mut points = Vec::new();
                for [u,v] in layer.positions(&p) {
                    points.push(deform_vertex_25d(layer.nx0+(layer.nx1-layer.nx0)*u,
                        layer.ny0+(layer.ny1-layer.ny0)*v,u,v,layer.group,&preview.metrics,&p,&phys,&[[0.0;2];9]));
                }
                for &[a,b,c] in &layer.triangles {
                    let (pa,pb,pc) = (points[a],points[b],points[c]);
                    if (pb.0-pa.0)*(pc.1-pa.1)-(pb.1-pa.1)*(pc.0-pa.0)>0.0 { continue; }
                    let record=counts.entry(format!("{:?}/{}",layer.group,layer._name)).or_default();
                    record[0]+=1;
                    let uv=|i:usize| layer.texture_uv[i];
                    let sample=[(uv(a)[0]+uv(b)[0]+uv(c)[0])/3.0,(uv(a)[1]+uv(b)[1]+uv(c)[1])/3.0];
                    let px=(sample[0]*layer.crop_rgba.width() as f32).clamp(0.0,layer.crop_rgba.width() as f32-1.0) as u32;
                    let py=(sample[1]*layer.crop_rgba.height() as f32).clamp(0.0,layer.crop_rgba.height() as f32-1.0) as u32;
                    record[1]+=usize::from(layer.crop_rgba.get_pixel(px,py)[3]>=32);
                }
            }
        }
        println!("metrics {:?}",preview.metrics);
        println!("inversions {:?}",counts);
        for (upper,lower,points,mut gaps) in overlaps {
            gaps.sort_by(f32::total_cmp);
            println!("actual alpha overlap {upper:?}/{lower:?}: source_samples={} pose_samples={} max_gap_px={} p95_gap_px={} exact_samples={}",
                points.len(),gaps.len(),gaps.last().copied().unwrap_or(0.0),gaps.get(gaps.len()*95/100).copied().unwrap_or(0.0),
                gaps.iter().filter(|&&g|g<0.001).count());
        }
    }

    #[test]
    fn limb_classifier_and_fk_are_side_specific() {
        assert_eq!(classify_part_with_pos("thigh_L", Some(0.6), 0.5), PartGroup::LegUpperL);
        assert_eq!(classify_part_with_pos("calf_R", Some(0.4), 0.5), PartGroup::LegLowerR);
        assert_eq!(classify_part_with_pos("boot_L", Some(0.6), 0.5), PartGroup::FootL);
        let mut p = RigParams::default();
        p.thigh_l_angle = 45.0;
        let m = FaceMetrics::default();
        let phys = PygmalionPhysicsEngine::default();
        let (x, y) = deform_vertex_25d(
            m.hips[0].0, m.hips[0].1 + 0.1, 0.5, 0.5,
            PartGroup::LegUpperL, &m, &p, &phys, &[[0.0; 2]; 9],
        );
        assert!((x - m.hips[0].0).abs() > 0.02 && (y - m.hips[0].1).abs() > 0.02);
    }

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
}
