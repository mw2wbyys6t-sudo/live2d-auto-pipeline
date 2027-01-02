//! Inspect actual frames produced by the native runtime during the last build.
use crate::{LayerViewMode, Stage, Studio, pipeline_bridge::BuildDeployReport, theme};
use eframe::egui::{
    self, Align, Color32, Context, Id, Layout, Modal, Rect, Sense, Stroke, TextureHandle, Ui, vec2,
};
use serde::{Deserialize, Serialize};
use std::path::Path;

#[derive(Clone, Default, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Pose {
    group: String,
    frame: usize,
    index: usize,
    largest: usize,
    outside: usize,
    edge: bool,
    body: usize,
    #[serde(rename = "box")]
    bounds: Option<[usize; 4]>,
    parts: Vec<String>,
}

#[derive(Clone, Default, Debug, Serialize, Deserialize)]
#[serde(default)]
pub struct Report {
    state: String,
    reason: String,
    folder: String,
    frames: usize,
    large: usize,
    edge: usize,
    empty: usize,
    static_clips: usize,
    maximum_outside: usize,
    frames_with_islands: usize,
    scale: f32,
    samples: Vec<Pose>,
    missing_clips: Vec<String>,
}
impl Report {
    pub fn missing() -> Self {
        Self {
            state: "unavailable".into(),
            reason: "missing".into(),
            ..Default::default()
        }
    }
    pub fn passed(&self) -> bool {
        self.state == "passed"
            && self.frames > 0
            && self.samples.len() == 3
            && self.missing_clips.is_empty()
            && self.large == 0
            && self.edge == 0
            && self.empty == 0
            && self.static_clips == 0
            && self
                .samples
                .iter()
                .all(|s| s.body > 0 && s.largest < 64 && !s.edge && s.index < self.frames)
    }
    pub fn label(&self) -> String {
        if self.passed() {
            format!("动作复核  ·  {} 帧", self.frames)
        } else if self.state == "review" {
            format!("动作待复核  ·  {} 帧", self.frames)
        } else {
            "动作复核未完成".into()
        }
    }
    fn message(&self) -> &'static str {
        if self.reason == "missing_clips" || !self.missing_clips.is_empty() {
            return match self.missing_clips.as_slice() {
                [s] if s=="wave" => "模型未生成挥手动作。已复核现有舞步，请检查手臂分层和绑定。",
                [s] if s=="dance" => "模型未生成舞步。已复核现有挥手动作，请检查腿部和躯干绑定。",
                _ => "未找到可复核的舞步或挥手动作，请检查模型实际包含的动作。",
            };
        }
        if self.state == "unavailable" {
            return match self.reason.as_str() {
                "timeout" => "渲染用时过长。图层已保留，请关闭其他高负载任务后重试。",
                "model" => "当前模型未通过基础检查。请先查看制作报告中的模型、贴图和曲线问题。",
                "missing" => "缺少复核组件或模型文件。项目已保留，请确认安装完整并重新制作。",
                "incomplete" => "复核输出不完整。请检查磁盘空间及目录权限，再用现有图层重试。",
                _ => "未能读取原生画面。请检查显卡驱动和本地运行库，再用现有图层重试。",
            };
        }
        if self.empty > 0 || self.static_clips > 0 {
            "存在空画面或整段动作没有变化。请检查模型贴图、动作文件和参数关联。"
        } else if self.large > 0 {
            "发现与主体分离的区域。查看标记范围，核对手腕、袖口、饰物的归属与关节重叠。独立飘饰也可能触发提示。"
        } else if self.edge > 0 {
            "角色触及画面边缘。请检查肢体伸展幅度、立绘留白和模型缩放。"
        } else if self.passed() {
            "未检测到大块分离、触边、空白或整段静止。小面积散点、接缝和遮挡仍需目视确认。"
        } else {
            "复核记录缺失或无效。当前图层未被修改，请重新制作。"
        }
    }
    fn focus(&self) -> usize {
        self.samples
            .iter()
            .enumerate()
            .max_by_key(|(i, p)| {
                (
                    p.body == 0,
                    p.largest >= 64,
                    p.edge,
                    p.outside,
                    std::cmp::Reverse(*i),
                )
            })
            .map_or(0, |(i, _)| i)
    }
    fn image(&self, report: &BuildDeployReport, index: usize) -> Option<image::RgbaImage> {
        if index >= 3
            || !self.folder.starts_with("motion-check-")
            || !self
                .folder
                .bytes()
                .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'_' | b'-'))
        {
            return None;
        }
        let root = Path::new(report.report_path.as_ref()?)
            .parent()?
            .canonicalize()
            .ok()?;
        let file = root
            .join(&self.folder)
            .join("frames")
            .join(format!("pose-{index}.png"))
            .canonicalize()
            .ok()?;
        if !file.starts_with(&root) || file.metadata().ok()?.len() > 2_000_000 {
            return None;
        }
        let reader = image::ImageReader::open(&file).ok()?;
        if reader.into_dimensions().ok()? != (556, 720) {
            return None;
        }
        Some(image::open(file).ok()?.to_rgba8())
    }
}

