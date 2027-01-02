//! A cut at the crown is a shared material boundary. Evaluate the attached
//! portion in its parent's pose and let the lower strand recover its own 3D
//! depth and XPBD motion. Neither the source RGBA nor the binding is rewritten.
use super::*;

#[derive(Clone, Copy)]
pub(super) struct Root {
    parent: Link,
    crown: Option<Link>,
}

#[derive(Clone, Copy)]
struct Link {
    group: PartGroup,
    parent_bounds: [f32; 4],
    attached_to: f32,
    free_from: f32,
}

impl Root {
    /// Intersect actual alpha in the original canvas, not padded crop rectangles.
    /// Evaluate once per hair layer in each drawing pass so visibility, explicit
    /// native binding overrides and reopened projects use the same current pair.
    pub(super) fn find(
        layer: &CachedLayer,
        layers: &[CachedLayer],
        width: f32,
        height: f32,
    ) -> Option<Self> {
        if !layer.visible || layer.opacity == 0 {
            return None;
        }
        let parent_group = match layer.group {
            PartGroup::HairBack => PartGroup::HairFront,
            PartGroup::HairSideL | PartGroup::HairSideR => PartGroup::HairBack,
            _ => return None,
        };
        let (parent, owner) = Link::find(layer, parent_group, layers, width, height)?;
        // A braid can be cut off from a back strand, which is itself rooted in
        // the crown. Resolve the two links in order without introducing cycles.
        let crown = if owner.group == PartGroup::HairBack {
            Link::find(owner, PartGroup::HairFront, layers, width, height).map(|pair| pair.0)
        } else {
            None
        };
        Some(Self { parent, crown })
    }
}

impl Link {
    fn find<'a>(
        layer: &CachedLayer,
        parent_group: PartGroup,
        layers: &'a [CachedLayer],
        width: f32,
        height: f32,
    ) -> Option<(Self, &'a CachedLayer)> {
        let origin = |part: &CachedLayer| {
            (
                (part.nx0 * width).round() as u32,
                (part.ny0 * height).round() as u32,
            )
        };
        let (bx, by) = origin(layer);
        let (bw, bh) = layer.crop_rgba.dimensions();
        let mut best = None;
        let mut best_score = 0;
        for parent in layers
            .iter()
            .filter(|part| part.group == parent_group && part.visible && part.opacity > 0)
        {
            let (px, py) = origin(parent);
            let (pw, ph) = parent.crop_rgba.dimensions();
            let (x0, y0) = (bx.max(px), by.max(py));
            let (x1, y1) = ((bx + bw).min(px + pw), (by + bh).min(py + ph));
            if x0 >= x1 || y0 >= y1 {
                continue;
            }

            // Bound work on large full-canvas textures. Narrow cuts are sampled
            // at their original resolution, including single-pixel root edges.
            let sx = (x1 - x0).div_ceil(128) as usize;
            let sy = (y1 - y0).div_ceil(128) as usize;
            let mut first = None;
            let mut last = 0;
            let mut rows = 0;
            for y in (y0..y1).step_by(sy) {
                let shared = (x0..x1).step_by(sx).any(|x| {
                    layer.crop_rgba.get_pixel(x - bx, y - by)[3] >= 64
                        && parent.crop_rgba.get_pixel(x - px, y - py)[3] >= 64
                });
                if !shared {
                    continue;
                }
                if first.is_none() && y - by > bh / 3 {
                    break;
                }
                if first.is_some() && y - last > 3 * sy as u32 {
                    break;
                }
                first.get_or_insert(y);
                last = y;
                rows += 1;
            }
            let Some(start) = first else { continue };
            if rows < 3 || rows <= best_score {
                continue;
            }
            // Keep a finite root patch, including the center of the contact
            // line. Preserve at least half the length for a smooth transition.
            let contact_fraction = if parent_group == PartGroup::HairBack {
                1.0
            } else {
                0.65
            };
            let root_end = (start - by) as f32 + (last - start + 1) as f32 * contact_fraction;
            best = Some((
                Self {
                    group: parent_group,
                    parent_bounds: [parent.nx0, parent.ny0, parent.nx1, parent.ny1],
                    attached_to: (root_end / bh as f32).min(0.48),
                    free_from: 0.95,
                },
                parent,
            ));
            best_score = rows;
        }
        best
    }

    fn weight(self, v: f32) -> f32 {
        smoothstep01((v - self.attached_to) / (self.free_from - self.attached_to))
    }
}

