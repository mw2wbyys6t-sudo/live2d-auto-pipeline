use super::*;
use crate::{PathAction, theme};
use eframe::egui::*;
#[derive(Default)]
pub(crate) struct Dialog {
    name: String,
    description: String,
    edit: Option<Card>,
    cover: Option<PathBuf>,
    assets: Option<Vec<(String, PathBuf)>>,
    error: String,
}
enum Act {
    Switch(String),
    Copy(String, Option<store::Version>),
    Update(Box<Card>, Option<PathBuf>),
    Create(Start),
    Replace,
}
impl Studio {
    fn pick_action(&mut self, ctx: &Context, action: Act) -> Result<()> {
        match action {
            Act::Switch(id) => self.switch_role(ctx, &id)?,
            Act::Create(_) => unreachable!(),
            Act::Copy(id, version) => {
                self.before_change()?;
                let ws = workspace()?;
                let mut lease = match &self.characters.lease {
                    Some(l) if l.card.id == id => l.clone(),
                    _ => Lease::acquire(&ws, &id)?,
                };
                if let Some(v) = version {
                    lease.card.snapshot = Some(v.file);
                    lease.card.model = v.model;
                    lease.card.options.selected = None;
                }
                let name = lease.card.name.chars().take(57).collect::<String>() + " · 副本";
                let new = lease.duplicate(&ws, &name)?;
                self.activate(ctx, &ws, Prepared::load(&ws, new)?)?;
            }
            Act::Update(details, image) => {
                let ws = workspace()?;
                let active = self.characters.active().is_some_and(|c| c.id == details.id);
                if active {
                    self.before_change()?
                }
                let mut lease = match &self.characters.lease {
                    Some(l) if l.card.id == details.id => l.clone(),
                    _ => Lease::acquire(&ws, &details.id)?,
                };
                if !active && lease.card.revision != details.revision {
                    self.characters.listed = false;
                    return Err("角色资料已更新，请刷新后再修改".into());
                }
                if let Some(path) = image {
                    lease.card.set_cover(&ws, &path, true)?
                }
                lease.card.name = details.name.trim().into();
                lease.card.description = details.description.trim().into();
                lease.card.shelf = details.shelf;
                lease.commit(&ws)?;
                if active {
                    if details.shelf == Shelf::Recent {
                        self.generation.set_character(
                            lease
                                .card
                                .service_id
                                .clone()
                                .unwrap_or_else(|| lease.card.id.clone()),
                            lease.card.name.clone(),
                        );
                        self.companion_chat.character_name = lease.card.name.clone();
                        self.characters.lease = Some(lease);
                    } else {
                        self.clear_role_workspace();
                        self.pet_center = Default::default();
                        self.home = true;
                        self.local_library = true;
                    }
                }
                self.characters.listed = false;
                self.characters.dialog = None;
                self.status = match details.shelf {
                    Shelf::Recent => "已保存角色资料",
                    Shelf::Archived => "已归档，可在项目库恢复",
                    Shelf::Trash => "已移入回收站，原文件仍保留",
                }
                .into();
            }
            Act::Replace => {
                self.local_library = false;
                self.choose_path(ctx, PathAction::Image);
            }
        }
        Ok(())
    }
}

