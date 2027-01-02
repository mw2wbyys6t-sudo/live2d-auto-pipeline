//! Shared rest-space joint field. Adjacent crops sample the same transform at
//! the same canvas point, including cuffs and shoes. All angles are in pixels.
use super::*;

#[derive(Clone, Copy)]
pub(super) struct Chain {
    hip: [f32; 2],
    knee: [f32; 2],
    side: usize,
}

impl Chain {
    pub(super) fn fit(layers: &[CachedLayer], side: usize) -> Option<Self> {
        let parts = layers
            .iter()
            .filter(|l| l.group == PartGroup::Legs && l.leg_side == side);
        // Keep footwear out of the joint fit. In an unsplit full leg, estimate
        // the knee from the shaft. A standalone boot has no reliable hip.
        let tallest = |lower: bool| {
            parts
                .clone()
                .filter(|l| {
                    let n = l._name.to_ascii_lowercase();
                    let shin = n.contains("calf")
                        || n.contains("shin")
                        || n.contains("lower_leg")
                        || n.contains("leg_lower")
                        || n.contains("小腿");
                    if lower {
                        shin
                    } else {
                        !shin && (n.contains("leg") || n.contains("thigh") || n.contains("腿"))
                    }
                })
                .max_by(|a, b| (a.ny1 - a.ny0).total_cmp(&(b.ny1 - b.ny0)))
        };
        let upper = tallest(false)?;
        let x_axis = |l: &CachedLayer, t: f32| {
            // Average several alpha rows to ignore thin outliers at a seam.
            let img = &l.crop_rgba;
            let mut sum = 0.0;
            let mut mass = 0.0;
            let start = ((t - 0.04).max(0.) * img.height() as f32) as u32;
            let end = ((t + 0.04).min(1.) * img.height() as f32).ceil() as u32;
            for y in start..end.min(img.height()) {
                for x in 0..img.width() {
                    let a = img.get_pixel(x, y)[3] as f32;
                    mass += a;
                    sum += a * (x as f32 + 0.5);
                }
            }
            let u = if mass > 0.0 {
                sum / mass / img.width() as f32
            } else {
                0.5
            };
            l.nx0 + (l.nx1 - l.nx0) * u
        };
        let length = upper.ny1 - upper.ny0;
        let hip = [x_axis(upper, 0.08), upper.ny0];
        let knee = if let Some(lower) = tallest(true).filter(|l| l.ny0 > hip[1] + length * 0.3) {
            [
                (x_axis(upper, 0.94) + x_axis(lower, 0.06)) * 0.5,
                (upper.ny1 + lower.ny0) * 0.5,
            ]
        } else {
            [x_axis(upper, 0.52), upper.ny0 + length * 0.52]
        };
        Some(Self { hip, knee, side })
    }

