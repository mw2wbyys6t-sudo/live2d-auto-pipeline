use super::*;
use crate::theme;
use image::{Rgba, RgbaImage};

// Load one visible thumbnail at a time. Opening the collection must not decode
// every full-size image or allocate GPU textures for off-screen entries.
#[derive(Default)]
struct Shelf {
    cache: std::collections::HashMap<String, Option<egui::TextureHandle>>,
    pending: Option<mpsc::Receiver<(String, Option<RgbaImage>)>>,
}
impl Shelf {
    fn poll(&mut self, ctx: &egui::Context) {
        let Some(rx) = &self.pending else { return };
        match rx.try_recv() {
            Ok((id, image)) => {
                self.pending = None;
                if self.cache.len() >= 64 {
                    self.cache.clear();
                }
                self.cache
                    .insert(id, image.map(|i| reference::texture(ctx, &i, 104)));
            }
            Err(mpsc::TryRecvError::Disconnected) => self.pending = None,
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }
    fn show(&mut self, ui: &mut egui::Ui, id: &str, book: &Memory) {
        let (rect, _) = ui.allocate_exact_size(egui::vec2(48., 52.), egui::Sense::hover());
        if !ui.is_rect_visible(rect) {
            return;
        }
        ui.painter()
            .rect_filled(rect, 6., ui.visuals().faint_bg_color);
        if let Some(cached) = self.cache.get(id) {
            if let Some(image) = cached {
                let size = image.size_vec2();
                let target = egui::Rect::from_center_size(
                    rect.center(),
                    size * (rect.size() / size).min_elem(),
                );
                ui.painter().image(
                    image.id(),
                    target,
                    egui::Rect::from_min_max(egui::Pos2::ZERO, egui::pos2(1., 1.)),
                    egui::Color32::WHITE,
                );
            } else {
                ui.painter().text(
                    rect.center(),
                    egui::Align2::CENTER_CENTER,
                    "缺图",
                    egui::FontId::proportional(12.),
                    ui.visuals().text_color(),
                );
            }
        } else if self.pending.is_none() {
            let Some(file) = book.path(id) else {
                self.cache.insert(id.to_owned(), None);
                return;
            };
            let id = id.to_owned();
            let ctx = ui.ctx().clone();
            let (tx, rx) = mpsc::channel();
            self.pending = Some(rx);
            std::thread::spawn(move || {
                let image = reference::read(&file).ok().map(|i| {
                    image::DynamicImage::ImageRgba8(i)
                        .thumbnail(96, 104)
                        .into_rgba8()
                });
                let _ = tx.send((id, image));
                ctx.request_repaint();
            });
        }
    }
}

pub(super) struct Workbench {
    pub context: Context,
    pub refs: Vec<Reference>,
    pub previous: Option<Reference>,
    pub local_session: Option<(String, String)>,
    pub send_image: bool,
    pub mode: Mode,
    pub strength: f32,
    pub guidance: f32,
    pub steps: u32,
    pub preview: bool,
    pub relink: bool,
    pub viewer: Option<Viewer>,
    pub archive: bool,
    pub edit_title: Option<String>,
    pub query: String,
    deleting: Option<String>,
    shelf: Shelf,
    pub memory: Memory,
    pub batch: Batch,
    pub arrived: Option<Instant>,
    init: bool,
    compare: usize,
    confirm: Option<Product>,
    clear: bool,
    focused: bool,
}
impl Default for Workbench {
    fn default() -> Self {
        Self {
            context: Context::default(),
            refs: Vec::new(),
            previous: None,
            local_session: None,
            send_image: false,
            mode: Mode::Auto,
            strength: 0.7,
            guidance: 7.5,
            steps: 16,
            preview: true,
            relink: false,
            viewer: None,
            archive: false,
            edit_title: None,
            query: String::new(),
            deleting: None,
            shelf: Shelf::default(),
            memory: Memory::default(),
            batch: Batch::default(),
            arrived: None,
            init: false,
            compare: 1,
            confirm: None,
            clear: false,
            focused: false,
        }
    }
}

impl Drop for Panel {
    fn drop(&mut self) {
        if let Some(cancel) = self.cancellation.as_ref() {
            cancel.store(true, Ordering::Relaxed);
        }
    }
}

pub(super) fn quality(image: &RgbaImage) -> String {
    let (w, h) = image.dimensions();
    let mut notes = vec![format!("{w} × {h}")];
    if w.min(h) < 512 {
        notes.push("小尺寸，细节可能不足".into());
    }
    // Estimate only visible foreground and outline risks. A margin cannot prove limb coverage.
    let corners = [
        image[(0, 0)],
        image[(0, h - 1)],
        image[(w - 1, 0)],
        image[(w - 1, h - 1)],
    ];
    let white = |p: &Rgba<u8>| p[3] < 15 || p[0].min(p[1]).min(p[2]) > 234;
    if !corners.iter().all(white) {
        notes.push("角落带色，先检查背景与肢体裁切".into());
    } else {
        let mut bound = [w, h, 0, 0];
        let mut active = 0usize;
        let mut alpha = 0usize;
        let mut lower_gap = false;
        let mut edges = 0usize;
        let stride = (w.max(h) / 512).max(1) as usize;
        for y in (0..h).step_by(stride) {
            let mut was_active = false;
            let mut runs = 0;
            for x in (0..w).step_by(stride) {
                let p = &image[(x, y)];
                if p[3] < 8 {
                    alpha += 1;
                }
                let on = !white(p);
                if on {
                    if !was_active {
                        runs += 1;
                    }
                    active += 1;
                    bound[0] = bound[0].min(x);
                    bound[1] = bound[1].min(y);
                    bound[2] = bound[2].max(x);
                    bound[3] = bound[3].max(y);
                    if x < w / 50 + 1
                        || y < h / 50 + 1
                        || x + 1 >= w - w / 50
                        || y + 1 >= h - h / 50
                    {
                        edges += 1;
                    }
                }
                was_active = on;
            }
            if y > h * 3 / 4 && runs >= 2 {
                lower_gap = true;
            }
        }
        if active == 0 {
            notes.push("未识别到有效轮廓".into());
        } else {
            notes.push(
                if alpha > 0 {
                    "有透明背景"
                } else {
                    "浅色底"
                }
                .into(),
            );
            if edges > 0 {
                notes.push("轮廓接近边框，转头或摆动可能露边".into());
            }
            if bound[3] - bound[1] < h / 2 {
                notes.push("主体偏小，确认五官清晰度".into());
            }
            if !lower_gap {
                notes.push("下部未见明显分离，检查双腿和长裙遮挡".into());
            }
        }
    }
    notes.push("绑定前请核对双手和脚底是否完整".into());
    notes.join(" · ")
}

impl Panel {
    pub(crate) fn for_role(folder:&std::path::Path,id:&str,name:&str)->Self{
        let mut panel=Self::default();
        panel.art.init=true;
        panel.art.memory=Memory::load_at(Some(folder.join("Art")));
        if let Some(d)=panel.art.memory.draft.clone(){panel.apply_draft(d);}
        panel.set_character(id.into(),name.into());
        panel
    }
    pub(crate) fn save_role_draft(&mut self)->Result<(),String>{
        if !self.art.init{return Ok(())}
        let draft=self.draft();
        if self.art.memory.draft.as_ref()!=Some(&draft)||self.art.memory.dirty.is_some(){
            self.art.memory.draft=Some(draft);
            self.art.memory.save()?;
        }
        Ok(())
    }
    pub(crate) fn saved_art(base:std::path::PathBuf)->Vec<(String,std::path::PathBuf)>{
        // Opening the picker must not change task state or reconcile a different character.
        let Ok(file)=std::fs::File::open(base.join("history.json"))else{return vec![]};
        if file.metadata().map_or(true,|f|f.len()>4*1024*1024){return vec![]}
        let Ok(mut book)=serde_json::from_reader::<_,Memory>(file)else{return vec![]};
        book.base=Some(base);
        book.assets.iter().filter_map(|a|book.path(&a.id).map(|path|(a.prompt.chars().take(60).collect(),path))).collect()
    }
    pub(super) fn render_panel(
        &mut self,
        ui: &mut egui::Ui,
        port: u16,
        busy: bool,
        tools: &crate::runtime_tools::Tools,
    ) -> Option<Product> {
        let ctx = ui.ctx().clone();
        if !self.art.init {
            self.art.init = true;
            self.art.memory = Memory::load();
            if let Some(d) = self.art.memory.draft.clone() {
                self.apply_draft(d);
            }
        }
        self.art.context.drop_rect = Some(ui.clip_rect().intersect(ui.max_rect()));
        self.header(ui);
        self.setup(ui);
        self.brief_editor(ui);
        self.layer_feedback(ui);
        ui.add_space(4.);
        let mutable = !self.working();
        let ctrl_enter = self.art.focused
            && ui.input_mut(|input| input.consume_key(egui::Modifiers::COMMAND, egui::Key::Enter));
        theme::card_frame().show(ui, |ui| {
            ui.horizontal_wrapped(|ui| {
                egui::ComboBox::from_id_salt("image_edit_mode")
                    .width(114.)
                    .selected_text(self.art.mode.name())
                    .show_ui(ui, |ui| {
                        for m in Mode::CHOICES {
                            ui.selectable_value(&mut self.art.mode, m, m.name());
                        }
                    });
                if ui
                    .small_button("新建")
                    .on_hover_text("清空输入和本轮参考图，保留任务记录")
                    .clicked()
                {
                    self.request.prompt.clear();
                    self.compose.preset = 0;
                    self.compose.brief = Default::default();
                    self.compose.moss.confirmed = None;
                    self.art.refs.clear();
                    self.art.edit_title = None;
                    self.art.relink = false;
                    self.art.mode = Mode::Auto;
                    self.art.send_image = false;
                    self.compose.send_prompt = false;
                }
            });
            let rows = (self.request.prompt.lines().count()
                + self.request.prompt.chars().count() / 28)
                .clamp(3, 8);
            egui::ScrollArea::vertical()
                .id_salt("art-input")
                .max_height(155.)
                .show(ui, |ui| {
                    let field = ui.add(
                        egui::TextEdit::multiline(&mut self.request.prompt)
                            .desired_width(f32::INFINITY)
                            .desired_rows(rows)
                            .char_limit(3600)
                            .hint_text("描述角色，或修改上一张图\n例如换成蓝色外套"),
                    );
                    if field.changed() {
                        self.compose.send_prompt = false;
                    }
                    self.art.focused = field.has_focus();
                });
            self.references(ui);
            ui.weak("拖入参考图 · Ctrl + Enter 发送");
        });
        let patch = self.art.refs.first().is_some_and(Reference::restricted);
        let plan = Plan::parse(
            self.art.mode,
            &self.request.prompt,
            !self.art.refs.is_empty(),
            patch,
            !self.compose.history.is_empty(),
        );
        let mut total = self.request.candidates;
        let mut enabled = mutable && !busy;
        let label = match plan {
            Plan::Draw(m) => {
                if m.series() {
                    total = 3;
                }
                if matches!(self.compose.source, Source::Service | Source::Moss) {
                    total = 1;
                }
                if m.uses_image() {
                    if self.art.relink && self.art.refs.is_empty() {
                        ui.weak("复用图片任务前请重新添加参考图。");
                        enabled = false;
                    }
                    let source = if let Some(r) = self.art.refs.first() {
                        r.name.as_str()
                    } else if self.art.relink {
                        "等待原图"
                    } else if self.request.prompt.contains("部件")
                        && self.art.context.layer.is_some()
                    {
                        "选中层"
                    } else if self.compose.history.is_empty() {
                        "当前画布"
                    } else {
                        "所选候选图"
                    };
                    ui.colored_label(theme::accent_cyan(), format!("{source}  →  {}", m.name()));
                    if m.localized() && m != Mode::Patch {
                        ui.weak("使用面部定位估算范围，如需精确控制，请圈选。");
                    }
                    if m.series() {
                        ui.weak("以同一参考图分别生成三张，细节一致性需对照检查。");
                    }
                } else if !self.art.refs.is_empty() {
                    ui.weak("当前仅按文字生成，参考图不会发送。");
                }
                if matches!(self.compose.source, Source::Custom | Source::Service) {
                    ui.checkbox(
                        &mut self.compose.send_prompt,
                        format!("同意发送本轮描述（{total} 次请求）"),
                    );
                    enabled &= self.compose.send_prompt;
                    if m.uses_image() && self.compose.source == Source::Custom {
                        if self.art.refs.is_empty() {
                            ui.weak("请先明确引用要发送的图片。");
                        }
                        ui.checkbox(&mut self.art.send_image, "同意将参考图片与选区发送给此接口");
                        enabled &= self.art.send_image && !self.art.refs.is_empty();
                    }
                }
                if self.compose.source == Source::Service && m.uses_image() {
                    ui.weak("原服务仅支持文字，编辑图片请换用其他引擎。");
                    enabled = false;
                }
                if self.compose.preset == 0
                    && self.compose.brief.empty()
                    && self.request.prompt.trim().is_empty()
                    && !m.uses_image()
                {
                    enabled = false;
                }
                format!(
                    "{}  ·  {total} 张",
                    if m == Mode::New {
                        "生成素材"
                    } else {
                        m.name()
                    }
                )
            }
            Plan::Send(next) => format!("确认{}", next.label()),
            Plan::Uncertain => {
                enabled = false;
                ui.weak("本句含否定或不明确要求，请手动选择生成方式。");
                "等待选择".to_string()
            }
        };
        ui.collapsing("数量与高级参数", |ui| {
            if self.compose.source != Source::Moss && !matches!(plan,Plan::Draw(m) if m.series()) {
                let cap = if self.compose.source == Source::Service {
                    8
                } else {
                    4
                };
                self.request.candidates = self.request.candidates.clamp(1, cap);
                ui.add(
                    egui::Slider::new(&mut self.request.candidates, 1..=cap).text(if cap == 8 {
                        "服务候选数"
                    } else {
                        "生成张数"
                    }),
                );
            }
            if self.compose.source != Source::Custom {
                ui.add(
                    egui::DragValue::new(&mut self.request.seed)
                        .range(-1..=i32::MAX)
                        .prefix("随机编号 "),
                )
                .on_hover_text("-1 每次随机。固定编号可复用噪声，多张普通候选依次递增。");
                if self.compose.source != Source::Service {
                    ui.add(egui::Slider::new(&mut self.art.steps, 8..=50).text("采样步数"));
                    let high = if self.compose.source == Source::Moss {10.} else {15.};
                    ui.add(egui::Slider::new(&mut self.art.guidance, 1.0..=high).text("描述引导"));
                    if self.compose.source != Source::Moss {
                        ui.add(egui::Slider::new(&mut self.art.strength, 0.15..=0.95).text("重绘幅度"));
                    }
                }
                if self.compose.source == Source::Builtin {
                    let reduced = crate::atelier::reduce_motion(&ctx);
                    ui.add_enabled(
                        !reduced,
                        egui::Checkbox::new(&mut self.art.preview, "采样时显示过程图"),
                    )
                    .on_hover_text("每张图最多两次低分辨率解码与安全检查，可能增加少量耗时。");
                    if reduced {
                        ui.weak("减少动效模式下不生成过程图");
                    }
                }
            }
            ui.add(
                egui::TextEdit::multiline(&mut self.request.negative_prompt)
                    .desired_width(f32::INFINITY)
                    .desired_rows(2)
                    .char_limit(1000)
                    .hint_text("希望避免的内容"),
            );
            ui.weak(self.compose.prompt(&self.request.prompt));
        });
        if let Plan::Draw(m) = plan {
            if self.compose.source == Source::Moss {
                enabled &= self.moss_consent(ui, m);
            }
            let (w, h) = (self.request.width, self.request.height);
            if self.compose.source != Source::Service && (w % 8 != 0 || h % 8 != 0) {
                enabled = false;
                ui.weak("宽高应为 8 的倍数。");
            }
            if self.compose.source == Source::Builtin && (w.max(h) > 768 || w * h > 512 * 768) {
                enabled = false;
                ui.weak("内置模型长边上限 768，面积不超过 512 × 768。");
            }
            if m == Mode::Patch && self.art.refs.is_empty() {
                ui.weak("将引用当前画布或候选图，并提示选择重绘区域。");
            }
        }
        if mutable
            && (ui
                .add_enabled(
                    enabled,
                    theme::primary_button(&label).min_size(egui::vec2(ui.available_width(), 32.)),
                )
                .clicked()
                || (enabled && ctrl_enter && self.art.focused))
        {
            match plan {
                Plan::Draw(mode) => {
                    if let Err(e) = self.launch(&ctx, port, tools, mode) {
                        self.status = e;
                    }
                }
                Plan::Send(next) => self.send_current(&ctx, next),
                Plan::Uncertain => {}
            }
        }
        if self.working() {
            self.progress(ui);
        }
        if !self.status.is_empty() {
            ui.label(&self.status);
        }
        if !self.working() && !self.art.memory.records.is_empty() {
            ui.horizontal_wrapped(|ui| {
                if ui.small_button("复用上次").clicked() {
                    self.restore_record(0);
                }
                let can_repeat = self.art.memory.records.first().is_some_and(|r| {
                    let same_local = r.source == Source::Local.name()
                        && self.art.local_session.as_ref().is_some_and(|(url, model)| {
                            *url == self.compose.local && *model == self.compose.checkpoint
                        });
                    (r.source == Source::Builtin.name() || same_local)
                        && (!r.with_image || self.art.previous.is_some())
                });
                let label = if self.art.memory.records[0].source == Source::Local.name() {
                    "本机重跑"
                } else {
                    "内置重跑"
                };
                if can_repeat
                    && ui
                        .add_enabled(!busy, egui::Button::new(label).small())
                        .on_hover_text("沿用上次编号和设置。本机服务重跑需同一会话、地址及模型名。")
                        .clicked()
                {
                    self.restore_record(0);
                    if let Err(e) = self.launch(&ctx, port, tools, self.art.mode) {
                        self.status = e;
                    }
                }
            });
        }
        let occupied = busy || self.working();
        self.inspection.update(&ctx, tools, &mut self.compose, occupied);
        self.results(ui, busy);
        self.archive_window(&ctx, tools);
        self.preview_window(&ctx);
        let draft = self.draft();
        if self.art.memory.draft.as_ref() != Some(&draft) {
            self.art.memory.draft = Some(draft);
            self.art.memory.changed();
        }
        self.flush_draft(&ctx);
        self.confirm_window(&ctx, busy)
    }