// Project compressed faces along the signed-area gradient. UVs, the
// shared attachment patch and the artist's subsequent edits are immutable.
// Use the canvas aspect in the gradient metric so tall crops don't shear.
fn preserve_strand_area(
    xy: &mut [[f32; 2]],
    uv: &[[f32; 2]],
    triangles: &[[usize; 3]],
    pinned_to: f32,
    crop_area: f32,
    aspect: f32,
) {
    let inv_x = 1.0 / aspect.max(0.001).powi(2);
    for _ in 0..12 {
        let mut changed = false;
        for &tri in triangles {
            let [a, b, c] = tri;
            let area = tri_area2_uv(xy, tri);
            let rest = tri_area2_uv(uv, tri) * crop_area;
            if area >= rest * 0.08 || rest <= 0.0 {
                continue;
            }
            let gradient = |i: usize, j: usize, k: usize| {
                if uv[i][1] <= pinned_to {
                    [0.0; 2]
                } else {
                    [xy[j][1] - xy[k][1], xy[k][0] - xy[j][0]]
                }
            };
            let gradients = [gradient(a,b,c), gradient(b,c,a), gradient(c,a,b)];
            let norm: f32 = gradients.iter().map(|[x,y]| x*x*inv_x + y*y).sum();
            if norm <= 1e-15 {
                continue;
            }
            let step = (rest * 0.10 - area) / norm;
            for (i, [gx, gy]) in tri.into_iter().zip(gradients) {
                xy[i][0] += step * gx * inv_x;
                xy[i][1] += step * gy;
            }
            changed = true;
        }
        if !changed {
            break;
        }
    }
}

impl LivePreview {
    pub(super) fn automatic_pose(
        &self,
        layer: &CachedLayer,
        handles: &[[f32; 2]; 9],
        out: &mut Vec<[f32; 2]>,
    ) {
        let w = layer.nx1 - layer.nx0;
        let h = layer.ny1 - layer.ny0;
        out.clear();
        let uvs = layer.positions(&self.resolved);
        out.extend(uvs.iter().map(|&[u, v]| {
            let point = [layer.nx0 + w * u, layer.ny0 + h * v];
            let (x, y) = self.deform_layer_vertex(layer, layer.hair_root, point, [u, v], handles);
            [x, y]
        }));
        if let Some(root) = layer.hair_root {
            preserve_strand_area(out, &uvs, &layer.triangles,
                root.parent.attached_to, w * h, self.canvas_w / self.canvas_h.max(1.0));
        }
    }

    pub(super) fn deform_layer_vertex(
        &self,
        layer: &CachedLayer,
        root: Option<Root>,
        [x, y]: [f32; 2],
        [u, v]: [f32; 2],
        handles: &[[f32; 2]; 9],
    ) -> (f32, f32) {
        if layer.group == PartGroup::Legs {
            if let Some(chain) = self.legs[layer.leg_side] {
                return chain.pose([x,y], &self.resolved, self.canvas_w / self.canvas_h);
            }
        }
        let pose = |group, u, v| {
            deform_vertex_25d(
                x,
                y,
                u,
                v,
                group,
                &self.metrics,
                &self.resolved,
                &self.physics,
                handles,
            )
        };
        let Some(root) = root else {
            return pose(layer.group, u, v);
        };
        if v >= root.parent.free_from {
            return pose(layer.group, u, v);
        }
        // Parent physics is indexed by the parent's own local height. Reusing
        // the strand's v would tear a shared source point on unequal crops.
        let sample = |link: Link| {
            let [x0, y0, x1, y1] = link.parent_bounds;
            let pv = (y - y0) / (y1 - y0);
            (pose(link.group, (x - x0) / (x1 - x0), pv), pv)
        };
        let blend = |parent: (f32, f32), free: (f32, f32), weight: f32| {
            if weight <= 0.0 {
                return parent;
            }
            if weight >= 1.0 {
                return free;
            }
            (
                parent.0 + weight * (free.0 - parent.0),
                parent.1 + weight * (free.1 - parent.1),
            )
        };
        let (mut parent, pv) = sample(root.parent);
        if let Some(crown) = root.crown {
            parent = blend(sample(crown).0, parent, crown.weight(pv));
        }
        if v <= root.parent.attached_to {
            return parent;
        }
        blend(parent, pose(layer.group, u, v), root.parent.weight(v))
    }
}

