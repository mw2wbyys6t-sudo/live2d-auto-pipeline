//! Offline, silent verification of the same timeline, 2.5D meshes and XPBD
//! solver used in the workbench. The camera is fixed across the whole clip.
use crate::{inference::Segmentation, live_preview::LivePreview, motion, param_mixer::RigParams};
use image::RgbaImage;
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    fs,
    io::Read,
    path::{Path, PathBuf},
    time::Instant,
};

const MAX_FRAMES: usize = 240;
const MAX_BYTES: u64 = 8 * 1024 * 1024;
const REPORT: &str = "motion_render_report.json";

fn frame_indices(duration: f64, fps: f64) -> Result<(usize, Vec<usize>), String> {
    if !(1.0..=240.0).contains(&fps) || !(duration > 0.0 && duration <= 600.0) {
        return Err("验证范围为 1–240 fps、最长 600 秒".into());
    }
    // Half-open interval [0, duration). Guard against a floating-point
    // rounding residue accidentally duplicating the final video frame.
    let count = ((duration * fps - 1e-8).ceil() as usize).max(1);
    let n = count.min(MAX_FRAMES);
    Ok((
        count,
        (0..n).map(|i| i * (count - 1) / (n - 1).max(1)).collect(),
    ))
}

fn alpha_bounds(image: &RgbaImage) -> Result<([u32; 4], usize, usize), String> {
    let (w, h) = image.dimensions();
    let mut rect = [w, h, 0, 0];
    let (mut filled, mut border) = (0, 0);
    for (x, y, pixel) in image.enumerate_pixels() {
        if pixel[3] == 0 {
            continue;
        }
        filled += 1;
        border += usize::from(x == 0 || y == 0 || x + 1 == w || y + 1 == h);
        rect = [
            rect[0].min(x),
            rect[1].min(y),
            rect[2].max(x + 1),
            rect[3].max(y + 1),
        ];
    }
    if filled == 0 {
        return Err("渲染结果完全透明".into());
    }
    Ok((rect, filled, border))
}

fn timeline(path: &Path) -> Result<(motion::Editor, f64, f64, Vec<String>), String> {
    let file = fs::File::open(path).map_err(|e| format!("读取动作失败：{e}"))?;
    let mut data = Vec::new();
    file.take(MAX_BYTES + 1)
        .read_to_end(&mut data)
        .map_err(|e| e.to_string())?;
    if data.len() as u64 > MAX_BYTES {
        return Err("动作文件超过 8 MiB".into());
    }
    let doc: Value = serde_json::from_slice(&data).map_err(|e| format!("动作 JSON 无效：{e}"))?;
    timeline_document(doc)
}

fn timeline_document(doc:Value) -> Result<(motion::Editor,f64,f64,Vec<String>),String> {
    motion::validate(&doc).map_err(|e| e.to_string())?;
    let duration = doc["Meta"]["Duration"].as_f64().unwrap();
    let fps = match &doc["Meta"]["Fps"] {
        Value::Null => 30.0,
        f => f.as_f64().ok_or("动作帧率无效")?,
    };
    let mut editor = motion::Editor::default();
    editor.load_document(doc, "离线验证");
    let mut ids = std::collections::BTreeSet::new();
    let mut unmapped = Vec::new();
    let defaults = json!(RigParams::default());
    // Probe the real mixer so newly supported parameter IDs do not need a
    // second, manually maintained allowlist in the export path.
    for (id, _) in editor.parameter_frame() {
        if id.trim().is_empty() || !ids.insert(id) {
            return Err(format!("参数 ID 为空或重复：{id}"));
        }
        let mut probe = RigParams::default();
        probe.apply_named(id, 0.375, 1.0, false);
        if json!(probe) == defaults {
            unmapped.push(id.to_owned());
        }
    }
    if ids.len() == unmapped.len() {
        return Err("没有可驱动工作台的参数轨道".into());
    }
    Ok((editor, duration, fps, unmapped))
}

pub fn export(layers: &Path, motion: &Path, out: &Path) -> Result<PathBuf, String> {
    output_available(out)?;
    let (editor, duration, fps, unmapped) = timeline(motion)?;
    let doc = Segmentation::reopen(layers).map_err(|e| format!("读取分层失败：{e}"))?;
    let mut preview = LivePreview::default();
    preview.load_segmentation_headless(&doc);
    render(doc,editor,duration,fps,unmapped,preview,out)
}

