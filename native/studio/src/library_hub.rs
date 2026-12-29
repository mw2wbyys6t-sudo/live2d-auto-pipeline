use std::{
    path::Path,
    sync::mpsc,
    time::Duration,
};

use eframe::egui::{self, RichText};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::{api, i18n::Lang, theme};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum LibraryTab {
    #[default]
    Works,
    Trash,
    Characters,
    Projects,
}

#[derive(Clone, Debug, Default, Deserialize)]
pub struct WorkItem {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub prompt: String,
    #[serde(default)]
    pub category: String,
    #[serde(default)]
    pub image_path: String,
    #[serde(default)]
    pub layers_dir: String,
    #[serde(default)]
    pub model_url: String,
    #[serde(default)]
    pub psd_path: String,
    #[serde(default)]
    pub created_at: String,
}

impl WorkItem {
    pub fn display_name(&self) -> &str {
        if !self.name.trim().is_empty() {
            self.name.trim()
        } else if !self.prompt.trim().is_empty() {
            self.prompt.trim()
        } else {
            self.id.as_str()
        }
    }

    pub fn stage_tag(&self) -> &'static str {
        if !self.model_url.trim().is_empty() {
            "已导出模型"
        } else if !self.psd_path.trim().is_empty() {
            "已导出 PSD"
        } else if !self.layers_dir.trim().is_empty() {
            "已分层"
        } else {
            "立绘"
        }
    }
}

#[derive(Clone, Debug, Default, Deserialize)]
pub struct PurgePlan {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub deletable: Vec<String>,
    #[serde(default)]
    pub protected: Vec<String>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct CharacterItem {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub description: String,
    #[serde(default)]
    pub personality: String,
    #[serde(default)]
    pub appearance: String,
    #[serde(default)]
    pub palette: Vec<String>,
    #[serde(default)]
    pub references: Vec<Value>,
    #[serde(default)]
    pub has_embedding: bool,
}

#[derive(Clone, Debug, Default, Deserialize)]
pub struct RemoteProjectItem {
    #[serde(default)]
    pub id: String,
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub stage: String,
    #[allow(dead_code)]
    #[serde(default)]
    pub updated_at: String,
    #[allow(dead_code)]
    #[serde(default)]
    pub layers_dir: String,
}

pub enum LibraryAction {
    OpenModelInRig(String),
    SelectCharacterForGen { id: String, name: String },
    OpenImagePath(String),
}

enum HubReply {
    WorksLoaded(Result<(Vec<WorkItem>, Vec<WorkItem>), String>),
    CharactersLoaded(Result<Vec<CharacterItem>, String>),
    ProjectsLoaded(Result<Vec<RemoteProjectItem>, String>),
    PurgePlanLoaded(Result<PurgePlan, String>),
    MutationDone(Result<String, String>),
}

pub struct LibraryHub {
    pub open: bool,
    pub tab: LibraryTab,
    pub search: String,
    pub stage_filter: String,
    pub works: Vec<WorkItem>,
    pub trash: Vec<WorkItem>,
    pub characters: Vec<CharacterItem>,
    pub projects: Vec<RemoteProjectItem>,
    pub selected_work_id: Option<String>,
    pub edit_work_name: String,
    pub edit_work_category: String,
    pub purge_preview: Option<PurgePlan>,
    // Character editor
    pub selected_char_id: Option<String>,
    pub char_name: String,
    pub char_desc: String,
    pub char_personality: String,
    pub char_appearance: String,
    pub char_palette_csv: String,
    pub ref_image_path: String,
    pub ref_angle: String,
    // Project editor
    pub edit_project_id: String,
    pub edit_project_name: String,
    pub status: String,
    loaded_once: bool,
    pending: Option<mpsc::Receiver<HubReply>>,
}

impl Default for LibraryHub {
    fn default() -> Self {
        Self {
            open: false,
            tab: LibraryTab::Works,
            search: String::new(),
            stage_filter: "all".into(),
            works: Vec::new(),
            trash: Vec::new(),
            characters: Vec::new(),
            projects: Vec::new(),
            selected_work_id: None,
            edit_work_name: String::new(),
            edit_work_category: String::new(),
            purge_preview: None,
            selected_char_id: None,
            char_name: String::new(),
            char_desc: String::new(),
            char_personality: String::new(),
            char_appearance: String::new(),
            char_palette_csv: "#5b8def,#f472b6,#ffffff,#1e293b,#fbbf24,#34d399".into(),
            ref_image_path: String::new(),
            ref_angle: "front".into(),
            edit_project_id: String::new(),
            edit_project_name: String::new(),
            status: String::new(),
            loaded_once: false,
            pending: None,
        }
    }
}

impl LibraryHub {
    pub fn open_tab(&mut self, tab: LibraryTab, ctx: &egui::Context, port: u16) {
        self.open = true;
        self.tab = tab;
        self.refresh_active_tab(ctx, port);
    }

