//! Eyelid compositing shared by the live and headless preview.
use super::{CachedLayer, PartGroup, RigParams, Segmentation, build_adaptive_mesh};
use image::{Rgba, RgbaImage};

type Bounds = (u32, u32, u32, u32);

/// A generated lid contains a skin patch and a dark stroke. The center of
/// that stroke gives us a stable closure line for the moving eye.
#[derive(Clone, Copy, Debug)]
pub(super) struct Blink {
    close_y: f32,
    expanded_brow: Option<PartGroup>,
}

impl Blink {
    pub(super) fn compress(self, y: f32, open: f32) -> f32 {
        self.close_y + (y - self.close_y) * (0.08 + 0.92 * open.clamp(0., 1.))
    }
}

fn ramp(t: f32) -> f32 {
    let x = t.clamp(0., 1.);
    x * x * (3. - 2. * x)
}

/// Both rendering paths use the same curve. Never independently dissolve
/// the pupil and the white over the face while the aperture is still open.
pub(super) fn alpha(
    group: PartGroup,
    visible: bool,
    opacity: u8,
    p: &RigParams,
    fits: [Option<Blink>; 2],
) -> Option<f32> {
    use PartGroup::*;
    let (open, fit) = match group {
        IrisL | EyeWhiteL | EyelidL => (p.eye_l_open, fits[0]),
        IrisR | EyeWhiteR | EyelidR => (p.eye_r_open, fits[1]),
        _ => return None,
    };
    let base = opacity as f32 / 255.;
    let lid = matches!(group, EyelidL | EyelidR);
    Some(match (lid, visible, fit.is_some()) {
        (true, true, _) => base,
        (true, false, true) => base * (1. - ramp((open - 0.12) / 0.10)),
        (true, false, false) => ((0.54 - open) / 0.34).clamp(0., 1.),
        (false, false, _) => 0.,
        (false, true, true) => base * ramp((open - 0.07) / 0.07),
        (false, true, false) => base * ((open - 0.18) / 0.28).clamp(0., 1.),
    })
}

