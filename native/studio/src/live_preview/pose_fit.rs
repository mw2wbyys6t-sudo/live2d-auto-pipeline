//! Video A/B channels describe absolute parent direction and relative bend.
//! Existing hand-authored documents keep the legacy rest-relative controls.
use super::*;

type Point = (f32, f32);
const IDS: [[&str; 2]; 4] = [
    ["ParamArmLA", "ParamArmLB"],
    ["ParamArmRA", "ParamArmRB"],
    ["ParamLegLA", "ParamLegLB"],
    ["ParamLegRA", "ParamLegRB"],
];

#[derive(Clone, Copy, Debug, Default)]
pub(super) struct PoseFit {
    rest: [Option<[f32; 2]>; 4],
    pivots: [Option<[Point; 2]>; 4],
    pub(super) active: [bool; 4],
}

fn angles(root: Point, hinge: Point, end: Point, aspect: f32) -> Option<[f32; 2]> {
    let heading = |a: Point, b: Point| {
        let (dx, dy) = ((b.0 - a.0) * aspect, b.1 - a.1);
        (dx.hypot(dy) > 0.012).then(|| (-dx).atan2(dy).to_degrees())
    };
    let upper = heading(root, hinge)?;
    let lower = heading(hinge, end)?;
    Some([upper, (lower - upper + 180.0).rem_euclid(360.0) - 180.0])
}

// The farthest hand texel may be the tip of a pointing finger. Estimate
// the wrist from shared/adjacent opaque cuff pixels in rest canvas space.
fn wrist(arm: &CachedLayer, hand: &CachedLayer, width: f32, height: f32) -> Option<Point> {
    let origin = |l: &CachedLayer| {
        (
            (l.nx0 * width).round() as i32,
            (l.ny0 * height).round() as i32,
        )
    };
    let (ax, ay) = origin(arm);
    let (hx, hy) = origin(hand);
    let (aw, ah) = arm.crop_rgba.dimensions();
    let (hw, hh) = hand.crop_rgba.dimensions();
    let (x0, y0) = (hx.max(ax - 1), hy.max(ay - 1));
    let (x1, y1) = (
        (hx + hw as i32).min(ax + aw as i32 + 1),
        (hy + hh as i32).min(ay + ah as i32 + 1),
    );
    let mut sum = (0f64, 0f64, 0u32);
    for y in y0..y1 {
        for x in x0..x1 {
            if hand.crop_rgba.get_pixel((x - hx) as u32, (y - hy) as u32)[3] < 64 {
                continue;
            }
            let near = (-1..=1).any(|dy| {
                (-1..=1).any(|dx| {
                    let (u, v) = ((x + dx - ax) as u32, (y + dy - ay) as u32);
                    u < aw && v < ah && arm.crop_rgba.get_pixel(u, v)[3] >= 64
                })
            });
            if near {
                sum.0 += x as f64 + 0.5;
                sum.1 += y as f64 + 0.5;
                sum.2 += 1;
            }
        }
    }
    (sum.2 >= 4).then(|| {
        (
            sum.0 as f32 / sum.2 as f32 / width,
            sum.1 as f32 / sum.2 as f32 / height,
        )
    })
}

// Pick an interior pixel of the shared material. A centroid can fall in a
// transparent hole or halfway between unrelated islands on crossed sleeves.
// This distance transform runs at bind time only. Cap its scratch space even
// when a layered source contains very large full-canvas masks.
fn contact(
    parent: &CachedLayer,
    child: &CachedLayer,
    canvas: Point,
    expected: Point,
    socket: bool,
) -> Option<(Point, f32)> {
    let (width, height) = canvas;
    let origin = |p: &CachedLayer| {
        (
            (p.nx0 * width).round() as i32,
            (p.ny0 * height).round() as i32,
        )
    };
    let (ax, ay) = origin(parent);
    let (bx, by) = origin(child);
    let (aw, ah) = parent.crop_rgba.dimensions();
    let (bw, bh) = child.crop_rgba.dimensions();
    let (left, top) = (ax.max(bx), ay.max(by));
    // Do not use contact between the distal sleeve and waist as the shoulder.
    let rows = if socket {
        (bh as f32 * 0.40).ceil() as i32
    } else {
        bh as i32
    };
    let right = (ax + aw as i32).min(bx + bw as i32);
    let bottom = (ay + ah as i32).min(by + rows);
    if right <= left || bottom <= top {
        return None;
    }
    let stride = ((right - left).max(bottom - top) + 767) / 768;
    let w = ((right - left - 1) / stride + 3) as usize;
    let h = ((bottom - top - 1) / stride + 3) as usize;
    let mut dist = vec![0u16; w * h];
    for j in 1..h - 1 {
        let y = top + (j as i32 - 1) * stride;
        for i in 1..w - 1 {
            let x = left + (i as i32 - 1) * stride;
            if parent.crop_rgba.get_pixel((x - ax) as u32, (y - ay) as u32)[3] >= 128
                && child.crop_rgba.get_pixel((x - bx) as u32, (y - by) as u32)[3] >= 128
            {
                let k = j * w + i;
                dist[k] = 1 + dist[k - w - 1]
                    .min(dist[k - w])
                    .min(dist[k - w + 1])
                    .min(dist[k - 1]);
            }
        }
    }
    let mut best = None;
    let mut score = f32::NEG_INFINITY;
    for j in (1..h - 1).rev() {
        for i in (1..w - 1).rev() {
            let k = j * w + i;
            if dist[k] == 0 {
                continue;
            }
            dist[k] = dist[k].min(
                1 + dist[k + w - 1]
                    .min(dist[k + w])
                    .min(dist[k + w + 1])
                    .min(dist[k + 1]),
            );
            if dist[k] < 2 {
                continue;
            }
            let x = (left + (i as i32 - 1) * stride) as f32 + 0.5;
            let y = (top + (j as i32 - 1) * stride) as f32 + 0.5;
            let offset = (x - expected.0 * width).hypot(y - expected.1 * height);
            let quality =
                dist[k] as f32 * stride as f32 - offset * if socket { 0.32 } else { 0.09 };
            if quality > score {
                score = quality;
                best = Some(((x / width, y / height), quality));
            }
        }
    }
    best
}