/// Mirror the adjacent strand into the occluded cheek area. Never cross
/// the face centre or replace original ink or translucent boundary pixels.
pub(super) fn underpaint(hair: &mut RgbaImage, face: &RgbaImage, [l, t, r, b]: [u32; 4]) {
    let mid = (l + r) / 2;
    let reach = (r - l) / 3;
    if reach < 2 {
        return;
    }
    for y in t + (b - t) / 3..=b {
        for dir in [-1i32, 1] {
            let at = |n: u32| (mid as i32 + dir * n as i32) as u32;
            let outer = if dir < 0 { mid } else { hair.width() - 1 - mid };
            let Some(edge) = (1..=outer.min(r - l)).find(|&n| hair.get_pixel(at(n), y)[3] >= 220)
            else {
                continue;
            };
            let limit = edge.min(reach);
            if !(1..=limit.min(5)).any(|k| face.get_pixel(at(edge - k), y)[3] == 255) {
                continue;
            }
            let mut color = *hair.get_pixel(at(edge), y);
            for k in 1..=limit {
                let sample = *hair.get_pixel(at((edge + k).min(outer)), y);
                if sample[3] >= 220 {
                    color = sample;
                }
                let x = at(edge - k);
                if face.get_pixel(x, y)[3] == 255 && hair.get_pixel(x, y)[3] == 0 {
                    hair.put_pixel(x, y, color);
                }
            }
        }
    }
}

#[test]
fn cheek_fill_preserves_visible_pixels_and_source_ink() {
    let mut hair = RgbaImage::new(24, 12);
    let mut face = hair.clone();
    for x in 4..20 {
        face.put_pixel(x, 9, image::Rgba([1, 2, 3, 255]));
    }
    for x in [3, 20] {
        hair.put_pixel(x, 9, image::Rgba([4, 5, 6, 255]));
    }
    face.get_pixel_mut(6, 9)[3] = 180;
    let before = hair.clone();
    underpaint(&mut hair, &face, [4, 0, 19, 11]);
    for (x, y, p) in before.enumerate_pixels() {
        if face.get_pixel(x, y)[3] != 255 || p[3] > 0 {
            assert_eq!(p, hair.get_pixel(x, y));
        }
    }
    assert_eq!(hair.get_pixel(5, 9)[3], 255);
    assert_eq!(hair.get_pixel(17, 9)[3], 255);
    assert_eq!(hair.get_pixel(11, 9)[3], 0);
}

#[cfg(test)]
mod tests {
    #[test]
    fn compressed_strand_unfolds_without_moving_the_crown_or_relaxed_tip() {
        let uv = [[0.,0.], [1.,0.], [0.,0.5], [1.,0.5], [0.,1.], [1.,1.]];
        let tris = [[0,1,2], [1,3,2], [2,3,4], [3,5,4]];
        let mut xy = uv;
        xy[2][1] = -0.012;
        xy[3][1] = 0.016;
        super::preserve_strand_area(&mut xy, &uv, &tris, 0.3, 1., 0.66);
        assert_eq!(xy[..2], uv[..2]);
        assert_eq!(xy[4..], uv[4..]);
        assert!(tris.iter().all(|&t| super::tri_area2_uv(&xy, t) > 0.0));
        let mut uncompressed = uv;
        super::preserve_strand_area(&mut uncompressed, &uv, &tris, 0.3, 1., 0.66);
        assert_eq!(uncompressed, uv);
    }

