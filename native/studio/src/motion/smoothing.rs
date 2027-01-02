//! Densify linear video tracks without moving the capture's observations.
//! Keep the unsmoothed version only for this editor session. Projects and
//! motion3 files always carry the editable curves currently being played.
use std::collections::HashSet;

use super::{Editor, MAX_MOTION_BYTES, Value, egui, endpoints, update_counts};

const MAX_KEYS: usize = 300_000;
const TOO_LARGE: &str = "补帧结果过大，请缩短动作或降低目标帧率";

pub(super) struct Snapshot {
    raw: Value,
    // Compare on an explicit switch/restore, never per frame. Include metadata
    // and any future editor changes, not just edits to the selected channel.
    generated: Vec<u8>,
    conflict: bool,
}

impl Editor {
    pub(super) fn smoothing_controls(&mut self, ui: &mut egui::Ui) {
        let Some(doc) = &self.document else { return };
        let rate = doc["Meta"]["Fps"].as_f64().unwrap_or_default();
        let ready = self.retarget_rx.is_none();
        ui.horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = 4.0;
            ui.label(format!("补帧 · {rate:.0} fps")).on_hover_text(
                "仅处理线性参数轨道。保留原始关键帧和时长，补帧结果可编辑、可另存。",
            );
            for fps in [50, 60] {
                if ui
                    .add_enabled(
                        ready && rate != fps as f64,
                        egui::Button::new(fps.to_string()).small(),
                    )
                    .on_hover_text(format!("从原始轨道平滑补帧至 {fps} fps"))
                    .clicked()
                    && let Err(error) = self.change_smoothing(Some(fps))
                {
                    self.set_err(error);
                }
            }
            if ui
                .add_enabled(
                    ready && self.smoothing.is_some(),
                    egui::Button::new("还原").small(),
                )
                .on_hover_text("还原本次补帧前的动作。打开其他动作或关闭工程后，原始快照会释放。")
                .clicked()
                && let Err(error) = self.change_smoothing(None)
            {
                self.set_err(error);
            }
        });
        if self.smoothing.as_ref().is_some_and(|s| s.conflict)
            && ui
                .small_button("保留当前编辑并释放原始快照")
                .on_hover_text("当前关键帧不变，后续补帧从当前编辑版本开始。")
                .clicked()
        {
            self.smoothing = None;
            self.set_ok("已保留编辑，原始快照已释放");
        }
    }

    fn change_smoothing(&mut self, target: Option<u32>) -> Result<(), &'static str> {
        if self.retarget_rx.is_some() {
            return Err("请等待视频动作重定向完成");
        }
        let doc = self.document.as_ref().ok_or("请先载入动作")?;
        if let Some(snapshot) = &mut self.smoothing
            && serde_json::to_vec(doc).map_err(|_| "无法核对当前动作")? != snapshot.generated
        {
            snapshot.conflict = true;
            return Err("补帧后有手动编辑，已取消切换或还原。请先另存当前动作。");
        }
        if let Some(fps) = target {
            let source = self.smoothing.as_ref().map_or(doc, |s| &s.raw);
            let next = resample(source, fps)?;
            let generated = serde_json::to_vec(&next).map_err(|_| "无法保存补帧后的动作")?;
            // Include the newline emitted by save(). Never create an output
            // that cannot be read back by the native motion loader.
            if generated.len() as u64 >= MAX_MOTION_BYTES {
                return Err(TOO_LARGE);
            }
            let count = next["Meta"]["TotalPointCount"].as_u64().unwrap_or_default();
            let previous = self.document.replace(next).expect("document checked");
            let raw = self.smoothing.take().map_or(previous, |s| s.raw);
            self.smoothing = Some(Snapshot {
                raw,
                generated,
                conflict: false,
            });
            self.set_ok(format!(
                "已补帧至 {fps} fps · {count} 个关键帧 · 另存时请填写新路径"
            ));
        } else {
            let snapshot = self.smoothing.take().ok_or("当前没有可还原的原始动作")?;
            self.document = Some(snapshot.raw);
            self.set_ok("已还原补帧前的动作");
        }
        // Keep playback, pose fitting, track selection and playhead intact.
        // Never inherit a destination that points to another version.
        self.path.clear();
        Ok(())
    }
}