    pub fn poll(&mut self, ctx: &egui::Context, port: u16) {
        let Some(rx) = &self.pending else {
            return;
        };
        match rx.try_recv() {
            Ok(reply) => {
                self.pending = None;
                match reply {
                    HubReply::WorksLoaded(Ok((works, trash))) => {
                        self.status = format!("已载入 {} 份作品 · 回收站 {} 项", works.len(), trash.len());
                        self.works = works;
                        self.trash = trash;
                    }
                    HubReply::WorksLoaded(Err(err)) => {
                        self.status = friendly_api_err(&err);
                    }
                    HubReply::CharactersLoaded(Ok(chars)) => {
                        self.status = format!("已载入 {} 个角色档案", chars.len());
                        self.characters = chars;
                    }
                    HubReply::CharactersLoaded(Err(err)) => {
                        self.status = friendly_api_err(&err);
                    }
                    HubReply::ProjectsLoaded(Ok(projs)) => {
                        self.status = format!("已载入 {} 个工作台项目", projs.len());
                        self.projects = projs;
                    }
                    HubReply::ProjectsLoaded(Err(err)) => {
                        self.status = friendly_api_err(&err);
                    }
                    HubReply::PurgePlanLoaded(Ok(plan)) => {
                        self.status = format!(
                            "永久清理预览就绪：将删除 {} 项，保护 {} 项",
                            plan.deletable.len(),
                            plan.protected.len()
                        );
                        self.purge_preview = Some(plan);
                    }
                    HubReply::PurgePlanLoaded(Err(err)) => {
                        self.status = format!("获取清理预览失败：{}", friendly_api_err(&err));
                    }
                    HubReply::MutationDone(Ok(msg)) => {
                        self.status = msg;
                        self.purge_preview = None;
                        self.refresh_active_tab(ctx, port);
                    }
                    HubReply::MutationDone(Err(err)) => {
                        self.status = format!("操作失败：{}", friendly_api_err(&err));
                    }
                }
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = None;
                self.status = "后台任务提前终止".into();
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

    pub fn refresh_active_tab(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let tab = self.tab;
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let reply = match tab {
                LibraryTab::Works | LibraryTab::Trash => {
                    HubReply::WorksLoaded(fetch_works_and_trash(port))
                }
                LibraryTab::Characters => HubReply::CharactersLoaded(fetch_characters(port)),
                LibraryTab::Projects => HubReply::ProjectsLoaded(fetch_projects(port)),
            };
            let _ = tx.send(reply);
            ctx.request_repaint();
        });
    }

    pub fn draw_modal(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        lang: Lang,
    ) -> Option<LibraryAction> {
        if !self.open {
            return None;
        }
        if !self.loaded_once && self.pending.is_none() {
            self.loaded_once = true;
            self.refresh_active_tab(ctx, port);
        }
        let mut visible = self.open;
        let mut action: Option<LibraryAction> = None;

        theme::draw_modal_scrim(ctx);
        egui::Window::new(lang.pick(
            "作品 · 角色 · 项目与回收站管理中心",
            "Works · Characters · Projects & Trash Center",
        ))
        .open(&mut visible)
        .collapsible(false)
        .frame(theme::modal_window_frame())
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(820.0)
        .default_height(580.0)
        .show(ctx, |ui| {
            let prev_tab = self.tab;
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 5.0;
                for (tab, zh, en) in [
                    (LibraryTab::Works, "作品与模型库", "Works & Models"),
                    (LibraryTab::Trash, "回收站与安全清理", "Trash & Purge"),
                    (LibraryTab::Characters, "角色库与参考图", "Characters & Refs"),
                    (LibraryTab::Projects, "远程项目维护", "Projects"),
                ] {
                    if theme::segmented_tab(ui, self.tab == tab, lang.pick(zh, en)).clicked() {
                        self.tab = tab;
                    }
                }
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui
                        .add_enabled(self.pending.is_none(), egui::Button::new("刷新"))
                        .clicked()
                    {
                        self.refresh_active_tab(ctx, port);
                    }
                    if self.pending.is_some() {
                        ui.spinner();
                    }
                });
            });
            if self.tab != prev_tab {
                self.refresh_active_tab(ctx, port);
            }
            if !self.status.is_empty() {
                ui.add_space(4.0);
                ui.label(RichText::new(&self.status).size(11.5).color(theme::text_secondary()));
            }
            ui.separator();
            ui.add_space(4.0);