    use super::*;

    fn fixture() -> LivePreview {
        let directory = tempfile::tempdir().unwrap();
        // A narrow crown cut, with different front and back crop heights. The
        // shared pixels are at x=87..88 and y=55..89 on the original canvas.
        for (file, x0, x1, y0, y1) in [
            ("hair_front.png", 30, 89, 4, 90),
            ("hair_back.png", 87, 104, 55, 155),
            ("face.png", 35, 90, 50, 115),
        ] {
            let mut image = RgbaImage::new(128, 224);
            for y in y0..y1 {
                for x in x0..x1 {
                    image.put_pixel(x, y, Rgba([220, 175, 90, 255]));
                }
            }
            image.save(directory.path().join(file)).unwrap();
        }
        let mut preview = LivePreview::default();
        let segmentation = Segmentation::import_png_folder(directory.path()).unwrap();
        preview.load_segmentation_headless(&segmentation);
        preview
    }

    fn hair(preview: &LivePreview, group: PartGroup) -> &CachedLayer {
        preview
            .layers
            .iter()
            .find(|layer| layer.group == group)
            .unwrap()
    }

    fn local(layer: &CachedLayer, [x, y]: [f32; 2]) -> [f32; 2] {
        [
            (x - layer.nx0) / (layer.nx1 - layer.nx0),
            (y - layer.ny0) / (layer.ny1 - layer.ny0),
        ]
    }

    #[test]
    fn shared_crown_uses_front_crop_pose_but_tips_keep_back_depth_and_xpbd() {
        let mut preview = fixture();
        let crown = [87.5 / 128.0, 66.5 / 224.0];
        let tip = [92.5 / 128.0, 154.5 / 224.0];
        let handles = [[0.009, -0.004]; 9];
        // Deliberately different strand displacements expose accidental reuse
        // of the back strand's local v when sampling the parent's physics.
        for chain in &mut preview.physics.chains {
            if chain.id == "hair_front" || chain.id.starts_with("hair_back") {
                for node in chain.nodes.iter_mut().skip(1) {
                    node.pos[0] += if chain.id == "hair_front" {
                        0.012
                    } else {
                        -0.018
                    };
                }
            }
        }
        assert!(preview.physics.sample("hair_front", 0.7).0 > 0.01);
        assert!(preview.physics.sample("hair_back_l", 1.0).0 < -0.01);
        for yaw in [-30.0, 0.0, 30.0] {
            for pitch in [-30.0, 0.0, 30.0] {
                preview.resolved.angle_x = yaw;
                preview.resolved.angle_y = pitch;
                preview.resolved.angle_z = 11.0;
                let back = hair(&preview, PartGroup::HairBack);
                let front = hair(&preview, PartGroup::HairFront);
                let root = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
                let pose = |part: &CachedLayer, attach, point| {
                    preview.deform_layer_vertex(part, attach, point, local(part, point), &handles)
                };
                let attached = pose(back, Some(root), crown);
                let expected = pose(front, None, crown);
                assert_eq!(attached, expected);
                assert_eq!(pose(back, Some(root), tip), pose(back, None, tip));
                if yaw == 0.0 && pitch == 0.0 {
                    assert_ne!(attached, pose(back, None, crown));
                    assert_ne!(pose(back, Some(root), tip), pose(front, None, tip));
                }
            }
        }
        assert_eq!(
            hair(&preview, PartGroup::HairBack).group,
            PartGroup::HairBack
        );
    }