/// Cache-only changes. No changes to the source layers, PSD or saved project.
/// Limit the fit to the Studio-generated, opaque open/closed pair. Visible
/// lash artwork, custom layer names and unpaired imported art keep their rig.
pub(super) fn prepare(
    seg: &Segmentation,
    images: &mut [RgbaImage],
    boxes: &mut [Option<Bounds>],
) -> [Option<Blink>; 2] {
    let find = |name: &str, visible: bool| {
        seg.layers.iter().position(|l| {
            l.name == name
                && l.visible == visible
                && l.group_visible()
                && l.preview_opacity() == 255
        })
    };
    let Some(face) = find("face", true) else {
        return [None; 2];
    };
    ["left", "right"].map(|side| {
        let white = find(&format!("eyewhite_{side}"), true)?;
        let lid = find(&format!("eyelid_{side}"), false)?;
        let iris = find(&format!("irides_{side}"), true)?;
        let (fx, _, fx1, _) = boxes[face]?;
        let (x0, y0, x1, y1) = boxes[white]?;
        let (lx, ly, lx1, ly1) = boxes[lid]?;
        let (w, h) = (x1 - x0 + 1, y1 - y0 + 1);
        if w < 5
            || h < 4
            || w > 512
            || h > 512
            || (lx1 - lx + 5) * 100 > (fx1 - fx + 1) * 54
            || lx1 - lx > w + w / 2
            || ly1 - ly > h + h / 2
            || lx > x0 + w / 4
            || lx1 + w / 4 < x1
            || ly > y0 + h / 4
            || ly1 + h / 4 < y1
        {
            return None;
        }
        let mask = largest_component(&images[white], boxes[white]?);
        let mut pixels = Vec::new();
        let mut bounds = (x1, y1, x0, y0);
        let mut area = 0;
        for (i, &inside) in mask.iter().enumerate() {
            if !inside {
                continue;
            }
            area += 1;
            let (x, y) = (x0 + i as u32 % w, y0 + i as u32 / w);
            include(&mut bounds, x, y);
            let p = *images[lid].get_pixel(x, y);
            if p[3] >= 240 {
                pixels.push((p, y));
            }
        }
        if pixels.len() < 12 || pixels.len() * 5 < area * 4 {
            return None;
        }
        let mut skin = Rgba([255u8; 4]);
        for ch in 0..3 {
            let mid = pixels.len() / 2;
            skin[ch] = pixels.select_nth_unstable_by_key(mid, |(p, _)| p[ch]).1.0[ch];
        }
        let light = |c: Rgba<u8>| c[0] as i32 + c[1] as i32 * 2 + c[2] as i32;
        let mut dark = 0;
        let mut sum_y = 0.;
        let mut solid = 0;
        for (p, y) in pixels {
            let d = light(skin) - light(p);
            solid += usize::from(d.abs() <= 52);
            if d > 144 {
                dark += 1;
                sum_y += y as f32 + 0.5;
            }
        }
        if solid * 2 < area || dark * 100 < area * 2 || dark * 3 > area {
            return None;
        }
        let close = sum_y / dark as f32;
        let span = (bounds.3 - bounds.1 + 1) as f32;
        let relative = (close - bounds.1 as f32) / span;
        if !(0.25..=0.78).contains(&relative) {
            return None;
        }

        // Some generated masks also carry part of a brow in the iris,
        // sclera and lid, and a tiny stray speck may double the eye height.
        // Locate the brow spatially. Older files use opposite side labels.
        let center = (bounds.0 + bounds.2) / 2;
        let brow = ["eyebrow_L", "eyebrow_R"]
            .into_iter()
            .filter_map(|name| {
                let id = find(name, true)?;
                let (bx, by, ex, ey) = boxes[id]?;
                (center.abs_diff((bx + ex) / 2) < w / 2
                    && ey <= bounds.1 + h / 8
                    && bounds.1.saturating_sub(ey) <= h
                    && ex - bx < 2 * w
                    && ey - by < h)
                    .then_some(id)
            })
            .next();
        let mut changed = false;
        let mut expanded_brow = None;
        for (i, &inside) in mask.iter().enumerate() {
            let (x, y) = (x0 + i as u32 % w, y0 + i as u32 / w);
            if inside {
                // Remove the ghost eye under the moving layers, using the
                // neutral fill sampled from this eye's own closed patch.
                fill(&mut images[face], x, y, skin);
            } else if y < bounds.1 + (bounds.3 - bounds.1) / 4
                && images[white].get_pixel(x, y)[3] > 4
            {
                let pigment = *images[iris].get_pixel(x, y);
                if let Some(id) =
                    brow.filter(|_| pigment[3] > 4 && light(pigment) < light(skin) - 40)
                {
                    if images[id].get_pixel(x, y)[3] < pigment[3] {
                        images[id].put_pixel(x, y, pigment);
                        include(boxes[id].as_mut().unwrap(), x, y);
                        expanded_brow = Some(if seg.layers[id].name == "eyebrow_L" {
                            PartGroup::BrowL
                        } else {
                            PartGroup::BrowR
                        });
                    }
                    fill(&mut images[face], x, y, skin);
                } else if pigment[3] > 4 && brow.is_none() {
                    continue;
                }
                for id in [white, iris, lid] {
                    images[id].put_pixel(x, y, Rgba([0; 4]));
                }
                changed = true;
            }
        }
        if changed {
            for id in [white, iris, lid] {
                boxes[id] = local_bounds(&images[id], boxes[id]?);
            }
        }
        // Clean the antialias fringe as well. The matte can be larger than
        // the eye (especially at low resolution). Transparent texels must
        // carry skin RGB for the software renderer's bilinear interpolation.
        let (a, b, c, d) = boxes[lid]?;
        for y in b.saturating_sub(1)..=(d + 1).min(images[face].height() - 1) {
            for x in a.saturating_sub(1)..=(c + 1).min(images[face].width() - 1) {
                if images[lid].get_pixel(x, y)[3] > 4 {
                    fill(&mut images[face], x, y, skin);
                } else {
                    fill(&mut images[lid], x, y, skin);
                    let mask_x = x.clamp(x0, x1);
                    let mask_y = y.clamp(y0, y1);
                    let nearby =
                        (mask_y.saturating_sub(1).max(y0)..=(mask_y + 1).min(y1)).any(|j| {
                            (mask_x.saturating_sub(1).max(x0)..=(mask_x + 1).min(x1))
                                .any(|i| mask[((j - y0) * w + i - x0) as usize])
                        });
                    if nearby
                        && x.abs_diff(mask_x) <= 1
                        && y.abs_diff(mask_y) <= 1
                        && light(*images[face].get_pixel(x, y)) > light(skin) + 54
                    {
                        fill(&mut images[face], x, y, skin);
                    }
                }
            }
        }
        if let Some(id) = brow {
            let (a, b, c, d) = boxes[id]?;
            for y in b..=d {
                for x in a..=c {
                    if images[id].get_pixel(x, y)[3] <= 200 {
                        continue;
                    }
                    fill(&mut images[face], x, y, skin);
                    // In split brow fragments a strip of linework can remain in
                    // the base, immediately below the old stroke. Never search
                    // below the top of the actual eye or outside the brow width.
                    if expanded_brow.is_some() {
                        let depth = ((bounds.3 - bounds.1) / 10).clamp(1, 5);
                        for yy in y + 1..=(y + depth).min(bounds.1.saturating_sub(1)) {
                            if light(*images[face].get_pixel(x, yy)) + 70 < light(skin) {
                                fill(&mut images[face], x, yy, skin);
                            }
                        }
                    }
                }
            }
        }
        Some(Blink {
            close_y: close / images[face].height() as f32,
            expanded_brow,
        })
    })
}