    fn progress(&mut self, ui: &mut egui::Ui) {
        theme::card_frame().show(ui, |ui| {
            ui.horizontal_wrapped(|ui| {
                if !crate::atelier::reduce_motion(ui.ctx()) {
                    ui.spinner();
                }
                ui.label(self.status_line());
                if let Some(t) = self.started {
                    let s = t.elapsed().as_secs();
                    ui.monospace(format!("{:02}:{:02}", s / 60, s % 60));
                }
                if let Some(cancel) = &self.cancellation {
                    if ui
                        .add_enabled(!cancel.load(Ordering::Relaxed), egui::Button::new("停止"))
                        .on_hover_text("会终止本地生成与后续排队，已发送的请求仍可能消耗服务额度")
                        .clicked()
                    {
                        cancel.store(true, Ordering::Relaxed);
                    }
                }
            });
            let p = &self.art.batch.current;
            if p.stage == "step" && p.total > 0 {
                ui.add(
                    egui::ProgressBar::new((p.step as f32 / p.total as f32).min(1.))
                        .show_percentage(),
                );
                ui.weak("采样完成后还要解码与安全检查。");
            } else if let Some(t) = self.tasks.iter().find(|v| v.id == self.active_id) {
                ui.add(
                    egui::ProgressBar::new(f32::from(t.progress.min(100)) / 100.).show_percentage(),
                );
                ui.weak(&t.message);
            }
            if let Some((image, step, total, local)) = self.sampling_preview() {
                ui.horizontal_wrapped(|ui| {
                    ui.add(egui::Image::new(image).max_size(egui::vec2(116., 128.)));
                    ui.vertical(|ui| {
                        ui.strong(if local {
                            "局部采样"
                        } else {
                            "采样预览"
                        });
                        ui.weak(format!("第 {step}/{total} 步"));
                        ui.weak("以最终结果为准");
                    });
                });
            } else if !self.art.batch.note.is_empty() {
                ui.weak(self.art.batch.note);
            }
        });
    }