fn peek(book: &mut Book, ui: &mut Ui, ws: &WorkspaceLayout, c: &Card, size: f32) {
    picture(book, ui, c.preview(ws), &c.name, size);
}
fn picture(book: &mut Book, ui: &mut Ui, path: Option<PathBuf>, label: &str, size: f32) {
    let (r, _) = ui.allocate_exact_size(Vec2::splat(size), Sense::hover());
    ui.painter().rect_filled(r, 9., theme::bg_canvas());
    if let Some(path) = path {
        if !book.thumbs.contains_key(&path)
            && ui.is_rect_visible(r)
            && let Ok(image) = inference::open_image(&path)
        {
            if book.thumbs.len() > 80 {
                book.thumbs.clear();
            }
            let texture = crate::load_texture(
                ui.ctx(),
                "role-cover",
                &image.thumbnail(156, 164).into_rgba8(),
            );
            book.thumbs.insert(path.clone(), texture);
        }
        if let Some(tex) = book.thumbs.get(&path) {
            let dim = tex.size_vec2();
            let wh = dim * (size / dim.max_elem());
            ui.painter().image(
                tex.id(),
                Rect::from_center_size(r.center(), wh),
                Rect::from_min_max(Pos2::ZERO, pos2(1., 1.)),
                Color32::WHITE,
            );
            return;
        }
    }
    ui.painter().text(
        r.center(),
        Align2::CENTER_CENTER,
        label.chars().next().unwrap_or('人'),
        FontId::proportional(size * 0.4),
        theme::accent_lavender(),
    );
}