impl LivePreview {
    pub(super) fn bind_pose_fit(&mut self) {
        use PartGroup::*;
        let find = |g| {
            self.layers
                .iter()
                .filter(|l| l.group == g && l.visible && l.opacity > 0)
                .max_by_key(|l| l.crop_rgba.width() as u64 * l.crop_rgba.height() as u64)
        };
        let m = &mut self.metrics;
        let canvas = (self.canvas_w, self.canvas_h);
        m.pose_fit = PoseFit::default();
        for i in 0..2 {
            if let Some(upper) = find([ArmUpperL, ArmUpperR][i])
                && let Some(lower) = find([ArmLowerL, ArmLowerR][i])
            {
                let shoulder = [m.shoulder_l, m.shoulder_r][i];
                let elbow = [m.elbow_l, m.elbow_r][i];
                let socket = self
                    .layers
                    .iter()
                    .filter(|l| l.visible && l.opacity > 0 && l.group == Torso)
                    .filter_map(|torso| contact(torso, upper, canvas, shoulder, true))
                    .max_by(|a, b| a.1.total_cmp(&b.1))
                    .map_or(shoulder, |c| c.0);
                let hinge = contact(upper, lower, canvas, elbow, false).map_or(elbow, |c| c.0);
                let end = find([HandL, HandR][i])
                    .and_then(|h| wrist(lower, h, self.canvas_w, self.canvas_h))
                    .unwrap_or(m.wrists[i]);
                m.pose_fit
                    .bind(i, [shoulder, elbow], [socket, hinge], end, m.aspect);
            }
            if let Some(upper) = find([LegUpperL, LegUpperR][i])
                && let Some(lower) = find([LegLowerL, LegLowerR][i])
            {
                let knee =
                    contact(upper, lower, canvas, m.knees[i], false).map_or(m.knees[i], |c| c.0);
                m.pose_fit.bind(
                    i + 2,
                    [m.hips[i], m.knees[i]],
                    [m.hips[i], knee],
                    m.ankles[i],
                    m.aspect,
                );
            }
        }
    }

    pub fn active_pose_fit(&self) -> [bool; 4] {
        self.metrics.pose_fit.active
    }
}

impl PoseFit {
    fn bind(
        &mut self,
        side: usize,
        fallback: [Point; 2],
        fitted: [Point; 2],
        end: Point,
        aspect: f32,
    ) {
        for [a, b] in [fitted, fallback] {
            if let Some(pair) = angles(a, b, end, aspect) {
                self.rest[side] = Some(pair);
                self.pivots[side] = Some([a, b]);
                return;
            }
        }
    }

    pub(super) fn pivots(&self, side: usize, root: Point, hinge: Point) -> [Point; 2] {
        self.pivots[side]
            .filter(|_| self.active[side])
            .unwrap_or([root, hinge])
    }

    pub(super) fn update(&mut self, enabled: bool, frame: &[(&str, f64)]) {
        for (i, ids) in IDS.iter().enumerate() {
            self.active[i] = enabled
                && self.rest[i].is_some()
                && ids.iter().all(|id| {
                    frame
                        .iter()
                        .any(|(name, value)| name == id && value.is_finite())
                });
        }
    }