/// A legacy project's auto-generated mesh may cover only the old brow
/// fragment. Use a temporary preview mesh for these recovered pixels only.
/// User-authored bindings, keyforms and edited vertices always take priority.
pub(super) fn recover_mesh(layer: &CachedLayer, fits: [Option<Blink>; 2]) -> Option<CachedLayer> {
    if !matches!(layer.group, PartGroup::BrowL | PartGroup::BrowR)
        || !fits
            .iter()
            .flatten()
            .any(|fit| fit.expanded_brow == Some(layer.group))
        || layer.base_group != layer.group
        || layer.keyforms.is_some()
    {
        return None;
    }
    let mut bounds: [f32; 4] = [1., 1., 0., 0.];
    for (v, uv) in layer.vertices_uv.iter().zip(&layer.texture_uv) {
        if (v[0] - uv[0]).abs() > 1e-4 || (v[1] - uv[1]).abs() > 1e-4 {
            return None;
        }
        bounds[0] = bounds[0].min(uv[0]);
        bounds[1] = bounds[1].min(uv[1]);
        bounds[2] = bounds[2].max(uv[0]);
        bounds[3] = bounds[3].max(uv[1]);
    }
    if bounds[2] - bounds[0] > 0.72 && bounds[3] - bounds[1] > 0.72 {
        return None;
    }
    let (vertices_uv, triangles) = build_adaptive_mesh(&layer.crop_rgba, 8, 10, false);
    Some(CachedLayer {
        id: layer.id.clone(),
        _name: layer._name.clone(),
        group: layer.group,
        base_group: layer.base_group,
        visible: layer.visible,
        opacity: layer.opacity,
        texture: layer.texture.clone(),
        crop_rgba: layer.crop_rgba.clone(),
        nx0: layer.nx0,
        ny0: layer.ny0,
        nx1: layer.nx1,
        ny1: layer.ny1,
        texture_uv: vertices_uv.clone(),
        vertices_uv,
        keyforms: None,
        triangles,
    })
}

fn fill(img: &mut RgbaImage, x: u32, y: u32, skin: Rgba<u8>) {
    let p = img.get_pixel_mut(x, y);
    p.0[..3].copy_from_slice(&skin.0[..3]);
}

fn include(b: &mut Bounds, x: u32, y: u32) {
    *b = (b.0.min(x), b.1.min(y), b.2.max(x), b.3.max(y));
}

fn local_bounds(img: &RgbaImage, (x0, y0, x1, y1): Bounds) -> Option<Bounds> {
    let mut b = (x1, y1, x0, y0);
    let mut any = false;
    for y in y0..=y1 {
        for x in x0..=x1 {
            if img.get_pixel(x, y)[3] > 4 {
                include(&mut b, x, y);
                any = true;
            }
        }
    }
    any.then_some(b)
}