pub fn export_project(path:&Path,out:&Path) -> Result<PathBuf,String> {
    output_available(out)?;
    let path = crate::model_pack::resolve_project(path)?;
    let project = crate::project::open(&path).map_err(|e|e.to_string())?;
    let doc = project.layers.ok_or("项目没有图层")?;
    let mut preview = LivePreview::default();
    preview.load_segmentation_headless(&doc);
    project.settings.apply_preview(&mut preview)?;
    let (editor,duration,fps,unmapped) = timeline_document(project.settings.motion_document.ok_or("项目没有动作")?)?;
    render(doc,editor,duration,fps,unmapped,preview,out)
}

fn render(doc:Segmentation,mut editor:motion::Editor,duration:f64,fps:f64,unmapped:Vec<String>,mut preview:LivePreview,out:&Path) -> Result<PathBuf,String> {
    let start = Instant::now();
    output_available(out)?;
    let (w,h) = doc.image.dimensions();
    let (source_count,indices) = frame_indices(duration,fps)?;
    preview.auto_showcase = false;
    preview.auto_breath_blink = false;
    preview.mixer.idle_breath_blink = false;
    preview.physics.reset();
    let bindings: Vec<_> = preview
        .mesh_bindings()
        .into_iter()
        .map(|(name, group)| json!({"name":name,"group":format!("{group:?}")}))
        .collect();
    let mut view = [0.0_f32, 0.0, 1.0, 1.0];
    let mut samples = Vec::with_capacity(indices.len());
    let mut last = 0.0;
    for index in indices {
        let time = index as f64 / fps;
        let steps = ((time - last) * 60.0).round().max(1.0) as usize;
        let dt = (time - last) / steps as f64;
        let begin = Instant::now();
        for step in 1..=steps {
            editor.restore_playhead(if step == steps {
                time
            } else {
                last + dt * step as f64
            });
            let frame = editor.parameter_frame();
            if frame.iter().any(|(_, value)| !(*value as f32).is_finite()) {
                return Err(format!("第 {index} 帧参数超出数值范围"));
            }
            preview.set_timeline_frame(frame);
            if index == 0 {
                // Resolve the initial pose without advancing the animation
                // clock or injecting an implicit frame of showcase motion.
                preview.resolved = preview.mixer.resolve(&preview.params, None, 0.0, true);
            } else {
                preview.step_simulation(dt as f32, true);
            }
        }
        let simulation_ms = begin.elapsed().as_secs_f64() * 1000.0;
        last = time;
        if preview
            .physics
            .chains
            .iter()
            .flat_map(|c| &c.nodes)
            .any(|node| node.pos.iter().any(|v| !v.is_finite()))
        {
            return Err(format!("第 {index} 帧物理节点无效"));
        }
        let rect = preview.mesh_envelope()?;
        view = [
            view[0].min(rect[0]),
            view[1].min(rect[1]),
            view[2].max(rect[2]),
            view[3].max(rect[3]),
        ];
        samples.push((
            index,
            time,
            rect,
            preview.resolved.clone(),
            preview.physics.clone(),
            simulation_ms,
        ));
    }

    // Limit output size while keeping square pixels and all parts in view.
    let width = (view[2] - view[0]) * w as f32;
    let height = (view[3] - view[1]) * h as f32;
    let ratio = (768.0 / width.max(height)).min(1.0);
    let out_w = (width * ratio).round().max(1.0) as u32;
    let out_h = (height * ratio).round().max(1.0) as u32;
    let parent = out
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    fs::create_dir_all(parent).map_err(|e| e.to_string())?;
    let staging = tempfile::Builder::new()
        .prefix(".render-")
        .tempdir_in(parent)
        .map_err(|e| e.to_string())?;
    let mut frames = Vec::with_capacity(samples.len());
    let mut previous: Option<RgbaImage> = None;
    let (mut inverted, mut touching, mut outside, mut changed) = (0, 0, 0, 0);
    let mut peak_ms = 0_f32;
    for (n, (index, time, rect, resolved, physics, simulation_ms)) in
        samples.into_iter().enumerate()
    {
        editor.restore_playhead(time);
        let inputs: BTreeMap<_, _> = editor.parameter_frame().into_iter().collect();
        preview.resolved = resolved;
        preview.physics = physics;
        let (image, stats) = preview.render_software_view(out_w, out_h, [0; 4], view);
        let (bounds, filled, edge_pixels) =
            alpha_bounds(&image).map_err(|e| format!("第 {index} 帧：{e}"))?;
        let moved_pixels = previous.as_ref().map(|p| {
            image
                .pixels()
                .zip(p.pixels())
                .filter(|(a, b)| a != b)
                .count()
        });
        let exceeds_source = rect[0] < 0.0 || rect[1] < 0.0 || rect[2] > 1.0 || rect[3] > 1.0;
        outside += usize::from(exceeds_source);
        changed += usize::from(moved_pixels.is_some_and(|v| v > 0));
        touching += usize::from(edge_pixels > 0);
        inverted += stats.inverted_triangles;
        peak_ms = peak_ms.max(stats.frame_ms);
        let file = format!("frame_{n:04}.png");
        image
            .save(staging.path().join(&file))
            .map_err(|e| format!("保存 {file} 失败：{e}"))?;
        previous = Some(image);
        frames.push(json!({
            "file":file, "source_frame":index, "time":time,
            "parameters":inputs, "resolved":preview.resolved,
            "layer_count":stats.layer_count, "vertex_count":stats.vertex_count,
            "triangle_count":stats.triangle_count, "inverted_triangles":stats.inverted_triangles,
            "active_physics_chains":stats.active_physics_chains,
            "front_sway":preview.physics.front_sway_scalar(), "back_sway":preview.physics.back_sway_scalar(),
            "mesh_bounds_normalized":rect, "mesh_exceeds_source":exceeds_source,
            "alpha_bounds_xyxy":bounds, "nontransparent_pixels":filled, "edge_pixels":edge_pixels,
            "changed_rgba_pixels":moved_pixels, "frame_ms":stats.frame_ms, "simulation_ms":simulation_ms
        }));
    }
    let report = json!({
        "fit_video_pose":preview.fit_video_pose,
        "pose_fit_active_arm_l_arm_r_leg_l_leg_r":preview.active_pose_fit(),
        "schema_version":1, "renderer":"LivePreview::render_software_view",
        "source_canvas":[w,h], "output_canvas":[out_w,out_h], "viewport_normalized":view,
        "duration":duration, "fps":fps, "source_frame_count":source_count,
        "frame_count":frames.len(), "subsampled":frames.len()!=source_count,
        "changed_frame_transitions":changed, "unmapped_parameters":unmapped, "bindings":bindings,
        "total_inverted_triangles":inverted, "frames_touching_edge":touching,
        "frames_with_mesh_outside_source":outside, "max_frame_ms":peak_ms,
        "elapsed_ms":start.elapsed().as_secs_f64()*1000.0, "frames":frames
    });
    fs::write(
        staging.path().join(REPORT),
        serde_json::to_vec_pretty(&report).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())?;
    // Recheck after rendering in case the caller populated the destination.
    output_available(out)?;
    if out.exists() {
        fs::remove_dir(out).map_err(|e| e.to_string())?;
    }
    fs::rename(staging.path(), out).map_err(|e| e.to_string())?;
    Ok(out.join(REPORT))
}