            egui::ScrollArea::vertical().show(ui, |ui| match self.tab {
                LibraryTab::Works => {
                    action = self.draw_works_tab(ui, ctx, port);
                }
                LibraryTab::Trash => {
                    self.draw_trash_tab(ui, ctx, port);
                }
                LibraryTab::Characters => {
                    action = self.draw_characters_tab(ui, ctx, port);
                }
                LibraryTab::Projects => {
                    self.draw_projects_tab(ui, ctx, port);
                }
            });
        });

        self.open = visible;
        action
    }

    fn draw_works_tab(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
    ) -> Option<LibraryAction> {
        let mut action = None;
        let idle = self.pending.is_none();
        ui.horizontal_wrapped(|ui| {
            ui.add(
                egui::TextEdit::singleline(&mut self.search)
                    .hint_text("搜索作品名 / 提示词 / 分类 / 模型…")
                    .desired_width(280.0),
            );
            for (code, label) in [
                ("all", "全部"),
                ("layers", "已分层"),
                ("export", "已导出模型"),
            ] {
                if ui.selectable_label(self.stage_filter == code, label).clicked() {
                    self.stage_filter = code.into();
                }
            }
        });
        ui.add_space(6.0);

        let q = self.search.trim().to_ascii_lowercase();
        let filtered: Vec<WorkItem> = self
            .works
            .iter()
            .filter(|w| {
                let stage_ok = match self.stage_filter.as_str() {
                    "layers" => !w.layers_dir.trim().is_empty(),
                    "export" => !w.model_url.trim().is_empty(),
                    _ => true,
                };
                if !stage_ok {
                    return false;
                }
                if q.is_empty() {
                    return true;
                }
                w.name.to_ascii_lowercase().contains(&q)
                    || w.prompt.to_ascii_lowercase().contains(&q)
                    || w.category.to_ascii_lowercase().contains(&q)
                    || w.id.to_ascii_lowercase().contains(&q)
            })
            .cloned()
            .collect();

        if filtered.is_empty() {
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new("暂无匹配作品（若本机后端未启动，请先连接或由工作台托管核心自动拉起）。")
                        .color(theme::text_muted()),
                );
            });
            return None;
        }

        for item in &filtered {
            let selected = self.selected_work_id.as_deref() == Some(item.id.as_str());
            theme::card_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(item.display_name()).size(13.0).strong());
                    theme::badge(ui, item.stage_tag(), theme::accent_cyan(), theme::badge_cyan_bg());
                    if !item.category.trim().is_empty() {
                        theme::badge(ui, &item.category, theme::accent_lavender(), theme::accent_lavender_bg());
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(idle, egui::Button::new("移入回收站").small())
                            .clicked()
                        {
                            self.spawn_post(
                                ctx,
                                port,
                                "/api/generations/trash",
                                serde_json::json!({ "id": item.id }),
                                format!("已将「{}」移入回收站", item.display_name()),
                            );
                        }
                        if ui.small_button(if selected { "收起编辑" } else { "重命名/分类" }).clicked() {
                            if selected {
                                self.selected_work_id = None;
                            } else {
                                self.selected_work_id = Some(item.id.clone());
                                self.edit_work_name = item.name.clone();
                                self.edit_work_category = item.category.clone();
                            }
                        }
                        if !item.model_url.trim().is_empty()
                            && ui.small_button("在绑定中打开").clicked()
                        {
                            action = Some(LibraryAction::OpenModelInRig(item.model_url.clone()));
                        } else if !item.image_path.trim().is_empty()
                            && Path::new(&item.image_path).is_file()
                            && ui.small_button("打开立绘").clicked()
                        {
                            action = Some(LibraryAction::OpenImagePath(item.image_path.clone()));
                        }
                    });
                });
                ui.label(
                    RichText::new(format!("ID: {} · {}", item.id, item.created_at))
                        .size(10.5)
                        .color(theme::text_muted()),
                );
                if selected {
                    ui.add_space(4.0);
                    ui.horizontal(|ui| {
                        ui.label("名称:");
                        ui.add(egui::TextEdit::singleline(&mut self.edit_work_name).desired_width(180.0));
                        ui.label("分类:");
                        ui.add(egui::TextEdit::singleline(&mut self.edit_work_category).desired_width(120.0));
                        if ui
                            .add_enabled(idle, theme::primary_btn("保存修改", idle))
                            .clicked()
                        {
                            self.spawn_patch(
                                ctx,
                                port,
                                "/api/generations",
                                serde_json::json!({
                                    "id": item.id,
                                    "name": self.edit_work_name.trim(),
                                    "category": self.edit_work_category.trim(),
                                }),
                                "作品信息已更新".into(),
                            );
                        }
                    });
                }
            });
            ui.add_space(4.0);
        }
        action
    }

    fn draw_trash_tab(&mut self, ui: &mut egui::Ui, ctx: &egui::Context, port: u16) {
        let idle = self.pending.is_none();
        if let Some(plan) = self.purge_preview.clone() {
            theme::elevated_card_frame(theme::status_err_bg()).show(ui, |ui| {
                ui.label(
                    RichText::new(format!("永久删除二次确认（作品 {}）", plan.id))
                        .size(13.0)
                        .strong()
                        .color(theme::accent_coral()),
                );
                ui.label(
                    RichText::new(format!(
                        "将永久删除 {} 个文件/目录，保留 {} 个受保护路径：",
                        plan.deletable.len(),
                        plan.protected.len()
                    ))
                    .size(11.5),
                );
                for p in plan.deletable.iter().take(6) {
                    ui.monospace(RichText::new(format!("  - [删除] {p}")).size(10.5));
                }
                for p in plan.protected.iter().take(4) {
                    ui.monospace(
                        RichText::new(format!("  - [保护] {p}"))
                            .size(10.5)
                            .color(theme::status_ok()),
                    );
                }
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(idle, theme::primary_btn("确认永久清理", idle))
                        .clicked()
                    {
                        self.spawn_delete(
                            ctx,
                            port,
                            format!("/api/generations?id={}&confirm=true", urlencoding_simple(&plan.id)),
                            format!("已永久清理作品 {}", plan.id),
                        );
                    }
                    if ui.button("取消").clicked() {
                        self.purge_preview = None;
                    }
                });
            });
            ui.add_space(8.0);
        }

        if self.trash.is_empty() {
            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("回收站为空。移入回收站的作品会保留磁盘文件并可随时恢复。").color(theme::text_muted()));
            });
            return;
        }
        for item in self.trash.clone() {
            theme::card_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(item.display_name()).strong());
                    ui.label(RichText::new(&item.id).size(10.5).color(theme::text_muted()));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(idle, egui::Button::new("永久删除预览").small())
                            .clicked()
                        {
                            self.spawn_purge_plan(ctx, port, item.id.clone());
                        }
                        if ui
                            .add_enabled(idle, theme::outline_btn("恢复作品", idle).small())
                            .clicked()
                        {
                            self.spawn_post(
                                ctx,
                                port,
                                "/api/generations/restore",
                                serde_json::json!({ "id": item.id }),
                                format!("已恢复作品「{}」", item.display_name()),
                            );
                        }
                    });
                });
            });
            ui.add_space(4.0);
        }
    }

    fn draw_characters_tab(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
    ) -> Option<LibraryAction> {
        let mut action = None;
        let idle = self.pending.is_none();

        theme::card_frame().show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new(if self.selected_char_id.is_some() {
                        "编辑角色档案"
                    } else {
                        "新建角色档案"
                    })
                    .size(13.0)
                    .strong(),
                );
                if self.selected_char_id.is_some() && ui.small_button("切换为新建").clicked() {
                    self.selected_char_id = None;
                    self.char_name.clear();
                    self.char_desc.clear();
                    self.char_personality.clear();
                    self.char_appearance.clear();
                }
            });
            ui.add_space(4.0);
            egui::Grid::new("char-editor-grid")
                .num_columns(2)
                .spacing([8.0, 4.0])
                .show(ui, |ui| {
                    ui.label("角色名称");
                    ui.add(egui::TextEdit::singleline(&mut self.char_name).desired_width(360.0));
                    ui.end_row();
                    ui.label("简介");
                    ui.add(egui::TextEdit::singleline(&mut self.char_desc).desired_width(360.0));
                    ui.end_row();
                    ui.label("性格设定");
                    ui.add(egui::TextEdit::singleline(&mut self.char_personality).desired_width(360.0));
                    ui.end_row();
                    ui.label("外观描述");
                    ui.add(egui::TextEdit::singleline(&mut self.char_appearance).desired_width(360.0));
                    ui.end_row();
                    ui.label("配色 (Hex 逗号分隔)");
                    ui.add(egui::TextEdit::singleline(&mut self.char_palette_csv).desired_width(360.0));
                    ui.end_row();
                });
            ui.add_space(4.0);
            let palette: Vec<String> = self
                .char_palette_csv
                .split(',')
                .map(|s| s.trim().to_owned())
                .filter(|s| !s.is_empty())
                .take(6)
                .collect();
            if ui
                .add_enabled(
                    idle && !self.char_name.trim().is_empty(),
                    theme::primary_button(if self.selected_char_id.is_some() {
                        "保存角色修改"
                    } else {
                        "创建角色"
                    }),
                )
                .clicked()
            {
                let payload = serde_json::json!({
                    "name": self.char_name.trim(),
                    "description": self.char_desc.trim(),
                    "personality": self.char_personality.trim(),
                    "appearance": self.char_appearance.trim(),
                    "color_palette": palette,
                });
                if let Some(cid) = self.selected_char_id.clone() {
                    self.spawn_put(
                        ctx,
                        port,
                        format!("/api/characters/{}", urlencoding_simple(&cid)),
                        payload,
                        "角色档案已保存".into(),
                    );
                } else {
                    self.spawn_post(ctx, port, "/api/characters", payload, "已新建角色档案".into());
                }
            }

            if let Some(cid) = self.selected_char_id.clone() {
                ui.separator();
                ui.label(RichText::new("参考图登记与视觉特征（CLIP/直方图）").size(12.0).strong());
                ui.horizontal_wrapped(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.ref_image_path)
                            .hint_text("本机参考图路径 (.png/.jpg)…")
                            .desired_width(260.0),
                    );
                    for angle in ["front", "side", "back"] {
                        ui.selectable_value(&mut self.ref_angle, angle.into(), angle);
                    }
                    if ui
                        .add_enabled(
                            idle && !self.ref_image_path.trim().is_empty(),
                            egui::Button::new("登记参考图"),
                        )
                        .clicked()
                    {
                        self.spawn_post(
                            ctx,
                            port,
                            format!("/api/characters/{}/references", urlencoding_simple(&cid)),
                            serde_json::json!({
                                "image_path": self.ref_image_path.trim(),
                                "angle": self.ref_angle,
                            }),
                            format!("已登记 {} 视角参考图", self.ref_angle),
                        );
                    }
                    if ui
                        .add_enabled(idle, theme::outline_btn("重新提取视觉特征", idle))
                        .clicked()
                    {
                        self.spawn_post(
                            ctx,
                            port,
                            format!("/api/characters/{}/embedding", urlencoding_simple(&cid)),
                            serde_json::json!({}),
                            "角色视觉特征提取完成".into(),
                        );
                    }
                });
            }
        });
        ui.add_space(6.0);

        for c in self.characters.clone() {
            theme::card_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(&c.name).size(13.0).strong());
                    if c.has_embedding {
                        theme::badge(ui, "已提取特征", theme::status_ok(), theme::status_ok_bg());
                    }
                    ui.label(
                        RichText::new(format!("参考图 {}", c.references.len()))
                            .size(10.5)
                            .color(theme::text_muted()),
                    );
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(idle, egui::Button::new("删除").small())
                            .clicked()
                        {
                            self.spawn_delete(
                                ctx,
                                port,
                                format!("/api/characters/{}", urlencoding_simple(&c.id)),
                                format!("已删除角色 {}", c.name),
                            );
                        }
                        if ui.small_button("编辑/参考图").clicked() {
                            self.selected_char_id = Some(c.id.clone());
                            self.char_name = c.name.clone();
                            self.char_desc = c.description.clone();
                            self.char_personality = c.personality.clone();
                            self.char_appearance = c.appearance.clone();
                            if !c.palette.is_empty() {
                                self.char_palette_csv = c.palette.join(",");
                            }
                        }
                        if ui.small_button("用于一致性生图").clicked() {
                            action = Some(LibraryAction::SelectCharacterForGen {
                                id: c.id.clone(),
                                name: c.name.clone(),
                            });
                        }
                    });
                });
                if !c.description.trim().is_empty() {
                    ui.label(RichText::new(&c.description).size(11.0).color(theme::text_secondary()));
                }
            });
            ui.add_space(4.0);
        }
        action
    }

    fn draw_projects_tab(&mut self, ui: &mut egui::Ui, ctx: &egui::Context, port: u16) {
        let idle = self.pending.is_none();
        if self.projects.is_empty() {
            theme::card_frame().show(ui, |ui| {
                ui.label(RichText::new("暂无远程工作台项目。").color(theme::text_muted()));
            });
            return;
        }
        for p in self.projects.clone() {
            let editing = self.edit_project_id == p.id;
            theme::card_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(if p.name.is_empty() { &p.id } else { &p.name }).strong());
                    if !p.stage.is_empty() {
                        theme::badge(ui, &p.stage, theme::accent_cyan(), theme::badge_cyan_bg());
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui
                            .add_enabled(idle, egui::Button::new("删除项目").small())
                            .clicked()
                        {
                            self.spawn_delete(
                                ctx,
                                port,
                                format!("/api/projects/{}", urlencoding_simple(&p.id)),
                                format!("已删除项目 {}", p.id),
                            );
                        }
                        if ui.small_button(if editing { "收起" } else { "改名" }).clicked() {
                            if editing {
                                self.edit_project_id.clear();
                            } else {
                                self.edit_project_id = p.id.clone();
                                self.edit_project_name = p.name.clone();
                            }
                        }
                    });
                });
                if editing {
                    ui.horizontal(|ui| {
                        ui.add(egui::TextEdit::singleline(&mut self.edit_project_name).desired_width(220.0));
                        if ui
                            .add_enabled(idle, theme::primary_btn("保存项目名", idle))
                            .clicked()
                        {
                            self.spawn_patch(
                                ctx,
                                port,
                                format!("/api/projects/{}", urlencoding_simple(&p.id)),
                                serde_json::json!({ "name": self.edit_project_name.trim() }),
                                "项目名称已更新".into(),
                            );
                            self.edit_project_id.clear();
                        }
                    });
                }
            });
            ui.add_space(4.0);
        }
    }

    fn spawn_purge_plan(&mut self, ctx: &egui::Context, port: u16, id: String) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let res = fetch_purge_plan(port, &id);
            let _ = tx.send(HubReply::PurgePlanLoaded(res));
            ctx.request_repaint();
        });
    }

    fn spawn_post(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        path: impl Into<String>,
        payload: Value,
        ok_msg: String,
    ) {
        self.spawn_mutation(ctx, port, "POST", path.into(), Some(payload), ok_msg);
    }

    fn spawn_patch(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        path: impl Into<String>,
        payload: Value,
        ok_msg: String,
    ) {
        self.spawn_mutation(ctx, port, "PATCH", path.into(), Some(payload), ok_msg);
    }

    fn spawn_put(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        path: impl Into<String>,
        payload: Value,
        ok_msg: String,
    ) {
        self.spawn_mutation(ctx, port, "PUT", path.into(), Some(payload), ok_msg);
    }

    fn spawn_delete(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        path: impl Into<String>,
        ok_msg: String,
    ) {
        self.spawn_mutation(ctx, port, "DELETE", path.into(), None, ok_msg);
    }

    fn spawn_mutation(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        method: &'static str,
        path: String,
        payload: Option<Value>,
        ok_msg: String,
    ) {
        if self.pending.is_some() {
            return;
        }
        let (tx, rx) = mpsc::channel();
        self.pending = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let url = format!("http://127.0.0.1:{port}{path}");
            let agent = api::agent(Duration::from_secs(30));
            let body_str = payload
                .as_ref()
                .and_then(|v| serde_json::to_string(v).ok())
                .unwrap_or_else(|| "{}".into());
            let resp = match method {
                "POST" => agent
                    .post(&url)
                    .header("Content-Type", "application/json")
                    .send(body_str),
                "PATCH" => agent
                    .patch(&url)
                    .header("Content-Type", "application/json")
                    .send(body_str),
                "PUT" => agent
                    .put(&url)
                    .header("Content-Type", "application/json")
                    .send(body_str),
                "DELETE" => agent.delete(&url).call(),
                _ => agent.get(&url).call(),
            };
            let result = match resp {
                Ok(mut r) => {
                    let status = r.status().as_u16();
                    let body = r.body_mut().read_to_string().unwrap_or_default();
                    if status >= 400 {
                        Err(format!("HTTP {status}: {body}"))
                    } else {
                        Ok(ok_msg)
                    }
                }
                Err(e) => Err(e.to_string()),
            };
            let _ = tx.send(HubReply::MutationDone(result));
            ctx.request_repaint();
        });
    }
}