    fn restore_record(&mut self, index: usize) {
        let Some(r) = self.art.memory.records.get(index).cloned() else {
            return;
        };
        self.apply_draft(r.draft);
        self.art.edit_title = None;
        if let Some(source) = [
            Source::Builtin,
            Source::Moss,
            Source::Local,
            Source::Custom,
            Source::Service,
        ]
        .into_iter()
        .find(|s| s.name() == r.source)
        {
            self.compose.source = source;
        }
        self.art.refs.clear();
        if r.with_image
            && index == 0
            && let Some(img) = self.art.previous.clone()
        {
            self.art.refs.push(img);
        }
        self.art.relink = r.with_image && self.art.refs.is_empty();
        self.status = if self.art.relink {
            "已恢复参数。出于隐私考虑，需重新添加原参考图。".into()
        } else if self.compose.source == Source::Builtin {
            "已恢复内置生成参数，请核对编号与选区。".into()
        } else {
            format!("已恢复{}任务参数。服务地址和模型名请再次核对。", r.source)
        };
    }

    fn archive_window(&mut self, ctx: &egui::Context, tools: &crate::runtime_tools::Tools) {
        if !self.art.archive {
            return;
        }
        if !self.working() && self.art.memory.records.iter().any(|r| r.source == Source::Moss.name())
            && self.compose.moss.last_refresh.is_none_or(|stamp| stamp.elapsed() > Duration::from_secs(2)) {
            self.compose.moss.last_refresh = Some(Instant::now());
            self.art.memory.reconcile_moss();
        }
        let mut download = None;
        self.art.shelf.poll(ctx);
        let idle = !self.working();
        let mut restore = None;
        let mut pick = None;
        let mut restore_edit = None;
        let mut delete = None;
        let mut reference = None;
        let mut preview = None;
        let response = egui::Modal::new(egui::Id::new("art_archive")).show(ctx, |ui| {
            let size = ctx.content_rect().size();
            ui.set_width((size.x - 60.).clamp(230., 520.));
            ui.horizontal_wrapped(|ui| {
                ui.heading("本地创作记录");
                if ui.button("关闭").clicked() {
                    ui.close();
                }
            });
            ui.weak("保存文本草稿和最近 32 条任务。MOSS 结果自动入库，其他图片手动保存。");
            ui.horizontal(|ui| {
                ui.add(egui::TextEdit::singleline(&mut self.art.query)
                    .hint_text("搜索方案、素材、描述或编号")
                    .desired_width((ui.available_width()-70.).max(120.)).char_limit(120));
                if ui.small_button("清空").clicked(){self.art.query.clear();}
            });
            let query=self.art.query.trim().to_lowercase();
            let filter=|fields:&[&str]| query.is_empty() || fields.iter().any(|s|s.to_lowercase().contains(&query));
            egui::ScrollArea::vertical()
                .max_height((size.y-210.).clamp(100.,650.))
                .show(ui, |ui| {
                    let mut matches=0;
                    ui.strong("重绘方案");
                    if self.art.memory.edits.is_empty() && query.is_empty(){
                        ui.weak("在选中的参考图下点击「存方案」，重启后可恢复原图和选区。");
                    }
                    for (i,edit) in self.art.memory.edits.iter().enumerate(){
                        let d=&edit.draft;
                        if !filter(&[&edit.title,&d.prompt,&edit.engine,d.mode.name(),&d.seed.to_string()]){continue;}
                        matches+=1;
                        ui.push_id(("saved-edit",i),|ui|{
                            ui.horizontal_wrapped(|ui|{
                                ui.label(egui::RichText::new(&edit.title).strong());
                                ui.weak(format!("{} · {} · {} × {}",edit.engine,edit.region(),d.width,d.height));
                            });
                            if self.art.deleting.as_ref()==Some(&edit.id) {
                                ui.weak("删除此方案和保存在本机的方案副本？原图文件及已收藏的成品会保留。");
                                ui.horizontal_wrapped(|ui|{
                                    if ui.button("确认删除").clicked(){delete=Some(i);}
                                    if ui.button("取消").clicked(){self.art.deleting=None;}
                                });
                            }else{
                                ui.horizontal_wrapped(|ui|{
                                    if ui.add_enabled(idle,egui::Button::new("恢复方案"))
                                        .on_hover_text("恢复输入与选区，不自动发送或替换画布").clicked(){
                                        restore_edit=Some(i);
                                    }
                                    if ui.small_button("删除").clicked(){self.art.deleting=Some(edit.id.clone());}
                                    ui.weak(d.mode.name()).on_hover_text(&d.prompt);
                                });
                            }
                        });
                    }
                    ui.separator();
                    ui.strong("我的素材库");
                    if self.art.memory.assets.is_empty() && query.is_empty() {
                        ui.weak("在生成结果下点击「加入素材库」即可长期保存。");
                    }
                    for (i, asset) in self.art.memory.assets.iter().enumerate() {
                        if !filter(&[&asset.prompt,&asset.detail]) {continue;}
                        matches+=1;
                        ui.horizontal(|ui| {
                            self.art.shelf.show(ui,&asset.id,&self.art.memory);
                            ui.vertical(|ui|{
                                ui.label(format!("{} · {}",asset.prompt.chars().take(26).collect::<String>(),asset.detail));
                                ui.horizontal_wrapped(|ui|{
                                    if ui.small_button("查看").clicked(){preview=Some(i);}
                                    if ui.small_button("取回候选").clicked() {pick = Some(i);}
                                    if ui.add_enabled(idle,egui::Button::new("作为参考").small()).clicked(){
                                        reference=Some(i);
                                    }
                                });
                            });
                        });
                    }
                    ui.separator();
                    ui.strong("任务历史");
                    if self.art.memory.records.is_empty() && query.is_empty() {
                        ui.weak("尚未提交生成任务");
                    }
                    for (i, record) in self.art.memory.records.iter().enumerate() {
                        if !filter(&[&record.draft.prompt,record.draft.mode.name(),&record.source,&record.state,&record.draft.seed.to_string()]){
                            continue;
                        }
                        matches+=1;
                        ui.horizontal_wrapped(|ui| {
                            if ui
                                .add_enabled(!self.working(), egui::Button::new("复用"))
                                .clicked()
                            {
                                restore = Some(i);
                            }
                            if record.source == Source::Moss.name() && record.state == "可重试下载"
                                && ui.add_enabled(idle, egui::Button::new("仅重试下载")).clicked() {
                                download = Some(i);
                            }
                            ui.weak(format!(
                                "{} · {} · {}",
                                record.source,
                                record.draft.mode.name(),
                                record.state
                            ));
                        });
                        ui.label(&record.draft.prompt);
                        let d = &record.draft;
                        if record.source == Source::Builtin.name()
                            || record.source == Source::Local.name()
                            || record.source == Source::Moss.name()
                        {
                            let number = if d.seed < 0 {
                                "旧记录未保留编号".into()
                            } else {
                                format!("起始编号 {}", d.seed)
                            };
                            ui.weak(format!(
                                "{} × {} · {} 步 · {number}",
                                d.width, d.height, d.steps
                            ));
                        }
                        ui.separator();
                    }
                    if !query.is_empty(){
                        ui.weak(if matches==0 {"没有符合条件的记录".into()}else{format!("找到 {matches} 条记录")});
                    }else if !self.art.clear {
                        if !self.art.memory.records.is_empty() && ui
                            .add_enabled(!self.working(), egui::Button::new("清除任务历史"))
                            .clicked()
                        {
                            self.art.clear = true;
                        }
                    } else {
                        ui.label("清除本地任务记录？草稿、已保存的素材和重绘方案会保留。");
                        ui.horizontal(|ui| {
                            if ui.button("确认清除").clicked() {
                                self.art.clear = false;
                                self.art.memory.records.clear();
                                self.art.memory.changed();
                                self.art.previous = None;
                                self.art.local_session = None;
                            }
                            if ui.button("取消").clicked() {
                                self.art.clear = false;
                            }
                        });
                    }
                });
            if let Some(root) = &self.art.memory.base {
                ui.weak(root.display().to_string());
            }
        });
        if response.should_close() {
            self.art.archive = false;
            self.art.clear = false;
            self.art.deleting = None;
        }
        if let Some(index) = download {
            if let Err(e) = self.retry_download(ctx, tools, index) { self.status = e; }
            self.art.archive = false;
        }
        if let Some(index) = delete {
            self.art.deleting = None;
            if let Err(e) = self.art.memory.remove_edit(index) {
                self.status = e;
                self.art.archive = false;
            }
        }
        if let Some(index) = restore_edit {
            if let Err(e) = self.restore_edit(ctx, index) {
                self.status = e;
            }
            self.art.archive = false;
        }
        if let Some(index) = reference.or(preview) {
            let asset = &self.art.memory.assets[index];
            let path = self
                .art
                .memory
                .path(&asset.id)
                .ok_or_else(|| "该图片已移走，请重新添加。".to_string());
            if preview.is_some() {
                match path
                    .and_then(|p| Viewer::new(ctx, vec![(&p, "收藏素材".into())], false, None))
                {
                    Ok(v) => self.art.viewer = Some(v),
                    Err(e) => self.status = e,
                }
            } else {
                self.add_reference(path.and_then(|p| Reference::open(ctx, &p, "收藏素材")));
            }
            self.art.archive = false;
        }
        if let Some(index) = restore {
            self.restore_record(index);
            self.art.archive = false;
        }
        if let Some(index) = pick {
            let asset = &self.art.memory.assets[index];
            let result = self
                .art
                .memory
                .path(&asset.id)
                .ok_or_else(|| "该图片已移走，请重新添加。".to_string())
                .and_then(|p| copy_product(&p, asset.detail.clone(), Target::Canvas))
                .and_then(|p| Candidate::load(ctx, p, asset.prompt.clone()));
            match result {
                Ok(c) => {
                    self.compose.history.insert(0, c);
                    self.compose.selected = 0;
                    self.compose.history.truncate(4);
                    self.status = "素材已取回，未更改画布。".into();
                }
                Err(e) => self.status = e,
            }
            self.art.archive = false;
        }
        if !self.art.archive {
            self.art.deleting = None;
            self.art.clear = false;
            self.art.shelf = Shelf::default();
        }
    }

