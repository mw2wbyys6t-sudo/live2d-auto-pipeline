//! One local identity across the editor, generation, runtime, and pet.
pub(crate) mod models;
pub(crate) use store::valid_name as valid_identity;
mod store;
mod ui;
use super::{Stage, Studio, inference, project, workspace_store::WorkspaceLayout};
use eframe::egui;
use std::{
    path::{Path, PathBuf},
    sync::{Arc, mpsc},
    time::Duration,
};
use store::{Card, Lease, Options, Result, Shelf, workspace};
pub(crate) use ui::{draw_picker, home_shortcuts, library_rows};

#[derive(Clone, PartialEq)]
struct Stamp {
    rev: (u64, u64),
    source: Option<PathBuf>,
    model: String,
    stage: Stage,
    options: Options,
}
struct Save {
    owner: Lease,
    stamp: Stamp,
    settings: project::Settings,
    layers: Option<Arc<inference::Segmentation>>,
    write_snapshot: bool,
    write_model: bool,
    reason: &'static str,
}
type Receipt = std::result::Result<(Lease, Stamp), String>;
impl Save {
    fn run(mut self, ws: &WorkspaceLayout) -> Result<(Lease, Stamp)> {
        let card = &mut self.owner.card;
        let dir = card.folder(ws)?;
        card.stage = self.stamp.stage;
        card.options = self.stamp.options.clone();
        if self.stamp.model.is_empty() {
            card.model = None;
        } else if self.write_model || card.model.is_none() {
            let src = Path::new(&self.stamp.model);
            if src.is_file()
                && src
                    .to_string_lossy()
                    .to_ascii_lowercase()
                    .ends_with(".model3.json")
            {
                let src = src.canonicalize()?;
                card.model = Some(if src.starts_with(dir.canonicalize()?) {
                    src.strip_prefix(dir.canonicalize()?)?.to_path_buf()
                } else {
                    models::ingest(&src, &dir)?
                });
            } else {
                return Err("关联的模型不可用，请重新导入模型文件".into());
            }
        }
        self.settings.runtime_model = card.model_path(ws)?;
        // A role must be reusable on another installation without selecting
        // a model for segmentation or executing any user-supplied manifest.
        self.settings.model_manifest = None;
        if self.write_snapshot
            && (self.stamp.source.is_some()
                || self.layers.is_some()
                || self.settings.motion.is_some()
                || card.snapshot.is_some())
        {
            self.settings.identity = Some(project::Identity {
                name: card.name.clone(),
                description: card.description.clone(),
            });
            if self.stamp.source.is_none()
                && !card.custom_cover
                && let Some(doc) = self.layers.as_deref()
            {
                let file = PathBuf::from(format!("cover-{}.png", uuid::Uuid::new_v4().simple()));
                image::imageops::thumbnail(&doc.composite(), 324, 408).save(dir.join(&file))?;
                card.cover = Some(file);
            }
            let count = self.layers.as_ref().map_or(0, |s| s.layers.len());
            let path = project::save(
                &dir,
                self.stamp.source.as_deref(),
                self.layers,
                self.settings,
            )?;
            card.append(ws, &path, count, self.reason)?;
        }
        self.owner.commit(ws)?;
        Ok((self.owner, self.stamp))
    }
}

