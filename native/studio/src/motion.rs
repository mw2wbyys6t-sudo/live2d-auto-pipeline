use std::{fs, io::Write, path::Path};

use eframe::egui;
use serde_json::Value;
use tempfile::NamedTempFile;

#[derive(Default)]
pub struct Editor {
    open: bool,
    path: String,
    document: Option<Value>,
    curve: usize,
    status: String,
    playhead: f64,
    playing: bool,
}

impl Editor {
    pub fn parameter_frame(&self) -> Vec<(&str, f64)> {
        let Some(doc) = &self.document else {
            return Vec::new();
        };
        let Some(duration) = doc["Meta"]["Duration"].as_f64() else {
            return Vec::new();
        };
        doc["Curves"]
            .as_array()
            .into_iter()
            .flatten()
            .filter_map(|curve| {
                if curve["Target"].as_str() != Some("Parameter") {
                    return None;
                }
                let values = curve["Segments"].as_array()?;
                let points = endpoints(values, duration).ok()?;
                let result = sample(values, &points, self.playhead);
                result
                    .is_finite()
                    .then_some((curve["Id"].as_str()?, result))
            })
            .collect()
    }

    pub fn menu(&mut self, ui: &mut egui::Ui) {
        ui.menu_button("动画", |ui| self.open_button(ui));
    }

    pub fn open_button(&mut self, ui: &mut egui::Ui) {
        if ui.button("动作文件编辑").clicked() {
            self.open = true;
            ui.close();
        }
    }

    pub fn update(&mut self, ctx: &egui::Context) {
        egui::Window::new("动作文件编辑")
            .default_width(520.0)
            .vscroll(true)
            .open(&mut self.open)
            .show(ctx, |ui| {
                ui.label("动作文件路径（.motion3.json）");
                ui.text_edit_singleline(&mut self.path);
                ui.horizontal(|ui| {
                    if ui.button("读取动作").clicked() {
                        match load(Path::new(self.path.trim())) {
                            Ok(document) => {
                                self.document = Some(document);
                                self.curve = 0;
                                self.playhead = 0.0;
                                self.playing = false;
                                self.status = "动作已载入".into();
                            }
                            Err(error) => self.status = error.to_string(),
                        }
                    }
                    if ui
                        .add_enabled(self.document.is_some(), egui::Button::new("另存动作"))
                        .clicked()
                    {
                        let path = Path::new(self.path.trim());
                        self.status = match save(path, self.document.as_ref().unwrap()) {
                            Ok(()) => "动作已保存".into(),
                            Err(error) => error.to_string(),
                        };
                    }
                });
                ui.label(&self.status);
                let Some(doc) = &mut self.document else {
                    return;
                };
                let duration = doc["Meta"]["Duration"].as_f64().unwrap();
                ui.label(format!("{duration:.3} 秒"));
                let mut looping = doc["Meta"]["Loop"].as_bool().unwrap_or(true);
                if ui.checkbox(&mut looping, "循环").changed() {
                    doc["Meta"]["Loop"] = looping.into();
                }
                let curves = doc["Curves"].as_array_mut().unwrap();
                egui::ComboBox::from_label("轨道")
                    .selected_text(curves[self.curve]["Id"].as_str().unwrap())
                    .show_ui(ui, |ui| {
                        for (index, curve) in curves.iter().enumerate() {
                            ui.selectable_value(
                                &mut self.curve,
                                index,
                                curve["Id"].as_str().unwrap(),
                            );
                        }
                    });
                let segments = curves[self.curve]["Segments"].as_array_mut().unwrap();
                let points = endpoints(segments, duration).unwrap();
                ui.horizontal(|ui| {
                    if ui
                        .button(if self.playing {
                            "暂停"
                        } else {
                            "播放参数"
                        })
                        .clicked()
                    {
                        if self.playhead >= duration {
                            self.playhead = 0.0;
                        }
                        self.playing = !self.playing;
                    }
                    if ui.button("回到开头").clicked() {
                        self.playhead = 0.0;
                        self.playing = false;
                    }
                    ui.add(egui::Slider::new(&mut self.playhead, 0.0..=duration).suffix(" 秒"));
                });
                if self.playing {
                    self.playhead += f64::from(ctx.input(|input| input.stable_dt).min(0.1));
                    if self.playhead >= duration {
                        self.playhead = if looping {
                            self.playhead % duration
                        } else {
                            duration
                        };
                        self.playing = looping;
                    }
                    ctx.request_repaint();
                }
                timeline(ui, segments, &points, duration, &mut self.playhead);
                ui.label(format!(
                    "当前参数值  {:.4}",
                    sample(segments, &points, self.playhead)
                ));
                egui::Grid::new("motion-keyframes")
                    .striped(true)
                    .show(ui, |ui| {
                        ui.label("关键帧时间");
                        ui.label("参数值");
                        ui.end_row();
                        for (frame, &index) in points.iter().enumerate() {
                            let min = frame.checked_sub(1).map_or(0.0, |prev| {
                                segments[points[prev]].as_f64().unwrap() + 0.000_001
                            });
                            let max = points.get(frame + 1).map_or(duration, |&next| {
                                segments[next].as_f64().unwrap() - 0.000_001
                            });
                            let mut time = segments[index].as_f64().unwrap();
                            let mut value = segments[index + 1].as_f64().unwrap();
                            let incoming_bezier = frame > 0 && index - points[frame - 1] == 7;
                            let outgoing_bezier =
                                points.get(frame + 1).is_some_and(|&next| next - index == 7);
                            let valid_range =
                                min <= time && time <= max && !incoming_bezier && !outgoing_bezier;
                            let range = if valid_range { min..=max } else { time..=time };
                            if ui
                                .add_enabled(
                                    valid_range,
                                    egui::DragValue::new(&mut time)
                                        .range(range)
                                        .speed(0.001)
                                        .suffix(" 秒"),
                                )
                                .changed()
                            {
                                segments[index] = time.into();
                            }
                            if ui
                                .add(egui::DragValue::new(&mut value).speed(0.01))
                                .changed()
                            {
                                segments[index + 1] = value.into();
                            }
                        }
                    });
            });
    }
}