/// Eight-connected components over the local eye crop, never the full canvas.
fn largest_component(image: &RgbaImage, (x0, y0, x1, y1): Bounds) -> Vec<bool> {
    let (w, h) = ((x1 - x0 + 1) as usize, (y1 - y0 + 1) as usize);
    let mut seen = vec![false; w * h];
    let mut largest = Vec::new();
    let mut component = Vec::new();
    for i in 0..(w * h) {
        if seen[i] || image.get_pixel(x0 + (i % w) as u32, y0 + (i / w) as u32)[3] <= 4 {
            continue;
        }
        seen[i] = true;
        component.clear();
        component.push(i);
        let mut p = 0;
        while p < component.len() {
            let (x, y) = (component[p] % w, component[p] / w);
            for yy in y.saturating_sub(1)..=(y + 1).min(h - 1) {
                for xx in x.saturating_sub(1)..=(x + 1).min(w - 1) {
                    let j = yy * w + xx;
                    if !seen[j] && image.get_pixel(x0 + xx as u32, y0 + yy as u32)[3] > 4 {
                        seen[j] = true;
                        component.push(j);
                    }
                }
            }
            p += 1;
        }
        if component.len() > largest.len() {
            std::mem::swap(&mut component, &mut largest);
        }
    }
    seen.fill(false);
    for i in largest {
        seen[i] = true;
    }
    seen
}

#[cfg(test)]
mod tests {
    use super::super::{LivePreview, RigParams};
    use super::{Blink, PartGroup::*, Rgba, RgbaImage, Segmentation, alpha, recover_mesh};

    #[test]
    fn fitted_blink_does_not_double_expose_the_half_open_eye() {
        let fit = Blink {
            close_y: 0.5,
            expanded_brow: None,
        };
        let fits = [Some(fit); 2];
        for i in 0..=100 {
            let open = i as f32 / 100.;
            let p = RigParams {
                eye_l_open: open,
                eye_r_open: 1.,
                ..Default::default()
            };
            let opacity = |group, visible| alpha(group, visible, 255, &p, fits).unwrap();
            let white = opacity(EyeWhiteL, true);
            let iris = opacity(IrisL, true);
            let closed = opacity(EyelidL, false);
            assert_eq!(white, iris);
            assert!(white.max(closed) > 0.90);
            if open >= 0.22 {
                assert_eq!((white, closed), (1., 0.));
            }
            if open <= 0.07 {
                assert_eq!((white, closed), (0., 1.));
            }
            assert_eq!(opacity(EyelidR, false), 0.);
            assert_eq!(opacity(IrisR, true), 1.);
            assert_eq!(opacity(IrisL, false), 0.);
            assert!(fit.compress(0.6, open) > fit.compress(0.4, open));
        }
    }

    fn fixture() -> Segmentation {
        let root = tempfile::tempdir().unwrap();
        let skin = Rgba([220, 160, 140, 255]);
        let ink = Rgba([38, 19, 22, 255]);
        let white = Rgba([255, 255, 255, 255]);
        let names = [
            "face",
            "eyelid_left",
            "eyewhite_left",
            "irides_left",
            "eyebrow_R",
        ];
        for (i, name) in names.iter().enumerate() {
            let mut image = RgbaImage::new(64, 56);
            if i == 0 {
                image = RgbaImage::from_pixel(64, 56, skin);
            }
            for y in 22..30 {
                for x in 9..25 {
                    let pixel = match i {
                        0 | 2 => white,
                        1 if y == 26 => ink,
                        1 => skin,
                        3 if (14..20).contains(&x) => ink,
                        _ => continue,
                    };
                    image.put_pixel(x, y, pixel);
                }
            }
            for x in 10..=20 {
                match i {
                    1 => image.put_pixel(x, 17, skin),
                    2 => image.put_pixel(x, 17, white),
                    3 => image.put_pixel(x, 17, ink),
                    4 if x < 15 => image.put_pixel(x, 16, ink),
                    _ => (),
                }
            }
            image.save(root.path().join(format!("{name}.png"))).unwrap();
        }
        let mut result = Segmentation::import_png_folder(root.path()).unwrap();
        result
            .layers
            .sort_by_key(|layer| names.iter().position(|n| *n == layer.name).unwrap());
        result.layers[1].visible = false;
        result
    }

