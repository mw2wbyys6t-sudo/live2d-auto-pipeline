use eframe::egui::*;
use crate::{Studio, Stage, PathAction, SettingsTab, theme,library_hub::LibraryTab};

fn logo(ui:&mut Ui,studio:&Studio,side:f32)->Response {
    let (r,res)=ui.allocate_exact_size(Vec2::splat(side),Sense::click());
    ui.painter().rect_filled(r,side*0.20,Color32::from_rgb(248,249,252));
    if let Some(tex)=&studio.mascot {
        ui.painter().image(tex.id(),r.shrink(side*0.06),Rect::from_min_max(Pos2::ZERO,pos2(1.,1.)),Color32::WHITE);
    }
    res
}

// Icons are drawn at the current display scale and do not depend on a symbol font.
fn tool(ui:&mut Ui,index:usize,label:&str,selected:bool)->bool{
    let (r,resp)=ui.allocate_exact_size(vec2(ui.available_width(),66.),Sense::click());
    let p=ui.painter();
    if selected||resp.hovered(){
        p.rect_filled(r,10.,if selected{theme::palette().bg_active}else{theme::palette().bg_hover});
    }
    let ink=if selected||resp.hovered(){theme::accent_lavender()}else{theme::text_secondary()};
    let c=pos2(r.center().x,r.top()+23.);
    let a=|x,y| c+vec2(x,y);
    let s=Stroke::new(1.7_f32,ink);
    let path=|pts:&[(f32,f32)]|{p.add(Shape::line(pts.iter().map(|&(x,y)|a(x,y)).collect(),s));};
    match index{
        0=>{
            path(&[(-11.,11.),(-8.,1.),(3.,-10.),(10.,-3.),(-1.,8.),(-11.,11.),(-4.,4.)]);
            path(&[(-1.,-6.),(6.,1.)]);
            path(&[(-11.,-8.),(-5.,-8.)]);path(&[(-8.,-11.),(-8.,-5.)]);
            p.circle_filled(a(-4.,4.),1.7,ink);
        },
        1=>{path(&[(-11.,9.),(-11.,-9.),(-3.,-9.),(0.,-6.),(11.,-6.),(11.,9.),(-11.,9.)]);path(&[(-11.,-2.),(11.,-2.)]);},
        2=>{path(&[(-10.,-1.),(-10.,-10.),(-4.,-6.),(4.,-6.),(10.,-10.),(10.,-1.),(11.,4.),(7.,9.),(0.,10.),(-7.,9.),(-11.,4.),(-10.,-1.)]);
            for dx in [-4.,4.]{p.circle_filled(a(dx,1.),1.5,ink);}path(&[(-2.,5.),(0.,6.),(2.,5.)]);},
        3=>{path(&[(-13.,0.),(-7.,-6.),(0.,-8.),(7.,-6.),(13.,0.),(7.,6.),(0.,8.),(-7.,6.),(-13.,0.)]);p.circle_stroke(c,4.,s);},
        _=>{p.circle_stroke(c,8.5,s);p.circle_stroke(c,3.,s);for j in 0..8{let v=Vec2::angled(j as f32*std::f32::consts::FRAC_PI_4);p.line_segment([c+v*8.,c+v*12.],Stroke::new(3.0_f32,ink));}}
    }
    p.text(pos2(c.x,r.bottom()-15.),Align2::CENTER_CENTER,label,FontId::proportional(11.5),ink);
    resp.on_hover_text(label).clicked()
}
pub(crate) fn enter(st:&mut Studio){
    st.home=false;st.local_library=false;st.stage=st.atelier.previous.unwrap_or(Stage::Create);
    if st.segmentation.is_none() && st.image.is_none(){
        st.stage=Stage::Create;st.show_generator=true;
        st.settings.show_right_panel=true;
        st.settings.show_left_panel=true;
    }
}
pub fn rail(st:&mut Studio,ctx:&Context){
    let lang = st.settings.lang;
    SidePanel::left("spaces").resizable(false).exact_width(83.)
    .frame(Frame::new().fill(theme::top_bar_bg()).inner_margin(Margin::symmetric(6,10)))
    .show(ctx,|ui|{
        ui.vertical_centered(|ui|{
            if logo(ui,st,48.).on_hover_text(lang.pick3("返回待机，保留当前项目","Back to home (keeps project)","ホームへ戻る（進行状況は保持）")).clicked(){st.home=true;}
        });
        ui.add_space(20.);
        if tool(ui,0,lang.pick3("创想工作区","Atelier","制作スタジオ"),!st.home&&!matches!(st.stage,Stage::Pet|Stage::Preview)&&!st.local_library){enter(st);}
        if tool(ui,1,lang.pick3("项目库","Library","ライブラリ"),st.local_library||st.library_hub.open){st.local_library=!st.local_library;}
        if tool(ui,2,lang.pick3("桌宠创作区","Pet","デスクトップ"),!st.home&&st.stage==Stage::Pet){st.home=false;st.stage=Stage::Pet;}
        if tool(ui,3,lang.pick3("预览","Preview","プレビュー"),!st.home&&st.stage==Stage::Preview){st.home=false;st.stage=Stage::Preview;}
        ui.with_layout(Layout::bottom_up(Align::Center),|ui|{
            if tool(ui,4,lang.pick3("设置","Settings","設定"),st.compliance_open){st.settings_tab=SettingsTab::Engine;st.compliance_open=!st.compliance_open;}
        });
    });
}
pub fn draw(st:&mut Studio,ctx:&Context,_busy:bool){
    let lang = st.settings.lang;
    CentralPanel::default().frame(Frame::new().fill(theme::bg_canvas())).show(ctx,|ui|{
        let r=ui.max_rect();
        theme::draw_atelier_stage_bg(ui.painter(),r,true);
        let ready=st.image.is_some()||st.segmentation.is_some();
        ui.vertical_centered(|ui|{
            ui.add_space((r.height()*0.47-148.).max(12.));
            if logo(ui,st,108.).clicked(){enter(st)}
            ui.add_space(20.);
            ui.label(RichText::new("Pygmalion Studio").size(31.).strong());
            ui.add_space(6.);
            let sub = if ready {
                format!("{}   ·   {}", st.active_character_name(), lang.pick3("已保留当前进度","Progress saved","進行状況を保持中"))
            } else {
                lang.pick3("从一张图开始，创造你的角色","Start from one image, create your character","1枚のイラストからキャラクターを作ろう").into()
            };
            ui.label(RichText::new(sub).color(theme::text_secondary()).size(15.));
            ui.add_space(28.);
            ui.horizontal(|ui| {
                let total_w = 366.0;
                ui.add_space(((ui.available_width() - total_w) * 0.5).max(0.0));
                if ui.add(theme::primary_button(lang.pick3("＋ 新建角色","＋ New Character","＋ 新規キャラクター")).min_size(vec2(174., 44.))).clicked() {
                    st.characters.open_new_dialog(crate::character_store::CreationSource::Prompt);
                }
                ui.add_space(12.);
                let cont = if ready {
                    lang.pick3("继续创作","Continue","制作を続ける")
                } else {
                    lang.pick3("进入创想工作区","Open Atelier","スタジオを開く")
                };
                if ui.add(theme::outline_btn(cont, true).min_size(vec2(174., 44.))).clicked() {
                    enter(st);
                }
            });
            ui.add_space(12.);
            let lib_label = match lang {
                crate::i18n::Lang::Zh => format!("角色与项目库（{} 个角色）", st.characters.characters.len()),
                crate::i18n::Lang::En => format!("Character Library ({} characters)", st.characters.characters.len()),
                crate::i18n::Lang::Ja => format!("キャラクターライブラリ（{} 件）", st.characters.characters.len()),
            };
            ui.horizontal(|ui| {
                ui.add_space(((ui.available_width() - 260.0) * 0.5).max(0.0));
                if ui.link(lib_label).clicked() {
                    st.local_library = true;
                }
                if !ready && let Some(path) = st.recovery.path.clone() {
                    ui.separator();
                    if ui.link(lang.pick3("恢复上次草稿","Restore Draft","下書きを復元")).clicked() {
                        st.apply_path(ctx, PathAction::OpenProject, path);
                    }
                }
            });
        });
    });
}