    pub(super) fn corrected(&self, side: usize, target: Point) -> Point {
        if self.active[side]
            && let Some([parent, child]) = self.rest[side]
        {
            (target.0 - parent, target.1 - child)
        } else {
            target
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn raised_forearm_is_retargeted_in_pixel_space_without_changing_tracks() {
        let mut fit = PoseFit::default();
        fit.rest[1] = angles((0.7, 0.1), (0.7, 0.5), (0.3, 0.3), 0.5);
        let tracks = [("ParamArmRA", -20.0), ("ParamArmRB", 45.0)];
        fit.update(true, &tracks);
        assert_eq!(fit.active, [false, true, false, false]);
        let delta = fit.corrected(1, (20., -45.));
        assert!((delta.0 - 20.).abs() < 1e-4 && (delta.1 + 180.).abs() < 1e-4);
        fit.update(false, &tracks);
        assert_eq!(fit.corrected(1, (20., -45.)), (20., -45.));
        fit.update(true, &tracks[..1]);
        assert!(!fit.active[1]);
        assert!(angles((0.5, 0.3), (0.5, 0.3), (0.3, 0.8), 1.0).is_none());
    }

    #[test]
    fn interior_contact_ignores_islands_and_distal_torso_edges() {
        let dir = tempfile::tempdir().unwrap();
        for (name, regions) in [
            ("clothes_top", vec![(10, 12, 35, 28), (25, 61, 51, 90)]),
            ("arm_upper_L", vec![(28, 10, 51, 90)]),
            ("arm_lower_L", vec![(30, 74, 49, 126), (35, 22, 37, 24)]),
        ] {
            let mut img = RgbaImage::new(120, 160);
            for (x0, y0, x1, y1) in regions {
                for y in y0..y1 {
                    for x in x0..x1 {
                        img.put_pixel(x, y, Rgba([12, 34, 56, 255]));
                    }
                }
            }
            img.save(dir.path().join(format!("{name}.png"))).unwrap();
        }
        let seg = Segmentation::import_png_folder(dir.path()).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        let get = |group| preview.layers.iter().find(|l| l.group == group).unwrap();
        let upper = get(PartGroup::ArmUpperL);
        let lower = get(PartGroup::ArmLowerL);
        let torso = get(PartGroup::Torso);
        let guess = (0.3, 0.14);
        let size = (120., 160.);
        let (elbow, _) = contact(upper, lower, size, guess, false).unwrap();
        assert!((80.0..84.0).contains(&(elbow.1 * 160.)));
        let (shoulder, _) = contact(torso, upper, size, guess, true).unwrap();
        assert!((30.0..33.0).contains(&(shoulder.0 * 120.)));
        assert!(shoulder.1 * 160. < 28.);
        assert!(contact(torso, lower, size, guess, true).is_none());
    }

    #[test]
    fn contact_and_rest_angles_are_enabled_together_only_on_paired_video_tracks() {
        let mut fit = PoseFit::default();
        let fallback = [(0.4, 0.35), (0.3, 0.42)];
        let fitted = [(0.5, 0.4), (0.5, 0.6)];
        fit.bind(2, fallback, fitted, (0.5, 0.9), 0.72);
        let frame = [("ParamLegLA", 31.), ("ParamLegLB", -40.)];
        for (enabled, n, expected) in [(true, 2, fitted), (false, 2, fallback), (true, 1, fallback)]
        {
            fit.update(enabled, &frame[..n]);
            assert_eq!(fit.pivots(2, fallback[0], fallback[1]), expected);
            assert_eq!(fit.corrected(2, (31., -40.)), (31., -40.));
        }
        fit.bind(2, fallback, [fitted[0]; 2], (0.5, 0.9), 0.72);
        fit.update(true, &frame);
        assert_eq!(fit.pivots(2, fallback[0], fallback[1]), fallback);
    }

    #[test]
    fn a_hand_attaches_at_the_cuff_not_the_extended_fingertip() {
        let dir = tempfile::tempdir().unwrap();
        for (name, y0, y1) in [("arm_lower_R", 40, 75), ("hand_R", 5, 40)] {
            let mut img = RgbaImage::new(120, 160);
            for y in y0..y1 {
                for x in 31..51 {
                    img.put_pixel(x, y, Rgba([20, 30, 40, 255]));
                }
            }
            img.save(dir.path().join(format!("{name}.png"))).unwrap();
        }
        let seg = Segmentation::import_png_folder(dir.path()).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        let hand = preview
            .layers
            .iter()
            .find(|l| l._name.starts_with("hand"))
            .unwrap();
        let arm = preview
            .layers
            .iter()
            .find(|l| l._name.starts_with("arm"))
            .unwrap();
        let (x, y) = wrist(arm, hand, 120., 160.).unwrap();
        assert!((x * 120. - 41.).abs() < 0.01 && (y * 160. - 39.5).abs() < 0.01);
    }
}