#[derive(Default)]
pub struct Panel {
    index: usize,
    picture: Option<TextureHandle>,
    loaded: Option<usize>,
}

pub fn button(ui: &mut Ui, panel: &mut Option<Panel>, report: &BuildDeployReport) -> bool {
    let Some(check) = &report.motion_review else {
        return false;
    };
    let color = if check.passed() {
        theme::status_ok()
    } else {
        theme::status_warn()
    };
    if ui
        .button(egui::RichText::new(check.label()).color(color))
        .on_hover_text("查看实际动作画面和需要复查的图层")
        .clicked()
    {
        *panel = Some(Panel {
            index: check.focus(),
            ..Default::default()
        });
        return true;
    }
    false
}

fn target(rect: Rect, [x, y, w, h]: [usize; 4]) -> Option<Rect> {
    if w == 0 || h == 0 || x.checked_add(w)? > 556 || y.checked_add(h)? > 720 {
        return None;
    }
    let s = rect.size() / vec2(556., 720.);
    Some(Rect::from_min_size(
        rect.min + vec2(x as f32, y as f32) * s,
        vec2(w as f32, h as f32) * s,
    ))
}

fn picture(ui: &mut Ui, area: egui::Vec2, pose: &Pose, tex: Option<&TextureHandle>) {
    let (r, _) = ui.allocate_exact_size(area, Sense::hover());
    let p = ui.painter_at(r);
    p.rect_filled(r, 8., Color32::from_rgb(24, 25, 43));
    let Some(t) = tex else {
        p.text(
            r.center(),
            egui::Align2::CENTER_CENTER,
            "姿态图片不可用",
            egui::FontId::proportional(14.),
            Color32::LIGHT_GRAY,
        );
        return;
    };
    let size = t.size_vec2();
    let rect = Rect::from_center_size(r.center(), size * (r.shrink(8.).size() / size).min_elem());
    p.image(
        t.id(),
        rect,
        Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1., 1.)),
        Color32::WHITE,
    );
    if let Some(b) = pose.bounds.and_then(|b| target(rect, b)) {
        let mark = if pose.largest >= 64 {
            Color32::from_rgb(255, 152, 132)
        } else {
            Color32::from_rgb(167, 199, 251)
        };
        p.rect_stroke(
            b.expand(5.),
            4.,
            Stroke::new(1.8_f32, mark),
            egui::StrokeKind::Outside,
        );
    }
}
fn select(st: &mut Studio, ctx: &Context, index: usize, edit: bool) {
    st.home = false;
    st.stage = Stage::Create;
    st.show_generator = false;
    st.export_open = false;
    st.atelier.play_layers = None;
    st.atelier.summary = false;
    st.settings.show_right_panel = true;
    st.select_layer(ctx, Some(index));
    st.set_layer_view_mode(LayerViewMode::SelectedOnly);
    if edit {
        st.open_retouch();
    }
}