    fn results(&mut self, ui: &mut egui::Ui, busy: bool) {
        let ctx = ui.ctx().clone();
        let c = &mut self.compose;
        if c.history.is_empty() {
            return;
        }
        ui.separator();
        ui.horizontal_wrapped(|ui| {
            for (i, r) in c.history.iter().enumerate() {
                if ui
                    .add(
                        egui::Button::image(
                            egui::Image::new(&r.preview).max_size(egui::vec2(44., 48.)),
                        )
                        .selected(i == c.selected),
                    )
                    .on_hover_text(&r.product.notices)
                    .clicked()
                {
                    if c.selected != i {
                        self.art.compare = c.selected;
                        c.selected = i;
                    }
                }
            }
        });
        let selected = &c.history[c.selected];
        let w = ui.available_width();
        let alpha = if !crate::atelier::reduce_motion(ui.ctx()) && c.selected == 0 {
            self.art
                .arrived
                .map_or(1., |v| (v.elapsed().as_secs_f32() * 5.).clamp(0.1, 1.))
        } else {
            1.
        };
        if alpha < 1. {
            ctx.request_repaint();
        }
        let mut open = false;
        ui.vertical_centered(|ui| {
            open = ui
                .add(
                    egui::Image::new(&selected.preview)
                        .max_size(egui::vec2(w, 240.))
                        .tint(egui::Color32::WHITE.gamma_multiply(alpha))
                        .sense(egui::Sense::click()),
                )
                .on_hover_text("查看大图与局部放大")
                .clicked();
        });
        let mut view = None;
        let mut prepare = false;
        let mut keep = false;
        let mut edit = false;
        let mut add = false;
        ui.horizontal_wrapped(|ui| {
            if ui.button("大图").clicked() || open {
                view = Some(vec![(selected.product.image.path(), "当前候选".to_owned())]);
            }
            if c.history.len() > 1
                && ui
                    .button("两张对照")
                    .on_hover_text("比较当前候选与上次选中的候选")
                    .clicked()
            {
                let mut other = self.art.compare.min(c.history.len() - 1);
                if other == c.selected {
                    other = (other + 1) % c.history.len();
                }
                view = Some(vec![
                    (selected.product.image.path(), "当前候选".into()),
                    (c.history[other].product.image.path(), "对照候选".into()),
                ]);
            }
            if let Some(reference) = selected.origin.as_ref()
                && ui.button("对比原图").clicked()
            {
                view = Some(vec![
                    (reference.image.path(), "原图".into()),
                    (selected.product.image.path(), "当前候选".into()),
                ]);
            }
            if ui.button("继续修改").clicked() {
                add = true;
            }
            if ui.button("局部重绘").clicked() {
                edit = true;
            }
            if ui
                .button("去白底留边")
                .on_hover_text("另建候选，仅清理边框相连的近白底或透明底，留出 5% 的变形边距。")
                .clicked()
            {
                prepare = true;
            }
            if ui.button("加入素材库").clicked() {
                keep = true;
            }
        });
        if let Some(files) = view {
            match Viewer::new(&ctx, files, false, None) {
                Ok(v) => self.art.viewer = Some(v),
                Err(e) => self.status = e,
            }
        }
        let suggestion = selected.details(ui, c.source);
        ui.collapsing("查看描述和结果信息", |ui| {
            ui.label(&selected.product.notices);
            ui.label(&selected.prompt);
            if ui.button("复用描述").clicked() {
                self.request.prompt = selected.prompt.clone();
                c.preset = 0;
                c.style = 0;
                c.send_prompt = false;
            }
        });
        if let Some(fix) = suggestion {
            if let Some(area) = fix.area {
                match Reference::open(&ctx, selected.product.image.path(), "局部修正") {
                    Ok(mut reference) => {
                        reference.rect = Some(area);
                        self.add_reference(Ok(reference));
                        self.apply_fix(fix);
                        self.show_reference(&ctx, true);
                    }
                    Err(e) => self.status=e,
                }
            } else {
                if self.request.prompt.trim().is_empty() && c.brief.empty() {
                    self.request.prompt=selected.prompt.clone();
                }
                self.apply_fix(fix);
            }
            return;
        }
        if keep {
            self.status = match self.art.memory.store(
                selected.product.image.path(),
                selected.prompt.clone(),
                selected.product.notices.clone(),
            ) {
                Ok(()) => "已复制到本地素材库，可从历史中取回。".into(),
                Err(e) => e,
            }
        }
        if prepare {
            let outcome = prepare_candidate(&ctx, selected);
            match outcome {
                Ok(cand) => {
                    self.compose.history.insert(0, cand);
                    self.compose.history.truncate(4);
                    self.compose.selected = 0;
                    self.status = "已另建透明底候选，请对比原图，确认边缘细节。".into();
                }
                Err(e) => self.status = e,
            }
            return;
        }
        if add || edit {
            let img = Reference::open(&ctx, selected.product.image.path(), "选中候选");
            if img.is_ok() {
                self.request.prompt.clear();
                self.compose.preset = 0;
                self.compose.send_prompt = false;
            }
            self.add_reference(img);
            if edit {
                self.show_reference(&ctx, true);
            }
        }
        let mut target = None;
        ui.add_enabled_ui(!busy && !self.working(), |ui| {
            if ui
                .add(theme::primary_button("采用这张图，放到画布").min_size(egui::vec2(w, 31.)))
                .clicked()
            {
                target = Some(Target::Canvas);
            }
            ui.horizontal_wrapped(|ui| {
                for next in [Target::Segment, Target::Build, Target::SaveProject] {
                    if ui.button(next.label()).clicked() {
                        target = Some(next);
                    }
                }
            });
        });
        if let Some(next) = target {
            self.send_selected(next);
        }
    }