pub fn new_character_dialog(st: &mut Studio, ctx: &Context, busy: bool) {
    if !st.characters.new_dialog_open {
        return;
    }
    let lang = st.settings.lang;
    theme::draw_modal_scrim(ctx);
    let mut keep = true;
    let mut confirm = false;
    Window::new(lang.pick3("新建角色","New Character","新規キャラクター"))
        .id(Id::new("new_character_dialog"))
        .open(&mut keep)
        .anchor(Align2::CENTER_CENTER, Vec2::ZERO)
        .collapsible(false)
        .resizable(false)
        .default_width(480.0)
        .frame(theme::modal_window_frame())
        .show(ctx, |ui| {
            ui.label(
                RichText::new(lang.pick3(
                    "为新角色建立独立工程目录，素材、图层、绑定、语音与桌宠配置彼此完全隔离。",
                    "Creates an isolated project folder for this character's images, layers, rig, voice, and pet settings.",
                    "キャラクター専用のフォルダを作成し、画像・レイヤー・リグ・音声・ペット設定を完全に分離して保存します。",
                ))
                    .size(11.5)
                    .color(theme::text_secondary()),
            );
            ui.add_space(8.0);
            ui.label(RichText::new(lang.pick3("角色名称","Character Name","キャラクター名")).strong().size(12.0));
            ui.add(
                TextEdit::singleline(&mut st.characters.new_name)
                    .desired_width(ui.available_width())
                    .hint_text(lang.pick3("例如：星野、白露、水彩少女…","e.g. Hoshino, Sora, Luna…","例：星野、白露、ルナ…"))
                    .char_limit(48),
            );
            ui.add_space(8.0);
            ui.label(RichText::new(lang.pick3("创建方式","Creation Mode","作成方法")).strong().size(12.0));
            ui.horizontal_wrapped(|ui| {
                for src in crate::character_store::CreationSource::ALL {
                    let selected = st.characters.new_source == src;
                    if theme::segmented_tab(ui, selected, src.label_lang(lang)).clicked() {
                        st.characters.new_source = src;
                    }
                }
            });
            ui.add_space(8.0);
            match st.characters.new_source {
                crate::character_store::CreationSource::Prompt => {
                    ui.label(RichText::new(lang.pick3("角色外观与设定（可选）","Appearance & Concept (optional)","外見・設定（任意）")).strong().size(12.0));
                    ui.add(
                        TextEdit::multiline(&mut st.characters.new_desc)
                            .desired_rows(3)
                            .desired_width(ui.available_width())
                            .hint_text(lang.pick3(
                                "描述发色、瞳色、服装、画风，创建后可直接用于生成角色图片…",
                                "Describe hair, eyes, outfit, and style to generate portrait art…",
                                "髪色・瞳・衣装・絵柄を入力すると、そのまま立ち絵生成に使えます…",
                            )),
                    );
                }
                crate::character_store::CreationSource::Duplicate => {
                    ui.label(RichText::new(lang.pick3("选择要复制的原角色","Source Character","複製元のキャラクター")).strong().size(12.0));
                    if st.characters.characters.is_empty() {
                        ui.colored_label(theme::status_warn(), lang.pick3(
                            "当前还没有可复制的本地角色，将改为创建空白角色。",
                            "No local characters yet; a blank character will be created.",
                            "複製できるローカルキャラクターがありません。空白で作成します。",
                        ));
                    } else {
                        let cur_label = st
                            .characters
                            .duplicate_from_id
                            .as_deref()
                            .and_then(|id| st.characters.characters.iter().find(|c| c.id == id))
                            .map(|c| c.name.as_str())
                            .unwrap_or(lang.pick3("请选择角色","Select character","キャラクターを選択"));
                        ComboBox::from_id_salt("dup-char-picker")
                            .width(ui.available_width())
                            .selected_text(cur_label)
                            .show_ui(ui, |ui| {
                                for rec in &st.characters.characters {
                                    ui.selectable_value(
                                        &mut st.characters.duplicate_from_id,
                                        Some(rec.id.clone()),
                                        format!("{} ({} {})", rec.name, rec.layer_count, lang.pick3("层","L","層")),
                                    );
                                }
                            });
                    }
                }
                _ => {
                    ui.label(
                        RichText::new(lang.pick3("角色说明（可选）","Notes (optional)","メモ（任意）"))
                            .size(11.5)
                            .color(theme::text_secondary()),
                    );
                    ui.add(
                        TextEdit::singleline(&mut st.characters.new_desc)
                            .desired_width(ui.available_width())
                            .hint_text(lang.pick3("备注角色风格或用途…","Style or usage notes…","スタイルや用途のメモ…"))
                            .char_limit(160),
                    );
                }
            }
            ui.add_space(12.0);
            ui.horizontal(|ui| {
                if ui
                    .add_enabled(
                        !busy,
                        theme::primary_btn(lang.pick3("确认创建角色","Create Character","作成する"), !busy).min_size(vec2(148.0, 34.0)),
                    )
                    .clicked()
                {
                    confirm = true;
                }
                if ui.button(lang.pick3("取消","Cancel","キャンセル")).clicked() {
                    st.characters.new_dialog_open = false;
                }
            });
        });
    if !keep {
        st.characters.new_dialog_open = false;
    }
    if confirm {
        let name = st.characters.new_name.clone();
        let desc = st.characters.new_desc.clone();
        let src = st.characters.new_source;
        let dup = st.characters.duplicate_from_id.clone();
        st.create_new_character(ctx, &name, &desc, src, dup);
    }
}