pub fn show(st: &mut Studio, ctx: &Context) {
    let Some(mut panel) = st.atelier.review.take() else {
        return;
    };
    let Some(report) = st.pipeline.last_build.as_ref() else {
        return;
    };
    let Some(check) = report.motion_review.as_ref() else {
        return;
    };
    let stale = st.pipeline.is_dirty_since_build() || st.pipeline.is_building();
    let can_edit = !stale && st.paint.is_none() && st.retouch.is_none() && st.job.is_none();
    let mut jump = None;
    let mut close = false;
    let mut retry = false;
    let reply=Modal::new(Id::new("native_motion_review")).show(ctx,|ui|{
        let size=(ctx.content_rect().size()-vec2(58.,70.)).min(vec2(914.,716.));
        let poses=!check.samples.is_empty();
        ui.set_width(if poses{size.x}else{size.x.min(480.)});
        ui.set_max_height(size.y);
        ui.horizontal(|ui|{
            ui.strong("动作复核");
            ui.weak("Cubism Core    /    60 帧每秒");
            ui.with_layout(Layout::right_to_left(Align::Center),|ui|{
                close=ui.button("关闭").clicked();
            });
        });
        ui.separator();
        if stale {ui.colored_label(theme::status_warn(),"这里显示的是上次制作结果。请按当前图层重新制作。");}
        if !poses{
            ui.label(check.message());
            if ui.add_enabled(can_edit,egui::Button::new("用当前图层重试")).clicked(){retry=true;}
            return;
        }
        ui.horizontal_wrapped(|ui|{
            for (i,pose) in check.samples.iter().take(3).enumerate(){
                let name=if pose.group=="wave" {"挥手"}else if i==0 {"舞步一"}else{"舞步二"};
                ui.selectable_value(&mut panel.index,i,format!("{name}   ·   第 {} 帧",pose.frame.saturating_add(1)));
            }
        });
        let Some(pose)=check.samples.get(panel.index) else {return;};
        if panel.loaded!=Some(panel.index) {
            panel.picture=check.image(report,panel.index).map(|img|crate::load_texture(ctx,"native-motion-pose",&img));
            panel.loaded=Some(panel.index);
        }
        let height=(size.y-if stale{162.}else{130.}).max(190.);
        let width=(size.x*0.52).min(size.x-260.).max(128.);
        ui.allocate_ui_with_layout(vec2(size.x,height),Layout::left_to_right(Align::Min),|body|{
            picture(body,vec2(width,height),pose,panel.picture.as_ref());
            body.allocate_ui_with_layout(vec2((size.x-width-16.).max(170.),height),Layout::top_down(Align::Min),|side|{
                egui::ScrollArea::vertical().max_height(height).show(side,|ui|{
                    let color=if check.passed(){theme::status_ok()}else{theme::status_warn()};
                    ui.colored_label(color,egui::RichText::new(check.label()).strong());
                    ui.label(check.message());
                    ui.add_space(5.);
                    egui::Grid::new("motion_review_stats").spacing(vec2(16.,6.)).show(ui,|ui|{
                        for (label,value) in [("大块分离",check.large),("触及边界",check.edge),("空画面",check.empty),("含微小区域在内的分离",check.frames_with_islands)]{
                            ui.weak(label);ui.label(format!("{value} 帧"));ui.end_row();
                        }
                    });
                    ui.separator();
                    ui.strong(format!("当前帧  ·  最大独立区域 {} 像素",pose.largest));
                    ui.small("以透明度 ≥ 128 检查连通性，单块达到 64 像素标记复核。画面框选本帧最大的独立区域。");
                    if !pose.parts.is_empty(){
                        ui.add_space(6.);
                        ui.strong("区域命中的候选图层");
                        ui.small("重叠时可能命中多层。检查归属后再决定是否补画。");
                        for part in pose.parts.iter().take(6){
                            let idx=st.segmentation.as_ref().and_then(|seg|seg.layers.iter().position(|l|l.name==*part));
                            ui.horizontal_wrapped(|ui|{
                                ui.label(crate::layer_ir::part_title(part)).on_hover_text(part);
                                if let Some(i)=idx {
                                    if ui.add_enabled(can_edit,egui::Button::new("定位")).clicked(){jump=Some((i,false));}
                                    if ui.add_enabled(can_edit,egui::Button::new("精修")).clicked(){jump=Some((i,true));}
                                }
                            });
                        }
                    }
                });
            });
        });
    });
    if let Some((idx, edit)) = jump {
        select(st, ctx, idx, edit);
    } else if retry {
        st.start_full_auto_pipeline(ctx, false);
    } else if !close && !reply.should_close() {
        st.atelier.review = Some(panel);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn incomplete_or_inconsistent_is_not_a_pass() {
        let mut r = Report {
            state: "passed".into(),
            frames: 612,
            ..Default::default()
        };
        assert!(!r.passed());
        r.samples = vec![
            Pose {
                body: 100,
                ..Default::default()
            };
            3
        ];
        assert!(r.passed());
        r.samples[1].largest = 65;
        assert_eq!(r.focus(), 1);
        assert!(!r.passed());
        assert!(!Report::missing().passed());
    }
    #[test]
    fn overlays_use_full_viewport_and_reject_bad_rectangles() {
        let r = Rect::from_min_size(egui::pos2(20., 31.), vec2(278., 360.));
        assert_eq!(target(r, [0, 0, 556, 720]), Some(r));
        assert_eq!(
            target(r, [4, 10, 68, 40]).unwrap().min,
            egui::pos2(22., 36.)
        );
        for b in [[0, 0, 0, 12], [555, 0, 3, 10], [usize::MAX, 0, 1, 1]] {
            assert_eq!(target(r, b), None);
        }
    }
}