fn resample(source: &Value, fps: u32) -> Result<Value, &'static str> {
    if source["Version"].as_f64() != Some(3.0) || !matches!(fps, 50 | 60) {
        return Err("仅支持 motion3 动作补帧至 50 或 60 fps");
    }
    let meta = &source["Meta"];
    let duration = meta["Duration"]
        .as_f64()
        .filter(|&d| d > 0.0 && d <= 600.0)
        .ok_or("补帧限 10 分钟以内的有效动作")?;
    if !meta["Fps"]
        .as_f64()
        .is_some_and(|rate| rate > 0.0 && rate < fps as f64)
    {
        return Err("请确认原始帧率有效，并选择更高的目标帧率");
    }
    let curves = source["Curves"]
        .as_array()
        .filter(|curves| (1..=512).contains(&curves.len()))
        .ok_or("补帧需要 1 至 512 条参数轨道")?;
    let frames = (duration * fps as f64).ceil() as usize;
    if frames * curves.len() > MAX_KEYS {
        return Err(TOO_LARGE);
    }
    let grid: Vec<_> = (1..frames)
        .map(|i| (i as f64 / fps as f64 * 1e9).round() / 1e9)
        .collect();
    let mut seen = HashSet::new();
    let mut remaining = MAX_KEYS;
    let mut next = source.clone();
    for (index, curve) in curves.iter().enumerate() {
        let id = curve["Id"].as_str().unwrap_or_default();
        if curve["Target"] != "Parameter" || id.trim().is_empty() || !seen.insert(id) {
            return Err("补帧仅支持 ID 非空且唯一的参数轨道");
        }
        let values = curve["Segments"].as_array().ok_or("轨道缺少数据")?;
        let points = endpoints(values, duration)?;
        if points
            .windows(2)
            .any(|p| values[p[0] + 2].as_f64() != Some(0.0))
        {
            return Err("动作含贝塞尔或阶梯插值，已保留原曲线。仅支持线性视频轨道补帧。");
        }
        remaining = remaining.checked_sub(points.len()).ok_or(TOO_LARGE)?;
        if points.len() > 1 {
            next["Curves"][index]["Segments"] =
                Value::Array(interpolate(values, &points, &grid, &mut remaining)?);
        }
    }
    next["Meta"]["Fps"] = fps.into();
    update_counts(&mut next);
    Ok(next)
}