    pub(super) fn pose(self, point: [f32; 2], p: &RigParams, aspect: f32) -> (f32, f32) {
        let (hip, knee) = if self.side == 0 {
            (p.leg_l_angle, p.calf_l_angle)
        } else {
            (p.leg_r_angle, p.calf_r_angle)
        };
        let length = (self.knee[1] - self.hip[1]).max(0.001);
        let rotate = |[x, y]: [f32; 2], [cx, cy]: [f32; 2], angle: f32| {
            if angle == 0.0 {
                return [x, y];
            }
            let (s, c) = angle.to_radians().sin_cos();
            [
                cx + (x - cx) * c - (y - cy) * s / aspect,
                cy + (x - cx) * s * aspect + (y - cy) * c,
            ]
        };
        let blend =
            |start: f32, width: f32| smoothstep01(((point[1] - start) / width).clamp(0., 1.));
        let shin = rotate(
            point,
            self.knee,
            knee * blend(self.knee[1] - length * 0.19, length * 0.38),
        );
        let [x, y] = rotate(shin, self.hip, hip * blend(self.hip[1], length * 0.28));
        (x, y)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sleeve_and_wrist_keep_shared_canvas_points_at_large_angles() {
        let mut p = RigParams::default();
        let m = FaceMetrics {
            aspect: 2. / 3.,
            ..Default::default()
        };
        let phys = PygmalionPhysicsEngine::default();
        for angle in [-60., -35., 15., 60.] {
            p.arm_l_angle = angle;
            p.forearm_l_angle = -angle;
            for (x, y) in [(0.65, 0.41), (0.62, 0.44), (0.71, 0.53)] {
                let pose = |g, v| deform_vertex_25d(x, y, 0.4, v, g, &m, &p, &phys, &[[0.; 2]; 9]);
                let reference = pose(PartGroup::ArmLowerL, 0.5);
                assert_eq!(pose(PartGroup::ArmUpperL, 1.), reference);
                assert_eq!(pose(PartGroup::HandL, 0.), reference);
            }
        }
    }

    #[test]
    fn leg_keys_are_independent_and_keep_pixel_lengths() {
        let mut p = RigParams::default();
        let chain = Chain {
            hip: [0.6, 0.4],
            knee: [0.6, 0.65],
            side: 0,
        };
        let foot = [0.6, 0.9];
        assert_eq!(chain.pose(foot, &p, 0.5), (0.6, 0.9));
        p.apply_named("ParamLegLB", 30.0, 1.0, false);
        let (x, y) = chain.pose(foot, &p, 0.5);
        assert!((x - 0.35).abs() < 1e-5);
        assert!(((0.5 * (x - 0.6)).hypot(y - 0.65) - 0.25).abs() < 1e-5);
        assert_eq!(Chain { side: 1, ..chain }.pose(foot, &p, 0.5), (0.6, 0.9));
        p.apply_named("ParamLegLA", -18.0, 1.0, false);
        assert_eq!(chain.pose(chain.hip, &p, 0.5), (0.6, 0.4));
        assert!(chain.pose(chain.knee, &p, 0.5).0 > 0.6);
    }
    #[test]
    #[ignore = "requires a full-body layer manifest and output directory"]
    fn full_body_stride() {
        let manifest = std::path::PathBuf::from(std::env::var_os("STUDIO_LEGS").unwrap());
        let out = std::path::PathBuf::from(std::env::var_os("STUDIO_FRAMES").unwrap());
        std::fs::create_dir_all(&out).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&Segmentation::reopen(&manifest).unwrap());
        assert!(preview.legs.iter().all(Option::is_some));
        for (i, step) in [0., 1., -1., 0.5, -0.5].into_iter().enumerate() {
            for (id, val) in [
                ("ParamLegLA", -13.),
                ("ParamLegRA", 13.),
                ("ParamLegLB", 9.),
                ("ParamLegRB", -9.),
                ("ParamArmLA", -20.),
                ("ParamArmRA", 20.),
                ("ParamArmLB", -18.),
                ("ParamArmRB", 18.),
            ] {
                preview.resolved.apply_named(id, val * step, 1., false);
            }
            let (frame, stats) = preview.render_software_frame(640, 960, [31, 32, 50, 255]);
            frame.save(out.join(format!("stride-{i}.png"))).unwrap();
            println!("frame {i}: {:?} flipped", stats.inverted_triangles);
            assert_eq!(stats.inverted_triangles, 0);
        }
    }

    #[test]
    #[ignore = "requires layer manifest and output directory"]
    fn dance_render_loop() {
        let manifest = std::path::PathBuf::from(std::env::var_os("STUDIO_LEGS").unwrap());
        let out =
            std::path::PathBuf::from(std::env::var_os("STUDIO_FRAMES").unwrap()).join("dance");
        std::fs::create_dir_all(&out).unwrap();
        let mut preview = LivePreview::default();
        preview.load_segmentation_headless(&Segmentation::reopen(&manifest).unwrap());
        let mut editor = crate::motion::Editor::default();
        let clip = crate::motion::performance_document("dance", 1.).unwrap();
        std::fs::write(
            out.join("steps.motion3.json"),
            serde_json::to_vec_pretty(&clip).unwrap(),
        )
        .unwrap();
        editor.load_document(clip, "");
        editor.toggle_play();
        let mut defects = 0;
        let mut largest = 0f32;
        for i in 0..120 {
            preview.set_timeline_frame(editor.parameter_frame());
            preview.step_simulation(1. / 30., true);
            largest = largest.max(preview.resolved.leg_l_angle.abs());
            let (frame, stats) = preview.render_software_frame(384, 576, [31, 32, 50, 255]);
            defects += stats.inverted_triangles;
            frame.save(out.join(format!("step-{i:03}.png"))).unwrap();
            editor.advance(1. / 30.);
        }
        println!("120 frames, {defects} flipped, {largest} degrees");
        assert!(largest > 8.);
        assert_eq!(defects, 0);
    }
}