    #[test]
    fn no_attachment_to_hidden_parent_empty_crop_or_distal_crossing() {
        let mut preview = fixture();
        let find =
            |p: &LivePreview| Root::find(hair(p, PartGroup::HairBack), &p.layers, 128.0, 224.0);
        let index = preview
            .layers
            .iter()
            .position(|l| l.group == PartGroup::HairFront)
            .unwrap();
        assert!(find(&preview).is_some());
        preview.layers[index].visible = false;
        assert!(find(&preview).is_none());
        preview.layers[index].visible = true;
        preview.layers[index].opacity = 0;
        assert!(find(&preview).is_none());
        preview.layers[index].opacity = 255;
        preview.layers[index].group = PartGroup::Accessory;
        assert!(find(&preview).is_none());
        preview.layers[index].group = PartGroup::HairFront;
        preview.layers[index].crop_rgba.fill(0);
        assert!(
            find(&preview).is_none(),
            "padded crop overlap is not an attachment"
        );
        // Move a painted parent to the tip. Overlap low on the strand must
        // remain free even when it crosses a long front lock in the drawing.
        preview.layers[index].crop_rgba.fill(255);
        preview.layers[index].ny0 = 135.0 / 224.0;
        preview.layers[index].ny1 = 1.0;
        assert!(find(&preview).is_none());
    }

    #[test]
    fn braid_inherits_the_attached_back_pose_and_keeps_its_own_tip() {
        let mut preview = fixture();
        // Reuse an existing crop as a side strand. This deliberately gives
        // the child the same root contact as the back layer.
        let side_idx = preview
            .layers
            .iter()
            .position(|l| l.group == PartGroup::HeadBase)
            .unwrap();
        let back = hair(&preview, PartGroup::HairBack);
        let mut braid = RgbaImage::new(back.crop_rgba.width(), back.crop_rgba.height());
        braid.fill(255);
        let bounds = (back.nx0, back.ny0, back.nx1, back.ny1);
        let side = &mut preview.layers[side_idx];
        side.group = PartGroup::HairSideL;
        side.crop_rgba = braid;
        (side.nx0, side.ny0, side.nx1, side.ny1) = bounds;
        preview.resolved.angle_x = -24.0;
        let side = hair(&preview, PartGroup::HairSideL);
        let back = hair(&preview, PartGroup::HairBack);
        let root = Root::find(side, &preview.layers, 128.0, 224.0).unwrap();
        let parent = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
        assert_eq!(root.parent.group, PartGroup::HairBack);
        assert_eq!(root.crown.unwrap().group, PartGroup::HairFront);
        let pose = |part: &CachedLayer, attach, point| {
            preview.deform_layer_vertex(part, attach, point, local(part, point), &[[0.0; 2]; 9])
        };
        let shared = [87.5 / 128.0, 66.5 / 224.0];
        let tip = [92.5 / 128.0, 154.5 / 224.0];
        assert_eq!(
            pose(side, Some(root), shared),
            pose(back, Some(parent), shared)
        );
        assert_ne!(pose(side, Some(root), shared), pose(side, None, shared));
        assert_eq!(pose(side, Some(root), tip), pose(side, None, tip));
    }

    #[test]
    fn head_angle_grid_preserves_triangle_orientation_and_neutral_positions() {
        let mut preview = fixture();
        preview.physics.config.enabled = false;
        let back = hair(&preview, PartGroup::HairBack);
        let root = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
        for &uv in &back.vertices_uv {
            let point = [
                back.nx0 + uv[0] * (back.nx1 - back.nx0),
                back.ny0 + uv[1] * (back.ny1 - back.ny0),
            ];
            let actual = preview.deform_layer_vertex(back, Some(root), point, uv, &[[0.0; 2]; 9]);
            assert!((actual.0 - point[0]).hypot(actual.1 - point[1]) < 1e-6);
        }
        for yaw in [-30.0, 0.0, 30.0] {
            for pitch in [-30.0, 0.0, 30.0] {
                preview.resolved.angle_x = yaw;
                preview.resolved.angle_y = pitch;
                let (_, stats) = preview.render_software_frame(128, 224, [0; 4]);
                assert_eq!(stats.inverted_triangles, 0, "yaw {yaw} pitch {pitch}");
            }
        }
    }
}