#[derive(Clone, Default)]
struct CharThumbCache {
    textures: std::collections::HashMap<String, Option<TextureHandle>>,
}

fn load_char_thumb(ctx: &Context, st: &Studio, id: &str) -> Option<TextureHandle> {
    let cache_id = Id::new("char_thumb_cache");
    if let Some(cached) = ctx.data(|d| {
        d.get_temp::<CharThumbCache>(cache_id)
            .and_then(|c| c.textures.get(id).cloned())
    }) {
        return cached;
    }
    let tex = st.characters.thumbnail_path(id).and_then(|path| {
        let img = image::open(&path).ok()?;
        let thumb = img.thumbnail(144, 144).to_rgba8();
        let size = [thumb.width() as usize, thumb.height() as usize];
        let color = ColorImage::from_rgba_unmultiplied(size, thumb.as_raw());
        Some(ctx.load_texture(format!("char_thumb_{id}"), color, TextureOptions::LINEAR))
    });
    ctx.data_mut(|d| {
        let mut cache = d.get_temp::<CharThumbCache>(cache_id).unwrap_or_default();
        cache.textures.insert(id.to_owned(), tex.clone());
        d.insert_temp(cache_id, cache);
    });
    tex
}

pub fn library(st:&mut Studio,ctx:&Context,busy:bool){
    if !st.local_library{return;}
    let lang = st.settings.lang;
    let mut keep=true;
    let mut close=false;
    let mut switch_id: Option<String> = None;
    let mut duplicate_id: Option<String> = None;
    let mut delete_id: Option<String> = None;
    let mut archive_id: Option<String> = None;
    let mut commit_rename: Option<(String, String)> = None;

    let total_chars = st.characters.characters.len();
    let active_chars = st.characters.characters.iter().filter(|c| !c.archived).count();
    let rigged_chars = st.characters.characters.iter().filter(|c| c.has_model).count();

    Window::new(lang.pick3("角色与项目库","Character & Project Library","キャラクター・プロジェクトライブラリ"))
    .id(Id::new("local_library")).open(&mut keep).anchor(Align2::CENTER_CENTER,Vec2::ZERO)
    .collapsible(false).default_width(760.).max_height(620.).vscroll(true)
    .frame(theme::modal_window_frame())
    .show(ctx,|ui|{
        ui.horizontal(|ui| {
            let summary = match lang {
                crate::i18n::Lang::Zh => format!("本地角色 {total_chars}（活跃 {active_chars} · 已建模型 {rigged_chars}）"),
                crate::i18n::Lang::En => format!("Local Characters: {total_chars} ({active_chars} active · {rigged_chars} rigged)"),
                crate::i18n::Lang::Ja => format!("ローカル {total_chars} 件（有効 {active_chars} · モデル済 {rigged_chars}）"),
            };
            ui.strong(RichText::new(summary).size(13.5));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui.add_enabled(!busy, theme::primary_btn(lang.pick3("＋ 新建角色","＋ New Character","＋ 新規作成"), !busy)).clicked() {
                    st.characters.open_new_dialog(crate::character_store::CreationSource::Prompt);
                    close = true;
                }
                ui.checkbox(&mut st.characters.show_archived, lang.pick3("显示已归档","Show archived","アーカイブ表示"));
            });
        });
        ui.add_space(4.0);
        ui.add(
            TextEdit::singleline(&mut st.characters.search)
                .desired_width(ui.available_width())
                .hint_text(lang.pick3("按角色名称或描述搜索…","Search by name or description…","名前や説明で検索…")),
        );
        ui.add_space(8.0);
        let q = st.characters.search.trim().to_lowercase();
        let active_id = st.characters.active_id.clone();
        let list = st.characters.characters.clone();
        let filtered: Vec<_> = list
            .into_iter()
            .filter(|rec| (!rec.archived || st.characters.show_archived)
                && (q.is_empty()
                    || rec.name.to_lowercase().contains(&q)
                    || rec.description.to_lowercase().contains(&q)))
            .collect();

        if filtered.is_empty() {
            theme::card_frame().show(ui, |ui| {
                ui.vertical_centered(|ui| {
                    ui.add_space(12.0);
                    ui.weak(lang.pick3(
                        "暂无匹配的角色记录。点击右上角「＋ 新建角色」即可创建独立工程。",
                        "No characters found. Click '+ New Character' to start an isolated project.",
                        "該当するキャラクターがありません。右上の「＋ 新規作成」から作成できます。",
                    ));
                    ui.add_space(12.0);
                });
            });
        } else {
            let cols = if ui.available_width() >= 660.0 { 2 } else { 1 };
            let card_gap = 10.0;
            let card_w = ((ui.available_width() - card_gap * (cols as f32 - 1.0)) / cols as f32).max(260.0);
            for chunk in filtered.chunks(cols) {
                ui.horizontal_top(|ui| {
                    for (ci, rec) in chunk.iter().enumerate() {
                        if ci > 0 {
                            ui.add_space(card_gap);
                        }
                        let is_active = active_id.as_deref() == Some(rec.id.as_str());
                        let thumb = load_char_thumb(ctx, st, &rec.id);
                        ui.allocate_ui(vec2(card_w, 126.0), |ui| {
                            let mut frame = theme::card_frame();
                            if is_active {
                                frame = frame.stroke(Stroke::new(1.5_f32, theme::accent_lavender()));
                            }
                            frame.show(ui, |ui| {
                                ui.set_min_width(card_w - 20.0);
                                ui.horizontal_top(|ui| {
                                    // Thumbnail or monogram avatar
                                    let (tr, _) = ui.allocate_exact_size(Vec2::splat(72.0), Sense::hover());
                                    ui.painter().rect_filled(tr, 8.0, theme::bg_elevated());
                                    if let Some(tex) = &thumb {
                                        ui.painter().image(
                                            tex.id(),
                                            tr.shrink(2.0),
                                            Rect::from_min_max(Pos2::ZERO, pos2(1.0, 1.0)),
                                            Color32::WHITE,
                                        );
                                    } else {
                                        let ch = rec.name.chars().next().unwrap_or('★').to_string();
                                        ui.painter().text(
                                            tr.center(),
                                            Align2::CENTER_CENTER,
                                            ch,
                                            FontId::proportional(28.0),
                                            theme::accent_lavender(),
                                        );
                                    }
                                    ui.add_space(8.0);
                                    ui.vertical(|ui| {
                                        if st.characters.renaming_id.as_deref() == Some(rec.id.as_str()) {
                                            ui.horizontal(|ui| {
                                                ui.add(TextEdit::singleline(&mut st.characters.rename_buf).desired_width(120.0));
                                                if ui.small_button(lang.pick3("保存","Save","保存")).clicked() {
                                                    commit_rename = Some((rec.id.clone(), st.characters.rename_buf.clone()));
                                                }
                                                if ui.small_button(lang.pick3("取消","Cancel","取消")).clicked() {
                                                    st.characters.renaming_id = None;
                                                }
                                            });
                                        } else {
                                            ui.horizontal_wrapped(|ui| {
                                                ui.strong(RichText::new(&rec.name).size(13.5));
                                                if is_active {
                                                    theme::badge(ui, lang.pick3("当前","Active","現在"), theme::status_ok(), theme::status_ok_bg());
                                                }
                                                if rec.archived {
                                                    theme::badge(ui, lang.pick3("已归档","Archived","アーカイブ"), theme::text_muted(), theme::bg_elevated());
                                                }
                                            });
                                        }
                                        ui.weak(format!(
                                            "{} · {} {}{}",
                                            rec.creation_source.label_lang(lang),
                                            rec.layer_count,
                                            lang.pick3("层","L","層"),
                                            if rec.has_model {
                                                lang.pick3(" · 已建模型"," · Rigged"," · モデル済")
                                            } else {
                                                ""
                                            }
                                        ));
                                        if !rec.description.is_empty() {
                                            let snippet: String = rec.description.chars().take(36).collect();
                                            ui.label(RichText::new(snippet).size(10.5).color(theme::text_muted()));
                                        }
                                        ui.add_space(4.0);
                                        ui.horizontal_wrapped(|ui| {
                                            if !is_active && ui.add_enabled(!busy, theme::outline_btn(lang.pick3("打开","Open","開く"), !busy).small()).clicked() {
                                                switch_id = Some(rec.id.clone());
                                            }
                                            if ui.add_enabled(!busy, Button::new(lang.pick3("重命名","Rename","改名")).small()).clicked() {
                                                st.characters.renaming_id = Some(rec.id.clone());
                                                st.characters.rename_buf = rec.name.clone();
                                            }
                                            if ui.add_enabled(!busy, Button::new(lang.pick3("复制","Copy","複製")).small()).clicked() {
                                                duplicate_id = Some(rec.id.clone());
                                            }
                                            let arch_lbl = if rec.archived {
                                                lang.pick3("恢复","Restore","復元")
                                            } else {
                                                lang.pick3("归档","Archive","保管")
                                            };
                                            if ui.add_enabled(!busy, Button::new(arch_lbl).small()).clicked() {
                                                archive_id = Some(rec.id.clone());
                                            }
                                            if ui.add_enabled(!busy, Button::new(lang.pick3("删除","Delete","削除")).small()).clicked() {
                                                delete_id = Some(rec.id.clone());
                                            }
                                        });
                                    });
                                });
                            });
                        });
                    }
                });
                ui.add_space(6.0);
            }
        }
        ui.separator();
        if st.segmentation.is_some() || st.image.is_some(){
            ui.strong(format!("{}   ·   {}", lang.pick3("当前画布","Active Canvas","現在のキャンバス"), st.active_character_name()));
            ui.horizontal_wrapped(|ui| {
                for (lbl,stage) in [
                    (lang.pick3("继续创作","Continue","続ける"),Stage::Create),
                    (lang.pick3("调整桌宠","Pet","ペット"),Stage::Pet),
                    (lang.pick3("预览角色","Preview","プレビュー"),Stage::Preview),
                ]{
                    if ui.button(lbl).clicked(){if stage==Stage::Create{enter(st);}else{st.home=false;st.stage=stage;} close=true;}
                }
                if ui.add_enabled(!busy,Button::new(lang.pick3("保存到角色库","Save Snapshot","ライブラリ保存"))).clicked(){st.persist_active_character();st.status=lang.pick3("已保存当前角色快照","Character snapshot saved","スナップショットを保存しました").into();}
                if ui.add_enabled(!busy,Button::new(lang.pick3("另存项目","Save As…","別名保存…"))).clicked(){st.choose_path(ctx,PathAction::SaveProject);close=true;}
            });
            ui.separator();
        }
        ui.horizontal(|ui|{
            ui.strong(lang.pick3("最近使用","Recent","最近使った項目"));
            if ui.add_enabled(!busy,Button::new(lang.pick3("打开本地项目…","Open Local Project…","ローカルを開く…"))).clicked(){st.choose_path(ctx,PathAction::OpenProject);close=true;}
        });
        if let Some(path)=st.recovery.path.clone(){
            if ui.add_enabled(!busy,Button::new(lang.pick3("打开最近的自动保存副本","Open Autosave Copy","自動保存を開く"))).on_hover_text(path.display().to_string()).clicked(){st.apply_path(ctx,PathAction::OpenProject,path);close=true;}
        }
        if st.recent.is_empty(){ui.weak(lang.pick3("打开图片或保存项目后，可以在这里找到它。","Opened images and saved projects appear here.","開いた画像や保存済みプロジェクトが表示されます。"));}
        for item in st.recent.clone(){
            let name=item.path.file_name().unwrap_or_default().to_string_lossy();
            let name=if name.eq_ignore_ascii_case("project.json"){item.path.parent().and_then(|p|p.file_name()).map_or(name.clone(),|x|x.to_string_lossy())}else{name};
            let exists=item.path.exists();
            let title=if exists{name.into_owned()}else{format!("{name}    ·    {}", lang.pick3("文件已移动","Moved","移動済"))};
            if ui.add_enabled(!busy&&exists,Button::new(title).min_size(vec2(ui.available_width(),30.))).on_hover_text(item.path.display().to_string()).clicked(){
                st.home=false;st.apply_path(ctx,item.action,item.path);close=true;break;
            }
        }
        ui.separator();
        ui.horizontal_wrapped(|ui|{
            for (name,tab) in [
                (lang.pick3("作品","Works","作品"),LibraryTab::Works),
                (lang.pick3("角色档案","Profiles","設定"),LibraryTab::Characters),
                (lang.pick3("已存项目","Projects","案件"),LibraryTab::Projects),
                (lang.pick3("回收站","Trash","ゴミ箱"),LibraryTab::Trash),
            ]{
                if ui.button(name).clicked(){st.library_hub.open_tab(tab,ctx,st.compatibility.port());close=true;}
            }
        });
    });

    if let Some((id, new_name)) = commit_rename {
        match st.characters.rename(&id, &new_name) {
            Ok(()) => {
                st.characters.renaming_id = None;
                st.status = format!("{}：{new_name}", lang.pick3("已重命名角色为","Renamed character to","キャラクター名を変更しました"));
            }
            Err(err) => st.error = Some(err),
        }
    }
    if let Some(id) = archive_id {
        if let Err(err) = st.characters.toggle_archive(&id) {
            st.error = Some(err);
        }
    }
    if let Some(id) = duplicate_id {
        match st.characters.duplicate_character(&id, None) {
            Ok(rec) => st.status = format!("{}：{}", lang.pick3("已复制角色","Duplicated character","複製しました"), rec.name),
            Err(err) => st.error = Some(err),
        }
    }
    if let Some(id) = delete_id {
        if let Err(err) = st.characters.delete(&id) {
            st.error = Some(err);
        } else {
            ctx.data_mut(|d| {
                if let Some(mut cache) = d.get_temp::<CharThumbCache>(Id::new("char_thumb_cache")) {
                    cache.textures.remove(&id);
                    d.insert_temp(Id::new("char_thumb_cache"), cache);
                }
            });
            st.status = lang.pick3("已安全删除所选角色（其他角色未受影响）","Character deleted safely (others untouched)","選択したキャラクターを削除しました").into();
        }
    }
    if let Some(id) = switch_id {
        st.switch_to_character(ctx, &id);
        close = true;
    }
    st.local_library=keep&&!close;
}