fn friendly_api_err(err: &str) -> String {
    if err.to_ascii_lowercase().contains("connection refused") {
        "本机核心 API 服务未连接（启动托管核心后可管理作品与角色库）".into()
    } else {
        err.to_owned()
    }
}

fn urlencoding_simple(s: &str) -> String {
    url::form_urlencoded::byte_serialize(s.as_bytes()).collect()
}

fn get_json_data(port: u16, path: &str) -> Result<Value, String> {
    let url = format!("http://127.0.0.1:{port}{path}");
    let mut resp = api::agent(Duration::from_secs(15))
        .get(&url)
        .call()
        .map_err(|e| e.to_string())?;
    let status = resp.status().as_u16();
    let body = resp
        .body_mut()
        .read_to_string()
        .map_err(|e| e.to_string())?;
    if status >= 400 {
        return Err(format!("HTTP {status}: {body}"));
    }
    let val: Value = serde_json::from_str(&body).map_err(|e| e.to_string())?;
    Ok(val.get("data").cloned().unwrap_or(val))
}

fn fetch_works_and_trash(port: u16) -> Result<(Vec<WorkItem>, Vec<WorkItem>), String> {
    let w_data = get_json_data(port, "/api/generations?limit=200")?;
    let t_data = get_json_data(port, "/api/generations/trash")?;
    let works: Vec<WorkItem> = w_data
        .get("generations")
        .cloned()
        .and_then(|v| serde_json::from_value(v).ok())
        .unwrap_or_default();
    let trash: Vec<WorkItem> = t_data
        .get("generations")
        .cloned()
        .and_then(|v| serde_json::from_value(v).ok())
        .unwrap_or_default();
    Ok((works, trash))
}