#[cfg(test)]
mod shared_crown_tests {
    use super::*;

    fn fixture() -> LivePreview {
        let directory = tempfile::tempdir().unwrap();
        // A narrow crown cut, with different front and back crop heights. The
        // shared pixels are at x=87..88 and y=55..89 on the original canvas.
        for (file, x0, x1, y0, y1) in [
            ("hair_front.png", 30, 89, 4, 90),
            ("hair_back.png", 87, 104, 55, 155),
            ("face.png", 35, 90, 50, 115),
        ] {
            let mut image = RgbaImage::new(128, 224);
            for y in y0..y1 {
                for x in x0..x1 {
                    image.put_pixel(x, y, Rgba([220, 175, 90, 255]));
                }
            }
            image.save(directory.path().join(file)).unwrap();
        }
        let mut preview = LivePreview::default();
        let segmentation = Segmentation::import_png_folder(directory.path()).unwrap();
        preview.load_segmentation_headless(&segmentation);
        preview
    }

    fn hair(preview: &LivePreview, group: PartGroup) -> &CachedLayer {
        preview
            .layers
            .iter()
            .find(|layer| layer.group == group)
            .unwrap()
    }

    fn local(layer: &CachedLayer, [x, y]: [f32; 2]) -> [f32; 2] {
        [
            (x - layer.nx0) / (layer.nx1 - layer.nx0),
            (y - layer.ny0) / (layer.ny1 - layer.ny0),
        ]
    }

    #[test]
    fn shared_crown_uses_front_crop_pose_but_tips_keep_back_depth_and_xpbd() {
        let mut preview = fixture();
        let crown = [87.5 / 128.0, 66.5 / 224.0];
        let tip = [92.5 / 128.0, 154.5 / 224.0];
        let handles = [[0.009, -0.004]; 9];
        // Deliberately different strand displacements expose accidental reuse
        // of the back strand's local v when sampling the parent's physics.
        for chain in &mut preview.physics.chains {
            if chain.id == "hair_front" || chain.id.starts_with("hair_back") {
                for node in chain.nodes.iter_mut().skip(1) {
                    node.pos[0] += if chain.id == "hair_front" {
                        0.012
                    } else {
                        -0.018
                    };
                }
            }
        }
        assert!(preview.physics.sample("hair_front", 0.7).0 > 0.01);
        assert!(preview.physics.sample("hair_back_l", 1.0).0 < -0.01);
        for yaw in [-30.0, 0.0, 30.0] {
            for pitch in [-30.0, 0.0, 30.0] {
                preview.resolved.angle_x = yaw;
                preview.resolved.angle_y = pitch;
                preview.resolved.angle_z = 11.0;
                let back = hair(&preview, PartGroup::HairBack);
                let front = hair(&preview, PartGroup::HairFront);
                let root = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
                let pose = |part: &CachedLayer, attach, point| {
                    preview.deform_layer_vertex(part, attach, point, local(part, point), &handles)
                };
                let attached = pose(back, Some(root), crown);
                let expected = pose(front, None, crown);
                assert_eq!(attached, expected);
                assert_eq!(pose(back, Some(root), tip), pose(back, None, tip));
                if yaw == 0.0 && pitch == 0.0 {
                    assert_ne!(attached, pose(back, None, crown));
                    assert_ne!(pose(back, Some(root), tip), pose(front, None, tip));
                }
            }
        }
        assert_eq!(
            hair(&preview, PartGroup::HairBack).base_group,
            PartGroup::HairBack
        );
    }