pub(crate) fn home_shortcuts(s: &mut Studio, ui: &mut Ui) {
    if !s.characters.listed {
        s.characters.refresh();
    }
    let active = s.characters.active().map(|a| a.id.clone());
    let recent = s
        .characters
        .cards
        .iter()
        .filter(|c| c.shelf == Shelf::Recent && Some(&c.id) != active.as_ref())
        .take(3)
        .cloned()
        .collect::<Vec<_>>();
    if !recent.is_empty() {
        ui.add_space(8.);
        ui.label(
            RichText::new("最近使用")
                .color(theme::text_secondary())
                .size(12.),
        );
        let width = (ui.available_width() / 3.0 - 14.).min(180.);
        let mut open = None;
        ui.horizontal(|ui| {
            ui.add_space(
                ((ui.available_width() - (width + 8.) * recent.len() as f32) * 0.5).max(0.),
            );
            for c in recent {
                if ui
                    .add_sized([width, 30.], Button::new(&c.name).truncate())
                    .on_hover_text(c.name)
                    .clicked()
                {
                    open = Some(c.id)
                }
            }
        });
        if let Some(id) = open
            && let Err(e) = s.switch_role(ui.ctx(), &id)
        {
            s.error = Some(e.to_string())
        }
    }
}
pub(crate) fn library_rows(s: &mut Studio, ui: &mut Ui) {
    if !s.characters.listed {
        s.characters.refresh();
    }
    let book = &mut s.characters;
    ui.horizontal(|ui| {
        ui.heading("我的角色");
        if ui.add(theme::primary_button("新建角色")).clicked() {
            book.new_dialog()
        }
        ui.add(
            TextEdit::singleline(&mut book.query)
                .desired_width(215.)
                .hint_text("搜索角色名称或描述"),
        );
        if ui.button("刷新").clicked() {
            book.refresh()
        }
    });
    ui.horizontal_wrapped(|ui| {
        for (shelf, label) in [
            (Shelf::Recent, "全部角色"),
            (Shelf::Archived, "已归档"),
            (Shelf::Trash, "回收站"),
        ] {
            let n = book.cards.iter().filter(|c| c.shelf == shelf).count();
            ui.selectable_value(&mut book.shelf, shelf, format!("{label}   {n}"));
        }
    });
    for message in &book.issues {
        ui.colored_label(theme::status_warn(), message);
    }
    let q = book.query.trim().to_lowercase();
    let cards = book
        .cards
        .iter()
        .filter(|c| {
            c.shelf == book.shelf
                && (q.is_empty()
                    || c.name.to_lowercase().contains(&q)
                    || c.description.to_lowercase().contains(&q))
        })
        .cloned()
        .collect::<Vec<_>>();
    let mut action = None;
    if cards.is_empty() {
        ui.weak(if !q.is_empty() {
            "没有找到匹配的角色"
        } else if book.shelf == Shelf::Recent {
            "还没有角色，可以先创建一个空白角色。"
        } else {
            "这里暂时没有角色。"
        });
    }
    if let Ok(ws) = workspace() {
        for mut card in cards {
            let active = book.active().is_some_and(|c| c.id == card.id);
            ui.push_id(&card.id.clone(), |ui| {
                theme::card_frame().show(ui, |ui| {
                    ui.horizontal(|ui| {
                        peek(book, ui, &ws, &card, 60.);
                        ui.vertical(|ui| {
                            ui.add(
                                Label::new(
                                    RichText::new(if active {
                                        format!("{}   ·  当前", card.name)
                                    } else {
                                        card.name.clone()
                                    })
                                    .strong(),
                                )
                                .truncate(),
                            );
                            let label = if card.model.is_some() {
                                "已有模型".into()
                            } else if let Some(v) = card.versions.first() {
                                if v.layers > 0 {
                                    format!("{} 个部件", v.layers)
                                } else {
                                    "已导入原画".into()
                                }
                            } else {
                                "等待添加素材".into()
                            };
                            ui.add(
                                Label::new(
                                    RichText::new(format!("{label}   {}", card.description))
                                        .size(12.)
                                        .color(theme::text_secondary()),
                                )
                                .truncate(),
                            );
                            ui.horizontal_wrapped(|ui| {
                                if card.shelf == Shelf::Recent {
                                    if ui
                                        .button(if active { "继续创作" } else { "打开" })
                                        .clicked()
                                    {
                                        action = Some(Act::Switch(card.id.clone()));
                                    }
                                    if ui.button("编辑资料").clicked() {
                                        book.dialog = Some(Dialog {
                                            name: card.name.clone(),
                                            description: card.description.clone(),
                                            edit: Some(card.clone()),
                                            ..Default::default()
                                        });
                                    }
                                    if active
                                        && ui
                                            .button("更换原画")
                                            .on_hover_text(
                                                "保存当前版本后更换原画，原版本可从历史记录恢复",
                                            )
                                            .clicked()
                                    {
                                        action = Some(Act::Replace);
                                    }
                                    if ui.button("复制").clicked() {
                                        action = Some(Act::Copy(card.id.clone(), None))
                                    }
                                    if ui.button("归档").clicked() {
                                        card.shelf = Shelf::Archived;
                                        action = Some(Act::Update(Box::new(card.clone()), None));
                                    }
                                } else if ui.button("恢复").clicked() {
                                    card.shelf = Shelf::Recent;
                                    action = Some(Act::Update(Box::new(card.clone()), None));
                                }
                                if card.shelf != Shelf::Trash
                                    && ui
                                        .small_button("移入回收站")
                                        .on_hover_text("保留文件，可随时恢复")
                                        .clicked()
                                {
                                    card.shelf = Shelf::Trash;
                                    action = Some(Act::Update(Box::new(card.clone()), None));
                                }
                            });
                            if !card.versions.is_empty() && card.shelf == Shelf::Recent {
                                ui.collapsing(
                                    format!("保存历史  ·  {} 版", card.versions.len()),
                                    |ui| {
                                        for (i, ver) in card.versions.iter().enumerate() {
                                            ui.horizontal_wrapped(|ui| {
                                                ui.label(format!(
                                                    "第 {} 版   {}   ·   {} 个部件",
                                                    card.versions.len() - i,
                                                    ver.reason,
                                                    ver.layers
                                                ));
                                                if ui.small_button("恢复为副本").clicked() {
                                                    action = Some(Act::Copy(
                                                        card.id.clone(),
                                                        Some(ver.clone()),
                                                    ))
                                                }
                                            });
                                        }
                                    },
                                );
                            }
                        });
                    });
                });
            });
        }
    }
    if let Some(a) = action
        && let Err(e) = s.pick_action(ui.ctx(), a)
    {
        s.error = Some(e.to_string());
    }
    ui.separator();
}
fn art(book: &mut Book, ctx: &Context) {
    if book.new_art.is_some() {
        return;
    }
    if let (Ok(first), Ok(second)) = (
        image::load_from_memory(include_bytes!("../../assets/splash.jpg")),
        image::load_from_memory(include_bytes!(
            "../../../../docs/assets/demos/nona_input.png"
        )),
    ) {
        book.new_art = Some([
            crate::load_texture(
                ctx,
                "describe-character",
                &first.thumbnail(840, 500).into_rgba8(),
            ),
            crate::load_texture(ctx, "import-character", &second.into_rgba8()),
        ]);
    }
}
fn tile(ui: &mut Ui, images: &Option<[TextureHandle; 2]>, index: usize, w: f32, h: f32) -> bool {
    let (title, subtitle) = [
        ("创作角色", "通过文字描述创作人物形象"),
        ("导入图片", "使用电脑中已有的人物图片"),
        ("从素材库创建", "使用此前生成或保存的素材"),
        ("空白角色", "先创建角色，稍后添加素材"),
    ][index];
    let (r, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    let hover = resp.hovered() || resp.has_focus();
    let color = if hover {
        theme::accent_lavender()
    } else {
        theme::border_subtle()
    };
    ui.painter().rect(
        r,
        14.,
        if hover {
            theme::palette().bg_hover
        } else {
            theme::bg_card()
        },
        Stroke::new(if hover { 1.6_f32 } else { 1.0_f32 }, color),
        StrokeKind::Inside,
    );
    if index < 2 {
        let photo = Rect::from_min_max(r.min + vec2(8., 8.), r.max - vec2(8., 62.));
        if let Some(images) = images {
            let texture = &images[index];
            if index == 0 {
                let ratio = (photo.aspect_ratio() / texture.aspect_ratio()).min(1.);
                let uv = Rect::from_min_max(pos2(1. - ratio, 0.), pos2(1., 1.));
                Image::new(texture)
                    .uv(uv)
                    .corner_radius(9.)
                    .paint_at(ui, photo);
            } else {
                let p = ui.painter().with_clip_rect(ui.clip_rect().intersect(photo));
                p.rect_filled(photo, 10., Color32::from_rgb(232, 237, 248));
                let a = photo.center();
                let rad = photo.height() * 0.43;
                p.circle_filled(a, rad, Color32::from_rgb(249, 250, 255));
                for off in [-1., 1.] {
                    for up in [-1., 1.] {
                        let corner = a + vec2(off * rad * 1.12, up * rad * 0.83);
                        let line = Stroke::new(2.0_f32, Color32::from_rgb(138, 151, 180));
                        p.line_segment([corner, corner - vec2(off * 13., 0.)], line);
                        p.line_segment([corner, corner - vec2(0., up * 13.)], line);
                    }
                }
                let crop = 0.59;
                let len = photo.height() / crop;
                p.image(
                    texture.id(),
                    Rect::from_center_size(a, vec2(len * texture.aspect_ratio(), photo.height())),
                    Rect::from_min_max(pos2(0., 0.), pos2(1., crop)),
                    Color32::WHITE,
                );
            }
        }
    } else {
        let p = ui.painter();
        let a = r.min + vec2(16., 12.);
        let line = Stroke::new(1.7_f32, theme::accent_lavender());
        p.rect_stroke(
            Rect::from_min_size(a, vec2(19., 16.)),
            3.,
            line,
            StrokeKind::Inside,
        );
        if index == 2 {
            p.line_segment([a + vec2(2., 13.), a + vec2(8., 6.)], line);
            p.line_segment([a + vec2(8., 6.), a + vec2(17., 13.)], line);
            p.circle_filled(a + vec2(14., 4.), 1.8, theme::accent_lavender());
        } else {
            p.line_segment([a + vec2(5., 8.), a + vec2(14., 8.)], line);
            p.line_segment([a + vec2(9.5, 3.), a + vec2(9.5, 13.)], line);
        }
    }
    ui.painter().text(
        r.left_bottom() + vec2(15., -44.),
        Align2::LEFT_CENTER,
        title,
        FontId::proportional(17.),
        theme::text_primary(),
    );
    ui.painter().text(
        r.left_bottom() + vec2(15., -19.),
        Align2::LEFT_CENTER,
        subtitle,
        FontId::proportional(13.),
        theme::text_secondary(),
    );
    resp.on_hover_cursor(CursorIcon::PointingHand).clicked()
}
fn gather(book: &mut Book) -> Vec<(String, PathBuf)> {
    let mut items = vec![];
    if let Some(root) = crate::recent::settings_dir() {
        items.extend(crate::generation::Panel::saved_art(root.join("Art")));
    }
    if let Ok(ws) = workspace() {
        if !book.listed {
            book.refresh()
        }
        for c in book.cards.iter().filter(|c| c.shelf == Shelf::Recent) {
            if let Ok(Some(project)) = c.project_path(&ws)
                && let Some(base) = project.parent()
                && let Ok(path) = store::child(base, Path::new("source.png"))
            {
                items.push((format!("{} · 原画", c.name), path));
            }
            if let Ok(folder) = c.folder(&ws) {
                items.extend(crate::generation::Panel::saved_art(folder.join("Art")));
            }
        }
    }
    items
}
#[cfg(any(target_os = "windows", target_os = "macos"))]
fn file(model: bool) -> Option<PathBuf> {
    let picker = rfd::FileDialog::new();
    if model {
        picker
            .set_title("导入已有模型")
            .add_filter("model3.json", &["json"])
            .pick_file()
    } else {
        picker
            .set_title("选择人物图片")
            .add_filter("人物图片", &["png", "jpg", "jpeg", "webp", "svg"])
            .pick_file()
    }
}
#[cfg(not(any(target_os = "windows", target_os = "macos")))]
fn file(_: bool) -> Option<PathBuf> {
    None
}
pub(crate) fn draw_picker(s: &mut Studio, ctx: &Context) {
    let Some(mut state) = s.characters.dialog.take() else {
        return;
    };
    let screen = ctx.content_rect().size();
    let mut close = false;
    let mut action = None;
    let working = s.role_busy();
    let panel = Modal::new(Id::new("character.begin"))
        .frame(theme::modal_window_frame())
        .show(ctx, |ui| {
            ui.set_width((screen.x - 96.).clamp(480., 744.));
            ui.set_max_height((screen.y - 90.).max(306.));
            ScrollArea::vertical()
                .max_height((screen.y - 90.).max(306.))
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.label(
                            RichText::new(if state.edit.is_some() {
                                "编辑角色资料"
                            } else {
                                "新建角色"
                            })
                            .size(23.)
                            .strong(),
                        );
                        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                            if ui.button("关闭").clicked() {
                                close = true;
                            }
                        });
                    });
                    ui.add_space(4.);
                    ui.horizontal_wrapped(|ui| {
                        ui.label("角色名称");
                        ui.add(
                            TextEdit::singleline(&mut state.name)
                                .char_limit(64)
                                .desired_width(214.)
                                .hint_text("可稍后命名"),
                        );
                        if state.edit.is_none() {
                            ui.weak("选择你希望如何开始制作角色");
                        }
                    });
                    if !state.error.is_empty() {
                        ui.colored_label(theme::status_err(), &state.error);
                    }
                    if working {
                        ui.colored_label(
                            theme::status_warn(),
                            "请先完成或取消当前操作，再切换角色。",
                        );
                    }
                    ui.add_space(6.);
                    ui.add_enabled_ui(!working, |ui| {
                        if let Some(card) = &state.edit {
                            ui.label("角色描述");
                            ui.add(
                                TextEdit::multiline(&mut state.description)
                                    .char_limit(2000)
                                    .desired_rows(4)
                                    .desired_width(f32::INFINITY),
                            );
                            if ui.button("更换封面…").clicked()
                                && let Some(path) = file(false)
                            {
                                state.cover = Some(path)
                            }
                            if let Some(path) = &state.cover {
                                ui.weak(path.file_name().unwrap_or_default().to_string_lossy());
                            }
                            if ui.add(theme::primary_button("保存资料")).clicked() {
                                let mut card = card.clone();
                                card.name = state.name.clone();
                                card.description = state.description.clone();
                                action = Some(Act::Update(Box::new(card), state.cover.clone()));
                            }
                        } else if let Some(assets) = &state.assets {
                            let back = ui.link("返回创建方式").clicked();
                            if assets.is_empty() {
                                ui.label("暂无素材，请先创建或导入一张人物原画。");
                            }
                            for (title, path) in assets {
                                let label = if title.trim().is_empty() {
                                    "已存图片"
                                } else {
                                    title.as_str()
                                };
                                ui.push_id(path, |ui| {
                                    ui.horizontal(|ui| {
                                        picture(
                                            &mut s.characters,
                                            ui,
                                            Some(path.clone()),
                                            label,
                                            56.,
                                        );
                                        if ui
                                            .add(
                                                Button::new(label)
                                                    .min_size(vec2(ui.available_width(), 50.))
                                                    .truncate(),
                                            )
                                            .on_hover_text(label)
                                            .clicked()
                                        {
                                            if state.name.trim().is_empty() {
                                                state.name = safe_name(
                                                    &label
                                                        .trim_end_matches(" · 原画")
                                                        .chars()
                                                        .take(22)
                                                        .collect::<String>(),
                                                );
                                            }
                                            action =
                                                Some(Act::Create(Start::Picture(path.clone())));
                                        }
                                    })
                                });
                            }
                            if back {
                                state.assets = None;
                            }
                        } else {
                            art(&mut s.characters, ctx);
                            let w = (ui.available_width() - ui.spacing().item_spacing.x) * 0.5;
                            let h = (screen.y * 0.365).clamp(165., 277.);
                            ui.horizontal(|ui| {
                                if tile(ui, &s.characters.new_art, 0, w, h) {
                                    action = Some(Act::Create(Start::Describe))
                                }
                                if tile(ui, &s.characters.new_art, 1, w, h)
                                    && let Some(path) = file(false)
                                {
                                    action = Some(Act::Create(Start::Picture(path)))
                                }
                            });
                            ui.add_space(4.);
                            ui.horizontal(|ui| {
                                if tile(ui, &s.characters.new_art, 2, w, 92.) {
                                    state.assets = Some(gather(&mut s.characters));
                                }
                                if tile(ui, &s.characters.new_art, 3, w, 92.) {
                                    action = Some(Act::Create(Start::Blank))
                                }
                            });
                            ui.add_space(6.);
                            ui.horizontal_wrapped(|ui| {
                                if ui.link("从现有模型创建…").clicked()
                                    && let Some(path) = file(true)
                                {
                                    action = Some(Act::Create(Start::Model(path)))
                                }
                                ui.separator();
                                if ui.link("复制已有角色…").clicked() {
                                    s.characters.open_library();
                                    s.local_library = true;
                                    close = true;
                                }
                            });
                        }
                    });
                });
        });
    if let Some(act) = action {
        let result = match act {
            Act::Create(from) => {
                let label = if state.name.trim().is_empty() {
                    match &from {
                        Start::Picture(p) | Start::Model(p) => safe_name(
                            p.file_stem()
                                .unwrap_or_default()
                                .to_string_lossy()
                                .trim_end_matches(".model3"),
                        ),
                        _ => format!("新角色 {}", s.characters.cards.len() + 1),
                    }
                } else {
                    state.name.trim().into()
                };
                s.new_role(ctx, &label, &state.description, from)
            }
            other => s.pick_action(ctx, other),
        };
        match result {
            Ok(()) => close = true,
            Err(e) => state.error = e.to_string(),
        }
    }
    if !close && !panel.should_close() {
        s.characters.dialog = Some(state)
    }
}