fn timeline(ui: &mut egui::Ui, values: &[Value], points: &[usize], duration: f64, time: &mut f64) {
    let (rect, response) = ui.allocate_exact_size(
        egui::vec2(ui.available_width(), 36.0),
        egui::Sense::click_and_drag(),
    );
    if (response.clicked() || response.dragged())
        && let Some(pointer) = response.interact_pointer_pos()
    {
        *time = f64::from(((pointer.x - rect.left()) / rect.width()).clamp(0.0, 1.0)) * duration;
    }
    let painter = ui.painter_at(rect);
    painter.rect_filled(rect, 4.0, ui.visuals().extreme_bg_color);
    let position = |seconds: f64| rect.left() + (seconds / duration) as f32 * rect.width();
    for &index in points {
        painter.circle_filled(
            egui::pos2(position(values[index].as_f64().unwrap()), rect.center().y),
            4.0,
            ui.visuals().selection.bg_fill,
        );
    }
    let x = position(*time);
    painter.line_segment(
        [egui::pos2(x, rect.top()), egui::pos2(x, rect.bottom())],
        egui::Stroke::new(2.0_f32, egui::Color32::from_rgb(244, 136, 173)),
    );
}

fn sample(values: &[Value], points: &[usize], time: f64) -> f64 {
    let at = |i: usize| values[i].as_f64().unwrap();
    let next = points.partition_point(|&index| at(index) <= time);
    if next == 0 {
        return at(1);
    }
    let a = points[next - 1];
    let Some(&b) = points.get(next) else {
        return at(a + 1);
    };
    let (x0, x1, y0, y1) = (at(a), at(b), at(a + 1), at(b + 1));
    match at(a + 2) as u8 {
        2 => y0,
        3 => y1,
        1 => {
            let bezier = |t: f64, p0: f64, p1: f64, p2: f64, p3: f64| {
                let u = 1.0 - t;
                u * u * u * p0 + 3.0 * u * u * t * p1 + 3.0 * u * t * t * p2 + t * t * t * p3
            };
            let (mut low, mut high) = (0.0, 1.0);
            for _ in 0..24 {
                let t = (low + high) / 2.0;
                if bezier(t, x0, at(a + 3), at(a + 5), x1) < time {
                    low = t;
                } else {
                    high = t;
                }
            }
            bezier((low + high) / 2.0, y0, at(a + 4), at(a + 6), y1)
        }
        _ => y0 + (y1 - y0) * (time - x0) / (x1 - x0),
    }
}