    #[test]
    fn no_attachment_to_hidden_parent_empty_crop_or_distal_crossing() {
        let mut preview = fixture();
        let find =
            |p: &LivePreview| Root::find(hair(p, PartGroup::HairBack), &p.layers, 128.0, 224.0);
        let index = preview
            .layers
            .iter()
            .position(|l| l.group == PartGroup::HairFront)
            .unwrap();
        assert!(find(&preview).is_some());
        preview.layers[index].visible = false;
        assert!(find(&preview).is_none());
        preview.layers[index].visible = true;
        preview.layers[index].opacity = 0;
        assert!(find(&preview).is_none());
        preview.layers[index].opacity = 255;
        preview.layers[index].group = PartGroup::Accessory;
        assert!(find(&preview).is_none());
        preview.layers[index].group = PartGroup::HairFront;
        preview.layers[index].crop_rgba.fill(0);
        assert!(
            find(&preview).is_none(),
            "padded crop overlap is not an attachment"
        );
        // Move a painted parent to the tip. Overlap low on the strand must
        // remain free even when it crosses a long front lock in the drawing.
        preview.layers[index].crop_rgba.fill(255);
        preview.layers[index].ny0 = 135.0 / 224.0;
        preview.layers[index].ny1 = 1.0;
        assert!(find(&preview).is_none());
    }

    #[test]
    fn braid_inherits_the_attached_back_pose_and_keeps_its_own_tip() {
        let mut preview = fixture();
        // Reuse an existing crop as a side strand. This deliberately gives
        // the child the same root contact as the back layer.
        let side_idx = preview
            .layers
            .iter()
            .position(|l| l.group == PartGroup::HeadBase)
            .unwrap();
        let back = hair(&preview, PartGroup::HairBack);
        let mut braid = RgbaImage::new(back.crop_rgba.width(), back.crop_rgba.height());
        braid.fill(255);
        let bounds = (back.nx0, back.ny0, back.nx1, back.ny1);
        let side = &mut preview.layers[side_idx];
        side.group = PartGroup::HairSideL;
        side.crop_rgba = braid;
        (side.nx0, side.ny0, side.nx1, side.ny1) = bounds;
        preview.resolved.angle_x = -24.0;
        let side = hair(&preview, PartGroup::HairSideL);
        let back = hair(&preview, PartGroup::HairBack);
        let root = Root::find(side, &preview.layers, 128.0, 224.0).unwrap();
        let parent = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
        assert_eq!(root.parent.group, PartGroup::HairBack);
        assert_eq!(root.crown.unwrap().group, PartGroup::HairFront);
        let pose = |part: &CachedLayer, attach, point| {
            preview.deform_layer_vertex(part, attach, point, local(part, point), &[[0.0; 2]; 9])
        };
        let shared = [87.5 / 128.0, 66.5 / 224.0];
        let tip = [92.5 / 128.0, 154.5 / 224.0];
        assert_eq!(
            pose(side, Some(root), shared),
            pose(back, Some(parent), shared)
        );
        assert_ne!(pose(side, Some(root), shared), pose(side, None, shared));
        assert_eq!(pose(side, Some(root), tip), pose(side, None, tip));
    }

    #[test]
    fn head_angle_grid_preserves_triangle_orientation_and_neutral_positions() {
        let mut preview = fixture();
        preview.physics.config.enabled = false;
        let back = hair(&preview, PartGroup::HairBack);
        let root = Root::find(back, &preview.layers, 128.0, 224.0).unwrap();
        for &uv in &back.vertices_uv {
            let point = [
                back.nx0 + uv[0] * (back.nx1 - back.nx0),
                back.ny0 + uv[1] * (back.ny1 - back.ny0),
            ];
            let actual = preview.deform_layer_vertex(back, Some(root), point, uv, &[[0.0; 2]; 9]);
            assert!((actual.0 - point[0]).hypot(actual.1 - point[1]) < 1e-6);
        }
        for yaw in [-30.0, 0.0, 30.0] {
            for pitch in [-30.0, 0.0, 30.0] {
                preview.resolved.angle_x = yaw;
                preview.resolved.angle_y = pitch;
                let (_, stats) = preview.render_software_frame(128, 224, [0; 4]);
                assert_eq!(stats.inverted_triangles, 0, "yaw {yaw} pitch {pitch}");
            }
        }
    }
}