    fn send_current(&mut self, ctx: &egui::Context, next: Target) {
        let current = self.request.prompt.contains("画布")
            || self.request.prompt.contains("当前素材")
            || self.request.prompt.contains("当前角色");
        let canvas = &self.art.context;
        let result = if current && (canvas.image.is_some() || canvas.doc.is_some()) {
            canvas.snapshot(ctx, false)
        } else if let Some(r) = self.art.refs.first() {
            Ok(r.clone())
        } else if !self.compose.history.is_empty() {
            self.send_selected(next);
            return;
        } else {
            canvas.snapshot(ctx, false)
        };
        self.queue_confirm(result.and_then(|r| copy_product(r.image.path(), r.name, next)));
    }
    fn send_selected(&mut self, next: Target) {
        let Some(c) = self.compose.history.get(self.compose.selected) else {
            return;
        };
        self.queue_confirm(copy_product(
            c.product.image.path(),
            format!("{}\n{}", c.product.notices, c.summary()),
            next,
        ));
    }
    fn queue_confirm(&mut self, result: Result<Product, String>) {
        match result {
            Ok(p) => self.art.confirm = Some(p),
            Err(e) => self.status = e,
        }
    }
    fn confirm_window(&mut self, ctx: &egui::Context, busy: bool) -> Option<Product> {
        let current = self.art.confirm.as_ref()?;
        let mut agreed = false;
        let modal=egui::Modal::new(egui::Id::new("confirm_image")).show(ctx,|ui|{
            ui.set_width((ctx.content_rect().width()-60.).clamp(200.,420.));
            ui.heading(current.next.label());
            ui.label(&current.notices);
            ui.label("将以这张图新建画布，并替换当前编辑内容。请先保存需要保留的旧项目。原始图片不会被改动，候选图可以再次使用。");
            ui.horizontal_wrapped(|ui|{
                if ui.button("返回").clicked(){ui.close();}
                if ui.add_enabled(!busy&&!self.working(),theme::primary_button("确认使用")).clicked(){agreed=true;}
            });
        });
        if agreed {
            return self.art.confirm.take();
        }
        if modal.should_close() {
            self.art.confirm = None;
        }
        None
    }
}

fn prepare_candidate(ctx: &egui::Context, selected: &Candidate) -> Result<Candidate, String> {
    let mut image = reference::read(selected.product.image.path())?;
    if !remove_white_margin(&mut image) {
        return Err("未发现足够的边缘白底，复杂背景请使用智能分层。".into());
    }
    let pad = image.width().max(image.height()).div_ceil(20);
    let (w, h) = (image.width() + pad * 2, image.height() + pad * 2);
    if w as u64 * h as u64 > 4096 * 4096 {
        return Err("增加留白后图片过大，请先缩小。".into());
    }
    let mut padded = RgbaImage::new(w, h);
    image::imageops::replace(&mut padded, &image, pad.into(), pad.into());
    let image = reference::photo(&padded)?;
    let mut candidate = Candidate::load(
        ctx,
        Product {
            image,
            notices: format!("去白底副本 · {w} × {h}"),
            next: Target::Canvas,
        },
        selected.prompt.clone(),
    )?;
    candidate.origin = Some(Reference::open(
        ctx,
        selected.product.image.path(),
        "清理前",
    )?);
    Ok(candidate)
}

// Only remove near-white pixels reachable from an outside edge. A white ribbon
// inside a dark outline has no path to the background and must survive.
fn remove_white_margin(img: &mut RgbaImage) -> bool {
    let (w, h) = img.dimensions();
    if w < 2 || h < 2 {
        return false;
    }
    let mut pending = std::collections::VecDeque::new();
    let enqueue =
        |img: &mut RgbaImage, pending: &mut std::collections::VecDeque<(u32, u32)>, x, y| {
            let px = &mut img[(x, y)];
            if px[3] > 0 && px[0].min(px[1]).min(px[2]) >= 246 {
                *px = Rgba([0; 4]);
                pending.push_back((x, y));
            }
        };
    for x in 0..w {
        for y in [0, h - 1] {
            enqueue(img, &mut pending, x, y);
        }
    }
    for y in 0..h {
        for x in [0, w - 1] {
            enqueue(img, &mut pending, x, y);
        }
    }
    while let Some((x, y)) = pending.pop_front() {
        if x > 0 {
            enqueue(img, &mut pending, x - 1, y);
        }
        if y > 0 {
            enqueue(img, &mut pending, x, y - 1);
        }
        if x + 1 < w {
            enqueue(img, &mut pending, x + 1, y);
        }
        if y + 1 < h {
            enqueue(img, &mut pending, x, y + 1);
        }
    }
    let clear = img.pixels().filter(|p| p[3] < 8).count();
    let area = w as usize * h as usize;
    clear > area / 30 && clear < area - area / 100
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn white_inside_an_outline_is_protected() {
        let mut im = RgbaImage::from_pixel(32, 48, Rgba([255; 4]));
        for x in 10..20 {
            for y in 12..28 {
                if x == 10 || x == 19 || y == 12 || y == 27 {
                    im[(x, y)] = Rgba([18, 40, 74, 255]);
                }
            }
        }
        assert!(remove_white_margin(&mut im));
        assert_eq!(im[(1, 1)][3], 0);
        assert_eq!(im[(15, 16)], Rgba([255; 4]));
    }
}