fn endpoints(values: &[Value], duration: f64) -> Result<Vec<usize>, &'static str> {
    if values.len() < 2 || values.iter().any(|value| value.as_f64().is_none()) {
        return Err("动作曲线缺少有效端点");
    }
    let mut points = vec![0];
    let mut offset = 2;
    while offset < values.len() {
        let size = match values[offset].as_f64() {
            Some(1.0) => 7,
            Some(0.0 | 2.0 | 3.0) => 3,
            _ => return Err("动作包含未知插值段"),
        };
        offset += size;
        if offset > values.len() {
            return Err("动作插值段不完整");
        }
        points.push(offset - 2);
    }
    let times = points.iter().map(|&index| values[index].as_f64().unwrap());
    if times.clone().any(|time| time < 0.0 || time > duration)
        || times
            .clone()
            .zip(times.skip(1))
            .any(|(start, end)| start >= end)
    {
        return Err("关键帧时间超出动作范围或未严格递增");
    }
    Ok(points)
}

fn load(path: &Path) -> Result<Value, Box<dyn std::error::Error>> {
    if fs::metadata(path)?.len() > 8 * 1024 * 1024 {
        return Err("动作文件超过 8 MiB".into());
    }
    let data = fs::read_to_string(path)?;
    let doc: Value = serde_json::from_str(data.trim_start_matches('\u{feff}'))?;
    validate(&doc)?;
    Ok(doc)
}

fn validate(doc: &Value) -> Result<(), Box<dyn std::error::Error>> {
    let duration = doc["Meta"]["Duration"]
        .as_f64()
        .filter(|&v| v > 0.0)
        .ok_or("动作时长无效")?;
    let curves = doc["Curves"]
        .as_array()
        .filter(|items| !items.is_empty())
        .ok_or("动作没有轨道")?;
    for curve in curves {
        curve["Id"].as_str().ok_or("轨道缺少 ID")?;
        endpoints(
            curve["Segments"].as_array().ok_or("轨道缺少数据")?,
            duration,
        )?;
    }
    Ok(())
}

fn save(path: &Path, doc: &Value) -> Result<(), Box<dyn std::error::Error>> {
    validate(doc)?;
    let parent = path
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let mut file = NamedTempFile::new_in(parent)?;
    serde_json::to_writer_pretty(&mut file, doc)?;
    file.write_all(b"\n")?;
    file.persist_noclobber(path).map_err(|error| error.error)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn samples_each_motion_segment_type() {
        let values = serde_json::json!([
            0, 0, 0, 1, 10, 2, 2, 20, 3, 3, 30, 1, 3.25, 30, 3.75, 40, 4, 40
        ]);
        let values = values.as_array().unwrap();
        let points = endpoints(values, 4.0).unwrap();
        for (time, expected) in [
            (0.5, 5.0),
            (1.5, 10.0),
            (2.5, 30.0),
            (3.5, 35.0),
            (4.0, 40.0),
        ] {
            assert!((sample(values, &points, time) - expected).abs() < 1e-5);
        }
    }
}