fn fetch_characters(port: u16) -> Result<Vec<CharacterItem>, String> {
    let data = get_json_data(port, "/api/characters")?;
    let items = data
        .get("characters")
        .cloned()
        .or_else(|| data.is_array().then_some(data))
        .and_then(|v| serde_json::from_value(v).ok())
        .unwrap_or_default();
    Ok(items)
}

fn fetch_projects(port: u16) -> Result<Vec<RemoteProjectItem>, String> {
    let data = get_json_data(port, "/api/projects")?;
    let items = data
        .get("projects")
        .cloned()
        .or_else(|| data.is_array().then_some(data))
        .and_then(|v| serde_json::from_value(v).ok())
        .unwrap_or_default();
    Ok(items)
}

fn fetch_purge_plan(port: u16, id: &str) -> Result<PurgePlan, String> {
    let data = get_json_data(
        port,
        &format!("/api/generations/purge-plan?id={}", urlencoding_simple(id)),
    )?;
    let mut plan: PurgePlan = serde_json::from_value(data).map_err(|e| e.to_string())?;
    if plan.id.is_empty() {
        plan.id = id.to_owned();
    }
    Ok(plan)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn work_item_stage_and_display_name() {
        let mut w = WorkItem {
            id: "g1".into(),
            ..Default::default()
        };
        assert_eq!(w.display_name(), "g1");
        assert_eq!(w.stage_tag(), "立绘");
        w.layers_dir = "/tmp/layers".into();
        assert_eq!(w.stage_tag(), "已分层");
        w.model_url = "/output/m/char.model3.json".into();
        assert_eq!(w.stage_tag(), "已导出模型");
    }

    #[test]
    fn friendly_err_hides_raw_connection_refused() {
        assert!(friendly_api_err("io: Connection refused (os error 111)").contains("未连接"));
    }
}