#[derive(Default)]
pub(crate) struct Book {
    lease: Option<Lease>,
    cards: Vec<Card>,
    issues: Vec<String>,
    listed: bool,
    pub(crate) dialog: Option<ui::Dialog>,
    shelf: Shelf,
    query: String,
    saved: Option<Stamp>,
    pending: Option<mpsc::Receiver<Receipt>>,
    due: Option<(Stamp, f64)>,
    pub(crate) note: String,
    fail: Option<String>,
    pub(crate) close_warning: Option<String>,
    skip_save_on_exit: bool,
    thumbs: std::collections::HashMap<PathBuf, egui::TextureHandle>,
    new_art: Option<[egui::TextureHandle; 2]>,
}
impl Book {
    pub(crate) fn active(&self) -> Option<&Card> {
        self.lease.as_ref().map(|v| &v.card)
    }
    pub(crate) fn new_dialog(&mut self) {
        self.dialog = Some(ui::Dialog::default());
    }
    pub(crate) fn open_library(&mut self) {
        self.listed = false;
        self.shelf = Shelf::Recent;
    }
    fn refresh(&mut self) {
        self.listed = true;
        match workspace().and_then(|ws| Card::list(&ws)) {
            Ok((cards, errors)) => {
                self.cards = cards;
                self.issues = errors;
            }
            Err(e) => self.issues = vec![format!("无法读取本机角色 · {e}")],
        }
    }
}
struct Prepared {
    lease: Lease,
    doc: Option<project::Project>,
    preview: Option<image::RgbaImage>,
    runtime: Option<PathBuf>,
}
impl Prepared {
    fn load(ws: &WorkspaceLayout, lease: Lease) -> Result<Self> {
        let c = &lease.card;
        if c.shelf != Shelf::Recent {
            return Err("先将角色恢复至项目库".into());
        }
        let mut doc = c
            .project_path(ws)?
            .as_deref()
            .map(project::open)
            .transpose()?;
        let runtime = c.model_path(ws)?;
        let mut preview = None;
        if let Some(doc) = &mut doc {
            doc.settings.runtime_model = None;
            doc.settings.model_manifest = None;
            if let Some(src) = &doc.source {
                preview = Some(
                    inference::open_image(src)?
                        .thumbnail(1000, 1000)
                        .into_rgba8(),
                )
            }
        }
        Ok(Self {
            lease,
            doc,
            preview,
            runtime,
        })
    }
}