fn interpolate(
    values: &[Value],
    points: &[usize],
    grid: &[f64],
    remaining: &mut usize,
) -> Result<Vec<Value>, &'static str> {
    // endpoints() has checked numeric values and strictly increasing times.
    let at = |index: usize| values[index].as_f64().unwrap();
    let mut gaps = Vec::with_capacity(points.len() - 1);
    let mut slopes = Vec::with_capacity(points.len() - 1);
    for p in points.windows(2) {
        let gap = at(p[1]) - at(p[0]);
        let slope = (at(p[1] + 1) - at(p[0] + 1)) / gap;
        if !slope.is_finite() {
            return Err("动作曲线斜率超出数值范围");
        }
        gaps.push(gap);
        slopes.push(slope);
    }
    // Weighted harmonic tangents for irregularly spaced video observations.
    // Flatten reversals and holds, e.g. fully closed eyelids during a blink.
    let mut tangents = vec![slopes[0]];
    for i in 1..slopes.len() {
        let (u, v) = (slopes[i - 1], slopes[i]);
        let w1 = 2.0 * gaps[i] + gaps[i - 1];
        let w2 = gaps[i] + 2.0 * gaps[i - 1];
        tangents.push(if u * v <= 0.0 {
            0.0
        } else {
            (w1 + w2) / (w1 / u + w2 / v)
        });
    }
    tangents.push(slopes[slopes.len() - 1]);
    let mut result = values[..2].to_vec();
    for (i, p) in points.windows(2).enumerate() {
        let (start, end) = (at(p[0]), at(p[1]));
        let (a, b) = (at(p[0] + 1), at(p[1] + 1));
        let dt = gaps[i];
        let first = grid.partition_point(|&t| t <= start + 1e-7);
        let past = grid.partition_point(|&t| t <= end - 1e-7);
        for &time in &grid[first..past.max(first)] {
            *remaining = remaining.checked_sub(1).ok_or(TOO_LARGE)?;
            let f = (time - start) / dt;
            let mut y = a + (b - a) * f * f * (3.0 - 2.0 * f);
            y += dt * f * (1.0 - f) * ((1.0 - f) * tangents[i] - f * tangents[i + 1]);
            if !y.is_finite() {
                return Err("补帧参数值超出数值范围");
            }
            result.extend([0.into(), time.into(), y.clamp(a.min(b), a.max(b)).into()]);
        }
        // Copy the original segment type, timestamp and value verbatim.
        result.extend_from_slice(&values[p[1] - 1..=p[1] + 1]);
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::motion::{load, save, validate};
    use serde_json::json;

    fn motion() -> Value {
        json!({
            "Version":3, "Meta":{"Duration":1.0, "Fps":10, "Loop":false,"UserDataCount":1},
            "UserData":[{"Time":0.5,"Value":"event"}],
            "Curves":[
                {"Target":"Parameter","Id":"A","FadeInTime":0.2,
                    "Segments":[0,0,0,0.25,1,0,0.371,1,0,0.6,-3,0,1,0]},
                {"Target":"Parameter","Id":"B","Segments":[0.1,2]}
            ]
        })
    }

    fn check_keys(raw: &Value, result: &Value) -> usize {
        validate(result).unwrap();
        assert_eq!(raw["Meta"]["Duration"], result["Meta"]["Duration"]);
        assert_eq!(raw["Meta"]["Loop"], result["Meta"]["Loop"]);
        assert_eq!(raw["UserData"], result["UserData"]);
        let mut total = 0;
        for (i, curve) in raw["Curves"].as_array().unwrap().iter().enumerate() {
            let original = curve["Segments"].as_array().unwrap();
            let output = result["Curves"][i]["Segments"].as_array().unwrap();
            let mut iter = output.chunks(3);
            for point in original.chunks(3) {
                assert!(iter.any(|other| point[..2] == other[..2]));
            }
            let points = endpoints(original, f64::MAX).unwrap();
            for key in output.chunks(3) {
                let t = key[0].as_f64().unwrap();
                let y = key[1].as_f64().unwrap();
                let n = points.partition_point(|&p| original[p].as_f64().unwrap() < t);
                let a = original[points[n.saturating_sub(1)] + 1].as_f64().unwrap();
                let b = original[points[n] + 1].as_f64().unwrap();
                assert!((a.min(b)..=a.max(b)).contains(&y));
                total += 1;
            }
        }
        assert_eq!(result["Meta"]["TotalPointCount"], total);
        assert_eq!(
            result["Meta"]["TotalSegmentCount"],
            total - raw["Curves"].as_array().unwrap().len()
        );
        total
    }

    #[test]
    fn irregular_keys_holds_reversals_and_close_observations_are_preserved() {
        let mut raw = motion();
        let smooth = resample(&raw, 50).unwrap();
        assert_eq!(check_keys(&raw, &smooth), 54);
        assert_eq!(smooth["Curves"][0]["FadeInTime"], 0.2);
        assert_eq!(smooth["Curves"][1], raw["Curves"][1]);
        raw["Curves"][0]["Segments"] = json!([0, 0, 0, 0.199999999, 2, 0, 0.200000001, 3, 0, 1, 0]);
        check_keys(&raw, &resample(&raw, 60).unwrap());
    }

    #[test]
    fn switch_uses_original_and_restore_keeps_playback_and_calibration() {
        let mut editor = Editor::default();
        let raw = motion();
        editor.load_document(raw.clone(), "video");
        editor.fit_video_pose = true;
        editor.playhead = 0.1;
        editor.playing = true;
        editor.path = "original.motion3.json".into();
        assert!((editor.parameter_frame()[0].1 - 0.4).abs() < 1e-10);
        editor.change_smoothing(Some(50)).unwrap();
        assert!(editor.path.is_empty());
        assert!((editor.parameter_frame()[0].1 - 0.496).abs() < 1e-10);
        editor.curve = 1;
        editor.change_smoothing(Some(60)).unwrap();
        assert_eq!(
            editor.document_snapshot().unwrap(),
            resample(&raw, 60).unwrap()
        );
        editor.path = "60.motion3.json".into();
        editor.change_smoothing(None).unwrap();
        assert!(editor.path.is_empty());
        assert!(editor.fit_video_pose && editor.playing);
        assert_eq!((editor.curve, editor.playhead), (1, 0.1));
        assert_eq!(editor.document.unwrap(), raw);
    }

    #[test]
    fn manual_edits_and_new_documents_cannot_be_undone_by_smoothing() {
        let mut e = Editor::default();
        e.load_document(motion(), "raw");
        e.change_smoothing(Some(50)).unwrap();
        e.playhead = 0.111;
        e.insert_keyframe_at_playhead();
        assert!(!e.status_is_error);
        let edited = e.document.clone();
        e.path = "edit.motion3.json".into();
        assert!(e.change_smoothing(None).is_err());
        assert!(e.change_smoothing(Some(60)).is_err());
        assert_eq!(e.document, edited);
        assert_eq!(e.path, "edit.motion3.json");
        e.load_demo_motion();
        assert!(e.smoothing.is_none());
        assert!(e.change_smoothing(None).is_err());
    }

    #[test]
    fn authored_interpolation_and_invalid_inputs_are_atomic_failures() {
        for values in [
            json!([0, 0, 1, 0.25, 1, 0.75, 2, 1, 1]),
            json!([0, 1, 2, 1, 0]),
            json!([0, 1, 3, 1, 0]),
        ] {
            let mut raw = motion();
            raw["Curves"][1]["Segments"] = values;
            let mut e = Editor::default();
            e.load_document(raw.clone(), "clip");
            e.path = "authored.motion3.json".into();
            assert!(e.change_smoothing(Some(50)).unwrap_err().contains("阶梯"));
            assert_eq!(e.document.unwrap(), raw);
            assert_eq!(e.path, "authored.motion3.json");
            assert!(e.smoothing.is_none());
        }
        let mut raw = motion();
        assert!(resample(&raw, 30).is_err());
        raw["Meta"]["Fps"] = json!(50);
        assert!(resample(&raw, 50).is_err());
        raw["Curves"][1]["Id"] = json!("A");
        assert!(resample(&raw, 60).is_err());
        raw["Meta"]["Duration"] = json!(600);
        raw["Curves"] = json!(vec![raw["Curves"][0].clone(); 10]);
        assert_eq!(resample(&raw, 60).unwrap_err(), TOO_LARGE);
    }

    #[test]
    fn motion_file_roundtrip() {
        let raw = std::env::var_os("STUDIO_SMOOTH_TEST_INPUT")
            .map(|path| load(std::path::Path::new(&path)).unwrap())
            .unwrap_or_else(motion);
        let dir = tempfile::tempdir().unwrap();
        let mut editor = Editor::default();
        editor.load_document(raw.clone(), "video");
        for fps in [50, 60] {
            editor.change_smoothing(Some(fps)).unwrap();
            let current = editor.document_snapshot().unwrap();
            let count = check_keys(&raw, &current);
            let path = dir.path().join(format!("smooth-{fps}.motion3.json"));
            save(&path, &current).unwrap();
            let reopened = load(&path).unwrap();
            assert_eq!(reopened["Meta"]["Fps"], fps);
            assert_eq!(reopened["Meta"]["TotalPointCount"], count);
            assert_eq!(reopened["Meta"]["Duration"], raw["Meta"]["Duration"]);
            if let Some(folder) = std::env::var_os("STUDIO_SMOOTH_TEST_OUTPUT") {
                let output = std::path::PathBuf::from(folder).join(path.file_name().unwrap());
                std::fs::OpenOptions::new()
                    .create_new(true)
                    .write(true)
                    .open(&output)
                    .unwrap();
                std::fs::copy(&path, output).unwrap();
            }
            eprintln!(
                "{} curves, {count} points at {fps} fps",
                current["Meta"]["CurveCount"]
            );
        }
        editor.change_smoothing(None).unwrap();
        assert_eq!(editor.document.unwrap(), raw);
    }
}