pub fn preview(st:&mut Studio,ctx:&Context){
    let lang = st.settings.lang;
    CentralPanel::default().show(ctx,|ui|{
        ui.horizontal_wrapped(|ui|{
            ui.strong(lang.pick3("预览","Preview","プレビュー"));
            if st.segmentation.is_some(){
                ui.label(st.active_character_name());
                ui.checkbox(&mut st.live_preview.auto_showcase,lang.pick3("自动演示","Auto Showcase","自動デモ"));
                if ui.selectable_label(st.atelier.preview_face,lang.pick3("面部特写","Face Close-up","顔アップ")).clicked(){st.atelier.preview_face=!st.atelier.preview_face;st.atelier.preview_zoom=1.;st.atelier.preview_pan=Vec2::ZERO;}
                if st.original_preview.is_some(){ui.toggle_value(&mut st.atelier.compare,lang.pick3("对照原图","Compare","比較"));}
                if st.motion.has_document() && ui.button(if st.motion.is_playing(){lang.pick3("暂停动作","Pause","一時停止")}else{lang.pick3("播放动作","Play","再生")}).clicked(){st.motion.toggle_play();}
                if ui.button(lang.pick3("调整桌宠","Pet","ペット")).clicked(){st.stage=Stage::Pet;}
                if ui.button(if st.floating_pet.open{lang.pick3("收起桌宠","Hide Pet","非表示")}else{lang.pick3("放到桌面","Launch Pet","デスクトップ配置")}).clicked(){st.toggle_floating_desktop_pet(ctx);}
            }
            if ui.button(lang.pick3("项目库","Library","ライブラリ")).clicked(){st.local_library=true;}
        });
        ui.horizontal_wrapped(|ui|{
            crate::atelier::backdrop_menu(st,ui);
            if ui.small_button(lang.pick3("适应","Fit","全体表示")).clicked(){st.atelier.preview_pan=Vec2::ZERO;st.atelier.preview_zoom=1.;st.atelier.preview_face=false;}
            ui.weak(lang.pick3("滚轮缩放    拖动平移    双击复位    F11 全屏","Scroll zoom · Drag pan · Double-click reset · F11 fullscreen","ホイール拡大 · ドラッグ移動 · ダブルクリック初期化 · F11 全画面"));
        });
        let r=ui.available_rect_before_wrap();
        let painter=ui.painter_at(r);
        crate::atelier::background(&painter,r,st.settings.atelier.backdrop);
        if st.segmentation.is_some()||st.original_preview.is_some(){
            let resp=ui.interact(r,ui.id().with("pan"),Sense::click_and_drag());
            let a=&mut st.atelier;
            a.preview_zoom=if a.preview_zoom>0.{a.preview_zoom}else{1.};
            crate::atelier::navigate(ctx,&resp,&mut a.preview_pan,&mut a.preview_zoom,true);
            let view=r.shrink(8.);
            if let Some(doc)=&st.segmentation{
                st.live_preview.sync_segmentation(ctx,doc);
                st.live_preview.tick(ctx,st.motion.is_playing());
                let fit=if a.preview_face{st.live_preview.portrait_rect(view)}else{view};
                let posed=Rect::from_center_size(view.center()+a.preview_pan+(fit.center()-view.center())*a.preview_zoom,fit.size()*a.preview_zoom);
                st.live_preview.paint(&painter,posed,1.,false,false);
                if a.compare&&let Some(tex)=&st.original_preview{
                    crate::atelier::compare(ui,r,st.live_preview.framed(posed,1.),tex,&mut a.divider,true);
                }
            }else if let Some(tex)=&st.original_preview{
                let frame=crate::atelier::fit(view,tex.size_vec2(),a.source_box,a.preview_zoom,a.preview_pan);
                painter.image(tex.id(),frame,Rect::from_min_max(Pos2::ZERO,pos2(1.,1.)),Color32::WHITE);
            }
        }else{
            ui.vertical_centered(|ui|{ui.add_space(r.height()*0.4);ui.heading("还没有可预览的角色");if ui.button("进入创想工作区").clicked(){enter(st);}});
        }
    });
}