impl Studio {
    fn role_stamp(&self) -> Stamp {
        let model = if self.tools.model.ends_with(".model3.json")
            && Path::new(&self.tools.model).is_file()
            && (self.pipeline.last_build.is_none() || self.pipeline.delivery_ready())
        {
            self.tools.model.clone()
        } else {
            String::new()
        };
        Stamp {
            rev: self.edit_revision(),
            source: self.image.clone(),
            model,
            stage: self.stage,
            options: Options {
                generator: self.show_generator,
                mirror: Some(self.face_capture.mirror),
                filter: Some([
                    self.face_capture.deadzone,
                    self.face_capture.min_cutoff,
                    self.face_capture.beta,
                ]),
                link: Some(self.link_face_to_pet),
                face_camera: Some(self.face_capture.camera_index),
                pan: Some([self.atelier.pan.x, self.atelier.pan.y]),
                selected: self.selected_layer,
                show_source: self.show_source,
                zoom: self.zoom,
                checkerboard: self.checkerboard,
            },
        }
    }
    fn role_packet(&self, reason: &'static str) -> Option<Save> {
        let owner = self.characters.lease.clone()?;
        let stamp = self.role_stamp();
        if self.characters.saved.as_ref() == Some(&stamp) {
            return None;
        }
        let write_snapshot = self
            .characters
            .saved
            .as_ref()
            .is_none_or(|s| s.rev != stamp.rev || s.source != stamp.source);
        let write_model = self
            .characters
            .saved
            .as_ref()
            .is_none_or(|s| s.model != stamp.model);
        Some(Save {
            write_model,
            owner,
            stamp,
            settings: self.snapshot_settings(),
            layers: self.segmentation.clone(),
            reason,
            write_snapshot,
        })
    }
    fn accept_role_save(&mut self, result: Receipt) -> Result<()> {
        self.characters.pending = None;
        self.characters.due = None;
        match result {
            Ok((lease, stamp)) => {
                if self
                    .characters
                    .active()
                    .is_none_or(|c| c.id != lease.card.id)
                {
                    return Err("已忽略其他角色的保存回执".into());
                }
                if self.role_stamp() == stamp {
                    self.has_unsaved_edits = false;
                    self.live_preview.binding_dirty = false;
                }
                self.characters.saved = Some(stamp);
                self.characters.lease = Some(lease);
                self.characters.note = "已保存".into();
                self.characters.fail = None;
                self.characters.listed = false;
                Ok(())
            }
            Err(e) => {
                self.characters.fail = Some(e.clone());
                self.characters.note = "未能保存".into();
                Err(e.into())
            }
        }
    }
    fn flush_role(&mut self) -> Result<()> {
        if let Some(rx) = self.characters.pending.take() {
            let result = rx.recv().unwrap_or_else(|_| Err("角色保存任务中断".into()));
            self.accept_role_save(result)?;
        }
        if self.characters.active().is_some() {
            self.generation.save_role_draft()?;
            self.pet_center.save_role()?;
            if let Some(save) = self.role_packet("保存进度") {
                let ws = workspace()?;
                self.accept_role_save(save.run(&ws).map_err(|e| e.to_string()))?;
            }
        }
        Ok(())
    }
    pub(crate) fn save_role(&mut self) -> bool {
        if self.characters.active().is_none() {
            return false;
        }
        match self.flush_role() {
            Ok(()) => self.status = format!("已保存「{}」", self.active_character_name()),
            Err(e) => {
                self.error = Some(format!("保存未完成，原进度仍保留 · {e}"));
                return false;
            }
        }
        true
    }
    pub(crate) fn guard_close(&mut self, ctx: &egui::Context, tray_exit: bool) {
        let requested = ctx.input(|i| i.viewport().close_requested());
        if (requested || tray_exit) && !self.characters.skip_save_on_exit {
            if self.characters.close_warning.is_none() {
                let result = if self.paint.is_some() || self.retouch.is_some() || self.local_part.is_some() {
                    Err("当前还有未应用的笔触或局部调整。请先返回画布完成编辑。".into())
                } else if self.role_busy() {
                    Err("制作或导出还在进行。现在退出将中断尚未完成的任务。".into())
                } else {
                    self.before_change().map_err(|e| {
                        format!("保存未完成，原进度仍在。请检查磁盘空间或另存工程。\n{e}")
                    })
                };
                self.characters.close_warning = result.err();
                if tray_exit && self.characters.close_warning.is_none() {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close)
                }
            }
            if self.characters.close_warning.is_some() {
                if requested {
                    ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
                }
                if tray_exit {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(false));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                }
            }
        }
    }
    pub(crate) fn draw_close_warning(&mut self, ctx: &egui::Context) {
        let Some(problem) = self.characters.close_warning.as_ref() else {
            return;
        };
        let mut back = false;
        let mut retry = false;
        let mut exit = false;
        let dialog = egui::Modal::new(egui::Id::new("role-quit"))
            .frame(crate::theme::modal_window_frame())
            .show(ctx, |ui| {
                ui.set_width((ctx.content_rect().width() - 80.).clamp(250., 440.));
                ui.heading("暂时无法安全退出");
                ui.add_space(8.);
                ui.label(problem);
                ui.add_space(12.);
                ui.horizontal_wrapped(|ui| {
                    back = ui.add(crate::theme::primary_button("返回作品")).clicked();
                    if !self.role_busy() {
                        retry = ui.button("保存并退出").clicked();
                    }
                    exit = ui.button("放弃未保存的更改并退出").clicked();
                });
            });
        if exit {
            self.characters.skip_save_on_exit = true;
            self.characters.close_warning = None;
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        } else if retry {
            self.characters.close_warning = None;
            self.guard_close(ctx, true);
        } else if back || dialog.should_close() {
            self.characters.close_warning = None;
        }
    }
    pub(crate) fn save_on_exit(&mut self) {
        if !self.characters.skip_save_on_exit {
            let _ = self.flush_role();
        }
    }
    pub(crate) fn role_tick(&mut self, ctx: &egui::Context) {
        if self.characters.active().is_none() {
            self.draft_tick(ctx);
            return;
        }
        if let Some(rx) = &self.characters.pending {
            let result = match rx.try_recv() {
                Ok(v) => v,
                Err(mpsc::TryRecvError::Empty) => return,
                Err(_) => Err("角色保存未完成".into()),
            };
            if let Err(e) = self.accept_role_save(result) {
                self.error = Some(format!("角色自动保存失败 · {e}"))
            }
        }
        if self.characters.fail.is_some() || self.job.is_some() || self.pipeline.is_building() {
            return;
        }
        let stamp = self.role_stamp();
        if self.characters.saved.as_ref() == Some(&stamp) {
            self.characters.due = None;
            return;
        }
        let now = ctx.input(|i| i.time);
        if self
            .characters
            .due
            .as_ref()
            .is_none_or(|(v, _)| v != &stamp)
        {
            self.characters.due = Some((stamp, now + 2.0));
            self.characters.note = "有更改".into();
        }
        if let Some((_, t)) = &self.characters.due
            && *t > now
        {
            ctx.request_repaint_after(Duration::from_secs_f64((*t - now).min(2.)));
            return;
        }
        let Some(work) = self.role_packet("自动保存") else {
            return;
        };
        let (tx, rx) = mpsc::channel();
        self.characters.pending = Some(rx);
        self.characters.note = "保存中".into();
        let context = ctx.clone();
        std::thread::spawn(move || {
            let result = workspace()
                .and_then(|ws| work.run(&ws))
                .map_err(|e| e.to_string());
            let _ = tx.send(result);
            context.request_repaint();
        });
    }
    pub(crate) fn role_busy(&self) -> bool {
        self.job.is_some()
            || self.pipeline.is_building()
            || self.generation.working()
            || self.motion.has_pending_work()
            || self.rig.has_pending_work()
            || self.pet_center.role_work_pending()
            || self.face_capture.recording
            || self.paint.is_some()
            || self.retouch.is_some()
            || self.local_part.is_some()
    }
    fn before_change(&mut self) -> Result<()> {
        if self.role_busy() {
            return Err("请先完成或取消当前操作，保存后再切换角色".into());
        }
        self.flush_role()?;
        if self.characters.active().is_none()
            && self.has_unsaved_edits
            && (self.image.is_some() || self.segmentation.is_some())
        {
            let ws = workspace()?;
            let owner = Card::initialize(
                &ws,
                &safe_name(&self.active_character_name()),
                "切换前的本地草稿",
            )?;
            let work = Save {
                owner,
                stamp: self.role_stamp(),
                settings: self.snapshot_settings(),
                layers: self.segmentation.clone(),
                write_snapshot: true,
                write_model: true,
                reason: "保留草稿",
            };
            work.run(&ws)?;
            self.characters.listed = false;
        }
        Ok(())
    }
    fn clear_role_workspace(&mut self) {
        self.face_capture.stop_tracking();
        self.companion_chat.cancel_for_switch();
        self.floating_pet.close();
        self.assembly_reset();
        self.reset_work();
        self.image = None;
        self.original_preview = None;
        self.painted_source = None;
        self.paint = None;
        self.path_dialog = None;
        self.recovery = Default::default();
        self.assembly_defaults();
        self.characters.lease = None;
        self.characters.saved = None;
        self.characters.due = None;
        self.characters.fail = None;
        self.characters.note.clear();
        self.characters.listed = false;
        self.local_library = false;
        self.library_hub.open = false;
        self.atelier.previous = None;
        self.atelier.review = None;
        self.stage = Stage::Create;
        self.manifest = None;
        self.home = false;
        self.show_generator = false;
        self.zoom = 1.;
        self.checkerboard = true;
    }
    pub(crate) fn assembly_reset(&mut self) {
        self.local_part=None;
        self.motion = Default::default();
        self.rig = Default::default();
        self.live_preview = Default::default();
        self.inspection = Default::default();
        self.tools.clear_character();
        self.pipeline = Default::default();
        self.show_timeline_drawer = false;
    }
    fn assembly_defaults(&mut self) {
        self.face_capture = Default::default();
        self.link_face_to_pet = true;
        self.generation = Default::default();
        self.companion_chat = Default::default();
    }
    fn activate(
        &mut self,
        ctx: &egui::Context,
        ws: &WorkspaceLayout,
        prepared: Prepared,
    ) -> Result<()> {
        let Prepared {
            lease,
            doc,
            preview,
            runtime,
        } = prepared;
        let folder = lease.card.folder(ws)?;
        let card = lease.card.clone();
        let service_id = card.service_id.as_deref().unwrap_or(&card.id);
        let generator = crate::generation::Panel::for_role(&folder, service_id, &card.name);
        let pets = crate::pet_center::PetCenterPanel::at_role(Some(&folder));
        self.clear_role_workspace();
        self.generation = generator;
        self.pet_center = pets;
        self.companion_chat.character_id = service_id.to_owned();
        self.companion_chat.character_name = card.name.clone();
        self.characters.lease = Some(lease);
        if let Some(project) = doc {
            self.install_document(ctx, project, preview);
            if let Some(path) = &self.image
                && let Ok(img) = inference::open_image(path)
            {
                self.pipeline.update_preflight_fast(path, &img.into_rgba8());
            }
        }
        self.stage = if card.stage == Stage::Production {
            Stage::Create
        } else {
            card.stage
        };
        let options = &card.options;
        self.show_generator = options.generator;
        if let Some(mirror) = options.mirror {
            self.face_capture.mirror = mirror;
        }
        if let Some([d, c, b]) = options.filter {
            self.face_capture.deadzone = d.clamp(0., 1.);
            self.face_capture.min_cutoff = c.clamp(0.01, 10.);
            self.face_capture.beta = b.clamp(0., 3.);
        }
        self.face_capture.camera_index = options.face_camera.unwrap_or(0).clamp(0, 64);
        self.link_face_to_pet = options.link.unwrap_or(true);
        if let Some([x, y]) = options.pan {
            self.atelier.pan = egui::vec2(x.clamp(-10000., 10000.), y.clamp(-10000., 10000.));
        }
        self.zoom = options.zoom.clamp(0.18, 12.);
        self.checkerboard = options.checkerboard;
        if let Some(i) = options.selected
            && self
                .segmentation
                .as_ref()
                .is_some_and(|s| s.layers.len() > i)
        {
            self.select_layer(ctx, Some(i));
        }
        self.show_source = self.image.is_some() && options.show_source;
        if let Some(path) = runtime {
            self.tools.model = path.to_string_lossy().into_owned();
            self.pet_center
                .register_compiled_model(&card.name, &self.tools.model);
        }
        self.characters.saved = Some(self.role_stamp());
        self.characters.note = "已保存".into();
        self.has_unsaved_edits = false;
        self.status = format!("已打开「{}」", card.name);
        self.characters.dialog = None;
        Ok(())
    }
    pub(crate) fn switch_role(&mut self, ctx: &egui::Context, id: &str) -> Result<()> {
        if self.characters.active().is_some_and(|c| c.id == id) {
            self.local_library = false;
            self.home = false;
            return Ok(());
        }
        self.before_change()?;
        let ws = workspace()?;
        let mut lease = Lease::acquire(&ws, id)?;
        if lease.card.shelf != Shelf::Recent {
            return Err("请先恢复角色".into());
        }
        lease.commit(&ws)?;
        let prepared = Prepared::load(&ws, lease)?;
        self.activate(ctx, &ws, prepared)
    }
    pub(crate) fn new_role(
        &mut self,
        ctx: &egui::Context,
        name: &str,
        description: &str,
        from: Start,
    ) -> Result<()> {
        self.before_change()?;
        let ws = workspace()?;
        let mut lease = Card::initialize(&ws, name, description)?;
        let card = &mut lease.card;
        let dst = card.folder(&ws)?;
        match from {
            Start::Blank => {}
            Start::Describe => {
                card.options.generator = true;
            }
            Start::Picture(path) => {
                let mut settings = self.snapshot_settings();
                settings.stage = Stage::Create;
                settings.selected_layer = None;
                settings.zoom = 1.;
                settings.show_source = true;
                settings.runtime_model = None;
                settings.model_manifest = None;
                settings.bindings = Default::default();
                settings.motion = None;
                settings.identity = Some(project::Identity {
                    name: card.name.clone(),
                    description: card.description.clone(),
                });
                let src = project::save(&dst, Some(&path), None, settings)?;
                card.append(&ws, &src, 0, "导入原画")?;
            }
            Start::Model(path) => {
                let file = models::ingest(&path, &dst)?;
                let stem = file
                    .file_name()
                    .and_then(|n| n.to_str())
                    .and_then(|n| n.strip_suffix(".model3.json"));
                if let Some(s) = stem {
                    let img = dst.join(file.with_file_name(format!("{s}.png")));
                    if img.is_file() {
                        card.set_cover(&ws, &img, false)?
                    }
                }
                card.stage = Stage::Pet;
                card.model = Some(file);
            }
        }
        let mut ready = Prepared::load(&ws, lease)?;
        ready.lease.commit(&ws)?;
        self.activate(ctx, &ws, ready)?;
        self.confirm_layers = self.image.is_some();
        Ok(())
    }
    /// Every accepted image (including generated and pasted tempfiles) becomes a
    /// normalized source in a new, private snapshot before the previous canvas changes.
    pub(crate) fn use_portrait(
        &mut self,
        ctx: &egui::Context,
        path: &Path,
        name: &str,
    ) -> Result<()> {
        if self.characters.active().is_none() {
            return self.new_role(ctx, &safe_name(name), "", Start::Picture(path.to_owned()));
        }
        self.before_change()?;
        let ws = workspace()?;
        let mut lease = self.characters.lease.clone().ok_or("找不到当前角色")?;
        let card = &mut lease.card;
        let mut settings = self.snapshot_settings();
        settings.stage = Stage::Create;
        settings.selected_layer = None;
        settings.show_source = true;
        settings.zoom = 1.;
        settings.bindings = Default::default();
        settings.motion = None;
        settings.runtime_model = None;
        settings.model_manifest = None;
        let saved = project::save(&card.folder(&ws)?, Some(path), None, settings)?;
        card.stage = Stage::Create;
        card.model = None;
        card.options = self.role_stamp().options;
        card.options.generator = false;
        card.options.zoom = 1.;
        card.options.selected = None;
        card.options.show_source = true;
        card.options.pan = None;
        card.append(&ws, &saved, 0, "更换原画")?;
        let mut prepared = Prepared::load(&ws, lease)?;
        prepared.lease.commit(&ws)?;
        // Keep the same generation panel and its in-memory candidates for this role.
        let generator = std::mem::take(&mut self.generation);
        let result = self.activate(ctx, &ws, prepared);
        self.generation = generator;
        result?;
        self.confirm_layers = true;
        Ok(())
    }
    pub(crate) fn open_character_service(
        &mut self,
        ctx: &egui::Context,
        id: String,
        name: String,
    ) -> Result<()> {
        if id.trim().is_empty() || id.len() > 160 || id.chars().any(char::is_control) {
            return Err("角色来源无法识别".into());
        }
        let ws = workspace()?;
        if let Some(card) = Card::list(&ws)?
            .0
            .into_iter()
            .find(|c| c.service_id.as_deref() == Some(&id) || c.id == id)
        {
            self.switch_role(ctx, &card.id)?;
        } else {
            self.before_change()?;
            let mut lease = Card::initialize(&ws, &safe_name(&name), "")?;
            lease.card.service_id = Some(id);
            lease.card.options.generator = true;
            lease.commit(&ws)?;
            self.activate(ctx, &ws, Prepared::load(&ws, lease)?)?;
        }
        self.show_generator = true;
        self.settings.show_right_panel = true;
        self.home = false;
        self.stage = Stage::Create;
        self.library_hub.open = false;
        Ok(())
    }

    pub(crate) fn import_document(
        &mut self,
        ctx: &egui::Context,
        mut doc: project::Project,
        input: &Path,
    ) -> Result<()> {
        let ws = workspace()?;
        let input = input.canonicalize()?;
        if let Some(card) = Card::list(&ws)?
            .0
            .into_iter()
            .find(|c| c.project_path(&ws).ok().flatten().as_ref() == Some(&input))
        {
            return self.switch_role(ctx, &card.id);
        }
        self.before_change()?;
        let folder = input.parent().ok_or("工程目录不可用")?;
        let default = folder.file_name().unwrap_or_default().to_string_lossy();
        let identity = doc
            .settings
            .identity
            .take()
            .unwrap_or_else(|| project::Identity {
                name: safe_name(&default),
                description: String::new(),
            });
        let mut lease = Card::initialize(&ws, &identity.name, &identity.description)?;
        let c = &mut lease.card;
        let dir = c.folder(&ws)?;
        c.stage = doc.settings.stage;
        c.options = Options {
            selected: doc.settings.selected_layer,
            show_source: doc.settings.show_source,
            checkerboard: doc.settings.checkerboard,
            zoom: doc.settings.zoom.clamp(0.18, 12.),
            ..Default::default()
        };
        let mut skipped = false;
        if let Some(path) = doc.settings.runtime_model.take() {
            if let Ok(real) = path.canonicalize()
                && real.starts_with(folder)
            {
                match models::ingest(&real, &dir) {
                    Ok(p) => c.model = Some(p),
                    Err(_) => skipped = true,
                }
            } else if let Ok(real) = path.canonicalize()
                && ws
                    .root
                    .join("projects")
                    .canonicalize()
                    .is_ok_and(|p| real.starts_with(p))
            {
                match models::ingest(&real, &dir) {
                    Ok(p) => c.model = Some(p),
                    Err(_) => skipped = true,
                }
            } else {
                skipped = true
            }
        }
        if skipped && doc.source.is_none() && doc.layers.is_none() && doc.settings.motion.is_none()
        {
            return Err("找不到完整模型，原角色未替换".into());
        }
        doc.settings.runtime_model = c.model_path(&ws)?;
        doc.settings.identity = Some(identity);
        doc.settings.model_manifest = None;
        let count = doc.layers.as_ref().map_or(0, |doc| doc.layers.len());
        if doc.source.is_none()
            && let Some(layers) = doc.layers.as_ref()
        {
            let file = PathBuf::from("layers-cover.png");
            image::imageops::thumbnail(&layers.composite(), 324, 408).save(dir.join(&file))?;
            c.cover = Some(file);
        }
        let target = project::save(
            &dir,
            doc.source.as_deref(),
            doc.layers.map(Arc::new),
            doc.settings,
        )?;
        c.append(&ws, &target, count, "导入工程")?;
        let mut prepared = Prepared::load(&ws, lease)?;
        prepared.lease.commit(&ws)?;
        self.activate(ctx, &ws, prepared)?;
        self.status = if skipped {
            "已恢复工程。原模型未随工程保存，可重新制作模型。".into()
        } else {
            "已恢复工程并建立独立工作副本".into()
        };
        Ok(())
    }
    pub(crate) fn ensure_layer_owner(&mut self, ctx: &egui::Context, input: &Path) -> bool {
        if self.characters.active().is_some() {
            return self.guard_replace();
        }
        let name = input.file_stem().unwrap_or_default().to_string_lossy();
        match self.new_role(ctx, &safe_name(&name), "", Start::Blank) {
            Ok(()) => true,
            Err(e) => {
                self.error = Some(e.to_string());
                false
            }
        }
    }
    pub(crate) fn guard_replace(&mut self) -> bool {
        if let Err(e) = self.before_change() {
            self.error = Some(e.to_string());
            false
        } else {
            true
        }
    }
    pub(crate) fn detach_document(&mut self) -> bool {
        if !self.guard_replace() {
            return false;
        }
        if self.characters.active().is_some() {
            self.clear_role_workspace();
            self.pet_center = Default::default();
        } else {
            self.assembly_reset();
        }
        true
    }
}
#[derive(Clone)]
pub(crate) enum Start {
    Blank,
    Describe,
    Picture(PathBuf),
    Model(PathBuf),
}
fn safe_name(label: &str) -> String {
    let name: String = label
        .trim()
        .chars()
        .filter(|c| !c.is_control())
        .take(64)
        .collect();
    if name.is_empty() {
        "新角色".into()
    } else {
        name
    }
}