fn output_available(out: &Path) -> Result<(), String> {
    match out.try_exists() {
        Ok(false) => Ok(()),
        Ok(true) if out.is_dir() => {
            if fs::read_dir(out)
                .map_err(|e| e.to_string())?
                .next()
                .is_none()
            {
                Ok(())
            } else {
                Err("请选用空目录，避免覆盖之前的渲染结果".into())
            }
        }
        Ok(true) => Err("输出路径必须是目录".into()),
        Err(e) => Err(e.to_string()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use image::Rgba;

    fn motion_fixture(root: &Path, curves: Value) -> PathBuf {
        let file = root.join("dance.motion3.json");
        fs::write(
            &file,
            json!({
                "Version":3, "Meta":{"Duration":0.3,"Fps":10},
                "Curves":curves
            })
            .to_string(),
        )
        .unwrap();
        file
    }

    fn track(id: &str) -> Value {
        json!({"Target":"Parameter","Id":id,"Segments":[0,0,0,0.1,25,0,0.3,-20]})
    }

    fn layers_fixture(root: &Path) -> PathBuf {
        let mut image = RgbaImage::new(40, 60);
        for y in 10..50 {
            for x in 12..28 {
                image.put_pixel(x, y, Rgba([100, 150, 200, 255]));
            }
        }
        image.save(root.join("body.png")).unwrap();
        let file = root.join("layers.json");
        fs::write(
            &file,
            json!({
                "model":"test fixture",
                "canvas":[40,60],
                "layers":[{"id":"body","name":"Body","file":"body.png"}]
            })
            .to_string(),
        )
        .unwrap();
        file
    }

    #[test]
    fn sampling_is_bounded_ordered_and_half_open() {
        assert_eq!(frame_indices(4.2, 10.0).unwrap(), (42, (0..42).collect()));
        assert_eq!(frame_indices(0.001, 30.0).unwrap(), (1, vec![0]));
        let (count, samples) = frame_indices(600.0, 240.0).unwrap();
        assert_eq!(count, 144000);
        assert_eq!(samples.len(), MAX_FRAMES);
        assert_eq!((samples[0], *samples.last().unwrap()), (0, count - 1));
        assert!(samples.windows(2).all(|p| p[0] < p[1]));
        for (duration, fps) in [
            (0.0, 30.0),
            (601.0, 30.0),
            (1.0, 0.0),
            (1.0, 241.0),
            (f64::NAN, 30.0),
            (1.0, f64::INFINITY),
        ] {
            assert!(frame_indices(duration, fps).is_err());
        }
    }

    #[test]
    fn alpha_bounds_count_visible_and_border_pixels() {
        let mut image = RgbaImage::new(4, 3);
        assert!(alpha_bounds(&image).is_err());
        image.put_pixel(0, 0, Rgba([1, 2, 3, 1]));
        image.put_pixel(2, 1, Rgba([1, 2, 3, 255]));
        assert_eq!(alpha_bounds(&image).unwrap(), ([0, 0, 3, 2], 2, 1));
    }

    #[test]
    fn unknown_tracks_are_reported_and_duplicate_ids_rejected() {
        let root = tempfile::tempdir().unwrap();
        let path = motion_fixture(
            root.path(),
            json!([track("ParamBodyAngleZ"), track("Unmapped")]),
        );
        assert_eq!(timeline(&path).unwrap().3, ["Unmapped"]);
        let path = motion_fixture(root.path(), json!([track("Unmapped")]));
        assert!(timeline(&path).is_err());
        let path = motion_fixture(
            root.path(),
            json!([track("ParamBodyAngleZ"), track("ParamBodyAngleZ")]),
        );
        assert!(timeline(&path).is_err());
    }

    #[test]
    fn existing_output_is_preserved_before_reading_inputs() {
        let root = tempfile::tempdir().unwrap();
        let out = root.path().join("result");
        fs::create_dir(&out).unwrap();
        fs::write(out.join("keep.txt"), b"previous result").unwrap();
        assert!(
            export(
                Path::new("missing layers"),
                Path::new("missing motion"),
                &out
            )
            .unwrap_err()
            .contains("空目录")
        );
        assert_eq!(fs::read(out.join("keep.txt")).unwrap(), b"previous result");
        assert!(export_project(Path::new("missing project"), &out)
            .unwrap_err().contains("空目录"));
        assert_eq!(fs::read(out.join("keep.txt")).unwrap(), b"previous result");
        let file = root.path().join("file");
        fs::write(&file, b"keep").unwrap();
        assert!(output_available(&file).is_err());
        assert_eq!(fs::read(file).unwrap(), b"keep");
    }

    #[test]
    fn software_export_is_textured_transparent_and_repeatable() {
        let root = tempfile::tempdir().unwrap();
        let layers = layers_fixture(root.path());
        let motion = motion_fixture(root.path(), json!([track("ParamBodyAngleZ")]));
        let first = root.path().join("first");
        let second = root.path().join("second");
        fs::create_dir(&first).unwrap();
        let report = export(&layers, &motion, &first).unwrap();
        let report: Value = serde_json::from_slice(&fs::read(report).unwrap()).unwrap();
        assert_eq!(report["source_frame_count"], 3);
        assert_eq!(report["frame_count"], 3);
        assert_eq!(report["subsampled"], false);
        assert_eq!(report["total_inverted_triangles"], 0);
        assert_eq!(report["frames_touching_edge"], 0);
        assert_eq!(report["changed_frame_transitions"], 2);
        export(&layers, &motion, &second).unwrap();
        let mut previous: Option<RgbaImage> = None;
        for frame in report["frames"].as_array().unwrap() {
            let file = frame["file"].as_str().unwrap();
            let image = image::open(first.join(file)).unwrap().into_rgba8();
            assert_eq!(image, image::open(second.join(file)).unwrap().into_rgba8());
            assert!(image.pixels().any(|p| p[3] == 0));
            assert!(
                image
                    .pixels()
                    .any(|p| p[0] == 100 && p[1] == 150 && p[2] == 200 && p[3] == 255)
            );
            let (bounds, filled, border) = alpha_bounds(&image).unwrap();
            assert_eq!(json!(bounds), frame["alpha_bounds_xyxy"]);
            assert_eq!(json!(filled), frame["nontransparent_pixels"]);
            assert_eq!(json!(border), frame["edge_pixels"]);
            if let Some(before) = previous {
                let changed = image
                    .pixels()
                    .zip(before.pixels())
                    .filter(|(a, b)| a != b)
                    .count();
                assert_eq!(json!(changed), frame["changed_rgba_pixels"]);
            } else {
                assert!(frame["changed_rgba_pixels"].is_null());
            }
            previous = Some(image);
        }
    }
}