    #[test]
    fn fitted_eye_cleans_cache_and_keeps_source_and_authored_mesh_intact() {
        let seg = fixture();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&seg);
        let fits = preview.metrics.blinks;
        assert!(fits[0].is_some() && fits[1].is_none());
        assert_eq!(fits[0].unwrap().expanded_brow, Some(BrowR));
        let face = preview.layers.iter().find(|l| l.group == HeadBase).unwrap();
        assert_eq!(face.crop_rgba.get_pixel(17, 23)[0], 220);
        assert_eq!(seg.layer_image(0).get_pixel(17, 23)[0], 255);
        assert_eq!(seg.layer_image(3).get_pixel(18, 17)[3], 255);
        assert!(preview.metrics.eye_l_rect[1] > 17. / 56.);
        let brow = preview
            .layers
            .iter_mut()
            .find(|l| l.group == BrowR)
            .unwrap();
        assert_eq!(brow.crop_rgba.width(), 15);
        assert!(recover_mesh(brow, fits).is_none());
        for value in &mut brow.texture_uv {
            value[0] *= 0.4;
        }
        brow.vertices_uv = brow.texture_uv.clone();
        assert!(recover_mesh(brow, fits).is_some());
        brow.vertices_uv[0][0] += 0.1;
        assert!(recover_mesh(brow, fits).is_none());
    }

    #[test]
    fn unmatched_lid_custom_opacity_and_visible_lashes_keep_previous_behavior() {
        let mut seg = fixture();
        let mut preview = LivePreview::default();
        for index in 0..4 {
            seg.layers[index].opacity = 110;
            preview.load_segmentation_headless(&seg);
            assert!(preview.metrics.blinks.iter().all(Option::is_none));
            seg.layers[index].opacity = 255;
        }
        seg.layers[1].visible = true;
        preview.load_segmentation_headless(&seg);
        assert!(preview.metrics.blinks.iter().all(Option::is_none));
        let p = RigParams {
            eye_l_open: 0.35,
            ..Default::default()
        };
        assert_eq!(alpha(EyelidL, true, 110, &p, [None; 2]), Some(110. / 255.));
        assert!(alpha(IrisL, true, 255, &p, [None; 2]).unwrap() < 0.7);
        assert!(alpha(HeadBase, true, 255, &p, [None; 2]).is_none());
    }

    #[test]
    #[ignore = "optional readback of local projects, see docs/audit/028_NATIVE_EYES.md"]
    fn render_local_eye_series() {
        use std::path::PathBuf;
        let projects = PathBuf::from(std::env::var_os("PYGMALION_EYE_FIXTURES").unwrap());
        let output = PathBuf::from(std::env::var_os("PYGMALION_EYE_OUTPUT").unwrap());
        assert!(!output.exists());
        std::fs::create_dir(&output).unwrap();
        let mut paths = std::fs::read_dir(projects)
            .unwrap()
            .map(|f| f.unwrap().path().join("project.json"))
            .filter(|p| p.is_file())
            .collect::<Vec<_>>();
        paths.sort();
        assert!(!paths.is_empty());
        for (i, path) in paths.iter().enumerate() {
            let opened = crate::project::open(path).unwrap();
            let mut preview = LivePreview::default();
            preview.load_segmentation_headless(&opened.layers.unwrap());
            opened.settings.apply_preview(&mut preview).unwrap();
            let m = preview.metrics;
            let view = [
                m.center_x - m.width * 0.52,
                m.center_y - m.height * 0.33,
                m.center_x + m.width * 0.52,
                m.center_y + m.height * 0.24,
            ];
            let mut first = None;
            for (j, (l, r, brow, turn)) in [
                (1., 1., 0., 0.),
                (0.55, 0.55, 0., 0.),
                (0.35, 0.35, 0., 0.),
                (0.20, 0.20, 0., 0.),
                (0., 0., 0., 0.),
                (0., 1., 0., 0.),
                (1., 0., 0., 0.),
                (1., 1., 0.72, 0.),
                (0.45, 0.45, 0.2, 25.),
                (0., 0., 0., -25.),
                (1., 1., 0., 0.),
            ]
            .into_iter()
            .enumerate()
            {
                preview.resolved = RigParams {
                    eye_l_open: l,
                    eye_r_open: r,
                    brow_l_y: brow,
                    brow_r_y: brow,
                    angle_x: turn,
                    ..Default::default()
                };
                let (img, stats) = preview.render_software_view(320, 168, [24, 24, 45, 255], view);
                assert_eq!(stats.inverted_triangles, 0, "project {i}, pose {j}");
                if j == 10 {
                    assert_eq!(first.as_ref(), Some(&img));
                }
                img.save(output.join(format!("face-{i}-{j:02}.png")))
                    .unwrap();
                if j == 0 {
                    first = Some(img);
                }
            }
        }
    }
}
