use eframe::egui::{self, Color32, CornerRadius, Margin, RichText, Stroke};

use crate::{
    PathAction, SettingsTab, Stage, Studio, compliance, desktop_probe::EnvProbe, paint, theme,
};

pub fn draw_top_bar(studio:&mut Studio,ctx:&egui::Context,busy:bool){
 let lang=studio.settings.lang;
 let mut run=false;
 egui::TopBottomPanel::top("main_menu").frame(egui::Frame::new().fill(theme::top_bar_bg()).inner_margin(Margin::symmetric(12,6))).show(ctx,|ui|{
  ui.horizontal(|ui|{
   ui.label(RichText::new("Pygmalion Studio").strong().size(15.));
   ui.separator();
   ui.menu_button(lang.pick3("文件","File","ファイル"),|ui|{
     if ui.button(lang.pick3("新建角色   Ctrl+N","New Character   Ctrl+N","新規キャラ   Ctrl+N")).clicked(){studio.characters.open_new_dialog(crate::character_store::CreationSource::Prompt);ui.close();}
     if ui.button(lang.pick3("进入创想工作区","Open Atelier","制作スタジオを開く")).clicked(){crate::ui_home::enter(studio);ui.close();}
     if ui.button(lang.pick3("角色与项目库","Character Library","キャラ・ライブラリ")).clicked(){studio.local_library=true;ui.close();}
     if ui.button(lang.pick3("返回待机","Back to Home","ホームへ戻る")).clicked(){studio.home=true;ui.close();}
     ui.separator();
     ui.add_enabled_ui(!studio.home,|ui|{
                                 for &(zh, en, ja, action) in &[
                                ("打开本地项目", "Open Project", "プロジェクトを開く", PathAction::OpenProject),
                                ("添加图片 (Ctrl+O)", "Add Image (Ctrl+O)", "画像を追加 (Ctrl+O)", PathAction::Image),
                                ("导入 PSD", "Import PSD", "PSD を読込", PathAction::ImportPsd),
                                ("导入分组 PSD", "Import Grouped PSD", "グループ PSD 読込", PathAction::ImportComplexPsd),
                                ("导入图层目录", "Import Layer Folder", "レイヤーフォルダ読込", PathAction::ImportPng),
                                ("打开已保存图层", "Reopen Layers", "保存済みレイヤーを開く", PathAction::Reopen),
                                ("导入外部模型包", "Import Model Pack", "外部モデル読込", PathAction::ImportModelPack),
                                ("另存项目快照 (Ctrl+S)", "Save Snapshot (Ctrl+S)", "スナップショット保存 (Ctrl+S)", PathAction::SaveProject),
                            ] {
                                let enabled = !busy
                                    && (!matches!(action, PathAction::SaveProject)
                                        || studio.image.is_some()
                                        || studio.segmentation.is_some());
                                if ui
                                    .add_enabled(enabled, egui::Button::new(lang.pick3(zh, en, ja)))
                                    .clicked()
                                {
                                    ui.close();
                                    studio.home = false;
                                    studio.choose_path(ctx, action);
                                }
                            }
     if ui.add_enabled(!busy,egui::Button::new(lang.pick3("输出模型…   Ctrl+E","Export Model…   Ctrl+E","モデル書き出し…   Ctrl+E"))).clicked(){studio.export_open=true;ui.close();}
     });
   });
   ui.menu_button(lang.pick3("编辑","Edit","編集"),|ui|{
    if ui.add_enabled(!studio.home&&!busy&&studio.can_undo_active().0,egui::Button::new(lang.pick3("撤销    Ctrl+Z","Undo    Ctrl+Z","元に戻す    Ctrl+Z"))).clicked(){studio.perform_undo();ui.close();}
    if ui.add_enabled(!studio.home&&!busy&&studio.can_redo_active().0,egui::Button::new(lang.pick3("重做    Ctrl+Y","Redo    Ctrl+Y","やり直し    Ctrl+Y"))).clicked(){studio.perform_redo();ui.close();}
    if ui.button(lang.pick3("快捷命令   Ctrl+K","Command Palette   Ctrl+K","コマンド   Ctrl+K")).clicked(){studio.command_palette.open();ui.close();}
   });
   ui.menu_button(lang.pick3("查看","View","表示"),|ui|{
     let mut changed=ui.checkbox(&mut studio.settings.show_left_panel,lang.pick3("左侧工具","Left Panel","左パネル")).changed();
     changed|=ui.checkbox(&mut studio.settings.show_right_panel,lang.pick3("右侧工具","Right Panel","右パネル")).changed();
     changed|=ui.checkbox(&mut studio.settings.expert_mode,lang.pick3("显示更多选项","Advanced Options","詳細オプション")).changed();
     changed|=ui.checkbox(&mut studio.settings.show_log_drawer,lang.pick3("查看日志","Log Drawer","ログ表示")).changed();
     if ui.button(lang.pick3("恢复默认布局","Reset Layout","レイアウト初期化")).on_hover_text(lang.pick3("重置所有左右栏宽度并保护中央画布空间","Reset sidebar widths and protect canvas","サイドバー幅を初期化")).clicked(){
        theme::reset_panel_layout(ctx);
        studio.settings.show_left_panel=true;
        studio.settings.show_right_panel=true;
        changed=true;
        ui.close();
     }
     if ui.button(if theme::is_dark(){lang.pick3("切换浅色","Light Theme","ライトテーマ")}else{lang.pick3("切换深色","Dark Theme","ダークテーマ")}).clicked(){studio.settings.theme.toggle();theme::install_theme_mode(ctx,studio.settings.theme);changed=true;}
     if changed{studio.persist_settings();}
     if ui.button(lang.pick3("全屏    F11","Fullscreen    F11","全画面    F11")).clicked(){studio.atelier.fullscreen=!studio.atelier.fullscreen;ctx.send_viewport_cmd(egui::ViewportCommand::Fullscreen(studio.atelier.fullscreen));ui.close();}
     if ui.button(lang.pick3("专注模式    Ctrl+\\","Focus Mode    Ctrl+\\","集中モード    Ctrl+\\")).clicked(){studio.toggle_focus_mode();ui.close();}
     if let Some(r)=&studio.pipeline.last_build&&crate::motion_review::button(ui,&mut studio.atelier.review,r){ui.close();}
     if ui.button(lang.pick3("检查成品网格与绑定…","Inspect Exported Model…","書き出しモデル検査…")).on_hover_text(lang.pick3("只读查看本软件导出的 .model3.json 及对应绑定数据","Read-only inspection of exported model data","書き出し済みモデルの読み取り専用検査")).clicked(){studio.inspection.pick(ctx);ui.close();}
     if ui.button(lang.pick3("旧版项目","Legacy Projects","旧プロジェクト")).clicked(){studio.project_library.open=true;ui.close();}
     #[cfg(windows)]
     if let Some(tray)=&mut studio.tray{ui.menu_button(lang.pick3("托盘","Tray","トレイ"),|ui|tray.options(ui));}
   });
   ui.menu_button(lang.pick3("帮助","Help","ヘルプ"),|ui|{
     if ui.button(lang.pick3("使用说明","User Guide","使い方")).clicked(){studio.compliance_open=true;studio.settings_tab=SettingsTab::Help;ui.close();}
     if ui.button(lang.pick3("运行检查","Diagnostics","動作診断")).clicked(){studio.compliance_open=true;studio.settings_tab=SettingsTab::Diagnostics;ui.close();}
     ui.separator();
     crate::updates::controls(ui);
   });
   ui.separator();
   if ui.add_enabled(!busy, theme::outline_btn(lang.pick3("＋ 新建角色","＋ New Character","＋ 新規キャラ"), !busy)).on_hover_text(lang.pick3("创建独立隔离的新角色工程 (Ctrl+N)","Create an isolated character project (Ctrl+N)","独立したキャラプロジェクトを作成 (Ctrl+N)")).clicked() {
     studio.characters.open_new_dialog(crate::character_store::CreationSource::Prompt);
   }
   ui.with_layout(egui::Layout::right_to_left(egui::Align::Center),|ui|{
     ui.label(RichText::new(concat!("v",env!("CARGO_PKG_VERSION"))).size(11.).color(theme::text_muted()));
     // Compact 3-way language switcher (ZH / EN / JA)
     ui.separator();
     for opt in crate::i18n::Lang::ALL.into_iter().rev() {
       let selected = studio.settings.lang == opt;
       if ui.selectable_label(selected, RichText::new(opt.code()).size(11.0))
           .on_hover_text(opt.label())
           .clicked()
       {
         studio.settings.lang = opt;
         studio.persist_settings();
       }
     }
     if !studio.home{crate::atelier::menu(studio,ui);}
     if studio.has_unsaved_edits{
        let label=if studio.recovery.saved==Some(studio.edit_revision()){lang.pick3("草稿已保存","Draft Saved","下書き保存済")}else{lang.pick3("有更改","Unsaved","未保存")};
        if ui.small_button(label).on_hover_text(format!("{}  ·  Ctrl+S",studio.recovery.notice)).clicked()&&!busy{studio.choose_path(ctx,PathAction::SaveProject);}
     }
     if !studio.home && (studio.segmentation.is_some()||studio.image.is_some()||studio.characters.active_id.is_some()){
        let prefix = lang.pick3("角色：","Char: ","キャラ：");
        if ui.small_button(format!("{prefix}{} ▾", studio.active_character_name())).on_hover_text(lang.pick3("切换或管理角色","Switch or manage characters","キャラ切替・管理")).clicked() {
            studio.local_library = true;
        }
     }
   });
  });
 });
 crate::ui_home::rail(studio,ctx);
 if !studio.home && !matches!(studio.stage,Stage::Pet|Stage::Preview){
  egui::TopBottomPanel::top("creative_path").frame(egui::Frame::new().fill(theme::bg_surface()).inner_margin(Margin::symmetric(12,9))).show(ctx,|ui|{
   ui.horizontal_wrapped(|ui|{
    ui.label(RichText::new(lang.pick3("创想工作区","Atelier","制作スタジオ")).strong());ui.separator();
    let create=studio.stage.normalized()==Stage::Create;
    let making=create && studio.show_generator;
    for (i,(zh,en,ja,stage)) in [
        ("创作角色","Create","キャラ作成",Stage::Create),
        ("拆分部件","Split Parts","パーツ分割",Stage::Create),
        ("制作模型","Build Model","モデル制作",Stage::Rig),
        ("调整动作","Motion","モーション",Stage::Motion),
        ("表情跟随","Face Track","顔トラッキング",Stage::FaceCapture),
    ].iter().enumerate(){
       let active=match i{0=>making,1=>create&&!making,_=>*stage==studio.stage};
       if theme::segmented_tab(ui,active,&format!("{}  {}",i+1,lang.pick3(zh,en,ja))).clicked(){
         studio.stage=*stage;
         if i<=1{studio.show_generator=i==0;studio.settings.show_right_panel=true;}
       }
    }
    if ui.add_enabled(!busy,theme::primary_button(lang.pick3("6  输出","6  Export","6  書き出し"))).clicked(){studio.export_open=true;}
    if ui.available_width()>155.{
       ui.with_layout(egui::Layout::right_to_left(egui::Align::Center),|ui|{
        if ui.add_enabled(!busy&&(studio.image.is_some()||studio.segmentation.is_some()),theme::gold_btn(lang.pick3("一键制作模型","Auto Build Model","自動モデル制作"),true)).on_hover_text(lang.pick3("按当前进度自动完成拆分、绑定并生成模型","Auto-split, rig, and build model","分割・リグ・モデル化を自動実行")).clicked(){run=true;}
        if ui.add_enabled(!busy&&studio.can_undo_active().0,egui::Button::new(lang.pick3("撤销","Undo","戻す"))).clicked(){studio.perform_undo();}
       });
    }
   });
  });
 }
 if run{if studio.segmentation.is_some(){studio.start_compile_current_layers(ctx,false);}else{studio.start_full_auto_pipeline(ctx,false);}}
 if ctx.input(|i|i.key_pressed(egui::Key::Escape))&&!studio.command_palette.open{
    studio.export_open=false;studio.compliance_open=false;studio.local_library=false;
    studio.characters.new_dialog_open=false;
    studio.split_mode=false;studio.split_drag=None;
 }
}

pub fn draw_error_banner(studio: &mut Studio, ctx: &egui::Context) {
    let Some(error) = studio.error.clone() else {
        return;
    };
    if studio.atelier.error_detail{
        egui::Window::new("问题详情").open(&mut studio.atelier.error_detail).default_width(530.).vscroll(true).show(ctx,|ui|{
            ui.label(&error);if ui.button("复制详情").clicked(){ctx.copy_text(error.clone());}
        });
    }
    let banner_frame = egui::Frame::new()
        .fill(theme::status_err_bg())
        .stroke(Stroke::new(1.0_f32, theme::status_err()))
        .inner_margin(Margin::symmetric(12, 6));
    egui::TopBottomPanel::top("error-banner")
        .frame(banner_frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("⚠").color(theme::status_err()));
                let detail=error.lines().rev().find(|line|!line.trim().is_empty()).unwrap_or(&error);
                let short=detail.chars().take(88).collect::<String>();
                ui.add_sized([ (ui.available_width()-158.).max(115.),20.],egui::Label::new(RichText::new(short).color(theme::text_primary()).size(12.5)).truncate()).on_hover_text(&error);
                if ui.button("详情").clicked(){studio.atelier.error_detail=true;}
                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.small_button("关闭").clicked() {
                        studio.error = None;studio.atelier.error_detail=false;
                    }
                });
            });
        });
}

pub fn draw_status_bar(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let lang = studio.settings.lang;
    let frame = egui::Frame::new()
        .fill(theme::status_bar_bg())
        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
        .inner_margin(Margin::symmetric(12, 4));

    egui::TopBottomPanel::bottom("status")
        .frame(frame)
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                if studio.pipeline.is_building() {
                    let step=studio.pipeline.current_step;
                    let total=studio.pipeline.total_steps.max(1);
                    ui.add(egui::ProgressBar::new(step as f32/total as f32).desired_width(100.)
                        .text(format!("{step} / {total}")));
                } else if busy { ui.spinner(); }
                if studio.face_capture.tracking_active {
                    let signal = studio.face_capture.has_recent_signal();
                    if theme::clickable_status_pill(ui,Some(signal),
                        match (studio.face_capture.recording,signal) {
                            (true,true) => "面捕录制中",
                            (true,false) => "录制暂停",
                            (false,true) => "面捕在线",
                            _ => "面捕等待中",
                        }).on_hover_text("前往面捕控制台 · 可停止追踪").clicked() {
                        studio.home=false;
                        studio.stage=Stage::FaceCapture;
                    }
                }
                let text_color = if studio.error.is_some() {
                    theme::status_err()
                } else {
                    theme::text_secondary()
                };
                ui.add(
                    egui::Label::new(RichText::new(if studio.pipeline.is_building() { &studio.pipeline.progress_label } else { &studio.status }).size(11.5).color(text_color))
                        .truncate(),
                );

                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    ui.spacing_mut().item_spacing.x = 5.0;
                    let api_label = if studio.backend.managed() {
                        studio.backend.status().to_owned()
                    } else {
                        match studio.env_probe.api_online {
                            Some(true) => format!("本地服务在线"),
                            Some(false) => format!("本地服务离线"),
                            None => format!("检查服务中"),
                        }
                    };
                    if theme::clickable_status_pill(ui, studio.env_probe.api_online, &api_label)
                        .on_hover_text(lang.pick(
                            "点击打开「设置 → 系统体检」查看本地计算侧车状态",
                            "Click to open Settings → Diagnostics",
                        ))
                        .clicked()
                    {
                        studio.compliance_open = true;
                        studio.settings_tab = SettingsTab::Diagnostics;
                    }

                    let ort_ok = EnvProbe::runtime_found(&studio.runtime);
                    theme::status_pill(
                        ui,
                        Some(ort_ok),
                        if ort_ok { "加速可用" } else { "常规模式" },
                    );

                    let log_lbl = if studio.settings.show_log_drawer {
                        lang.pick("日志 ▼", "Log ▼")
                    } else {
                        lang.pick("日志 ▲", "Log ▲")
                    };
                    if ui
                        .selectable_label(studio.settings.show_log_drawer, log_lbl)
                        .clicked()
                    {
                        studio.settings.show_log_drawer = !studio.settings.show_log_drawer;
                        studio.persist_settings();
                    }

                    if !studio.home && studio.stage.normalized() != Stage::Motion {
                        let tl_lbl = if studio.show_timeline_drawer {
                            lang.pick("时间轴 ▼", "Timeline ▼")
                        } else {
                            lang.pick("时间轴 ▲", "Timeline ▲")
                        };
                        if ui
                            .selectable_label(studio.show_timeline_drawer, tl_lbl)
                            .clicked()
                        {
                            studio.show_timeline_drawer = !studio.show_timeline_drawer;
                        }
                    }

                    if !studio.home {
                        let focus_active =
                            !studio.settings.show_left_panel && !studio.settings.show_right_panel;
                        if ui
                            .selectable_label(focus_active, lang.pick("专注", "Focus"))
                            .on_hover_text("Ctrl+\\ · 一键隐藏/恢复左右侧栏，最大化画布视口")
                            .clicked()
                        {
                            studio.toggle_focus_mode();
                        }
                        if ui
                            .selectable_label(
                                studio.settings.show_right_panel,
                                lang.pick("右栏", "Right"),
                            )
                            .on_hover_text("Ctrl+] · 折叠/展开右侧检查器")
                            .clicked()
                        {
                            studio.settings.show_right_panel = !studio.settings.show_right_panel;
                            studio.persist_settings();
                        }
                        if ui
                            .selectable_label(
                                studio.settings.show_left_panel,
                                lang.pick("左栏", "Left"),
                            )
                            .on_hover_text("Ctrl+[ · 折叠/展开左侧面板")
                            .clicked()
                        {
                            studio.settings.show_left_panel = !studio.settings.show_left_panel;
                            studio.persist_settings();
                        }
                    }

                    if !studio.home && (studio.has_unsaved_edits || studio.rig.is_dirty() || studio.live_preview.binding_dirty) {
                        let unsaved_btn = egui::Button::new(
                            RichText::new(lang.pick("● 未保存", "● Unsaved"))
                                .size(10.5)
                                .strong()
                                .color(theme::status_warn()),
                        )
                        .fill(theme::status_warn_bg())
                        .corner_radius(CornerRadius::same(10))
                        .small();
                        if ui
                            .add_enabled(!busy, unsaved_btn)
                            .on_hover_text("点击立即另存本地项目快照 (Ctrl+S)")
                            .clicked()
                        {
                            studio.choose_path(ctx, PathAction::SaveProject);
                        }
                    }

                    if let Some(doc) = &studio.segmentation {
                        let (w, h) = doc.image.dimensions();
                        theme::status_pill(
                            ui,
                            Some(true),
                            &format!("{w}×{h} · {} 层", doc.layers.len()),
                        );
                    } else if let Some(tex) = &studio.original_preview {
                        let sz = tex.size();
                        theme::status_pill(ui, None, &format!("预览 {}×{}", sz[0], sz[1]));
                    }
                });
            });
        });
}

pub fn draw_create_layers_stage(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    let busy = busy || studio.retouch.is_some() || studio.paint.is_some();
    let lang = studio.settings.lang;
    let port = studio.compatibility.port();
    let expert_mode = studio.settings.expert_mode||studio.settings.atelier.mode==crate::atelier::Mode::Professional;
    let mut run_split_parts = false;
    let mut run_image_check = false;
    let mut open_retouch = false;
    let mut open_paint_layer: Option<usize> = None;
    let panel_frame = theme::side_panel_frame();

    enum LayerCtxAction {
        ToggleVis(usize),
        ToggleClip(usize),
        ToggleLock(usize),
        Solo(usize),
        MoveUp(usize),
        MoveDown(usize),
        Duplicate(usize),
        MergeDown(usize),
        Delete(usize, String),
        PaintLayer(usize),
        Retouch(usize),
    }
    let mut ctx_action: Option<LayerCtxAction> = None;

    // Left Panel: Asset & Real Thumbnail Layer Stack
    let auto=studio.settings.atelier.mode==crate::atelier::Mode::Automatic;
    let compact=ctx.content_rect().width()<1150.;
    let in_retouch=studio.retouch.is_some();
    let show_left_pane = !in_retouch && !auto && studio.settings.show_left_panel && (studio.segmentation.is_some()||studio.image.is_some()||!studio.show_generator);
    let show_right_pane = !in_retouch && studio.settings.show_right_panel;
    let (left_def, left_range) = theme::side_panel_bounds(ctx, 240.0, 178.0, 340.0, show_right_pane);
    if show_left_pane {
        egui::SidePanel::left("layers")
            .default_width(left_def)
            .width_range(left_range)
            .frame(panel_frame)
            .show(ctx, |ui| {
                theme::card_frame().show(ui, |ui| {
                    let img_label = studio
                        .image
                        .as_ref()
                        .and_then(|p| p.file_name())
                        .map(|n| n.to_string_lossy().into_owned())
                        .unwrap_or_else(|| "未添加图片".into());
                    ui.horizontal(|ui|{ui.strong("角色部件"); ui.add(egui::Label::new(img_label).truncate());});
                    ui.horizontal_wrapped(|ui|{
                        for (label,act) in [("添加图片",PathAction::Image),("导入 PSD",PathAction::ImportPsd),("图层目录",PathAction::ImportPng)]{
                            if ui.add_enabled(!busy,egui::Button::new(label).small()).clicked(){studio.choose_path(ctx,act);}
                        }
                        if ui.add_enabled(!busy&&studio.image.is_some(),egui::Button::new("检查").small()).clicked(){run_image_check=true;}
                    });
                    if let Some(note) = studio.segmentation.as_ref()
                        .and_then(|s| s.foreground.as_ref()).filter(|f| f.review_required)
                    {
                        ui.colored_label(theme::status_warn(), "人物边缘需复核")
                            .on_hover_text("半身稿可继续编辑。全身交付需要留出头顶、手足与画布边缘的距离。");
                        ui.small(&note.reason);
                    }
                    if let Some(report) = &studio.image_check {
                        ui.label(
                            RichText::new(report)
                                .size(10.0)
                                .color(theme::text_muted()),
                        );
                    }
                    ui.add_space(4.0);
                    let can_split = !busy && studio.image.is_some();
                    if ui
                        .add_enabled(
                            can_split,
                            theme::primary_btn(
                                lang.pick("拆分部件", "Split Parts"),
                                can_split,
                            )
                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                        )
                        .on_hover_text("自动理解人物画风、构图与结构，统一拆分为可绑定透明部件")
                        .on_disabled_hover_text(lang.pick(
                            "请先添加或创作人物图片",
                            "Add or create a character image first",
                        ))
                        .clicked()
                    {
                        run_split_parts = true;
                    }
                });

                ui.add_space(6.0);
                let total = studio
                    .segmentation
                    .as_ref()
                    .map_or(0, |doc| doc.layers.len());
                ui.horizontal(|ui| {
                    ui.label(RichText::new("图层").size(13.5).strong());
                    theme::badge(
                        ui,
                        &format!("{total}"),
                        theme::accent_lavender(),
                        theme::accent_lavender_bg(),
                    );
                    if total > 0 {
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            if ui
                                .add_enabled(!busy, egui::Button::new("全隐").small())
                                .clicked()
                            {
                                studio.solo_snapshot = None;
                                studio.edit_stack(|layers| {
                                    for l in layers.iter_mut() {
                                        l.visible = false;
                                    }
                                });
                            }
                            if ui
                                .add_enabled(!busy, egui::Button::new("全显").small())
                                .clicked()
                            {
                                studio.solo_snapshot = None;
                                studio.edit_stack(|layers| {
                                    for l in layers.iter_mut() {
                                        l.visible = true;
                                    }
                                });
                            }
                        });
                    }
                });
                ui.add(
                    egui::TextEdit::singleline(&mut studio.layer_search)
                        .hint_text("搜索图层…（右键更多操作）")
                        .desired_width(f32::INFINITY),
                );
                if total > 0 {
                    ui.add_space(3.0);
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = 4.0;
                        for (flt, zh, en) in [
                            (crate::LayerFilter::All, "全部", "All"),
                            (crate::LayerFilter::VisibleOnly, "仅可见", "Visible"),
                            (crate::LayerFilter::HiddenPartsOnly, "隐藏件", "Hidden"),
                        ] {
                            if ui
                                .selectable_label(
                                    studio.layer_filter == flt,
                                    RichText::new(lang.pick(zh, en)).size(10.5),
                                )
                                .clicked()
                            {
                                studio.layer_filter = flt;
                            }
                        }
                    });
                    if let Some((solo_idx, _)) = studio.solo_snapshot {
                        ui.add_space(3.0);
                        if ui
                            .add(
                                egui::Button::new(
                                    RichText::new(lang.pick(
                                        "★ 独显模式中 · 点此恢复全部显隐",
                                        "★ Solo active · Click to restore",
                                    ))
                                    .size(10.5)
                                    .color(theme::accent_cyan()),
                                )
                                .fill(theme::accent_lavender_bg())
                                .min_size(egui::vec2(ui.available_width(), 22.0)),
                            )
                            .clicked()
                        {
                            ctx_action = Some(LayerCtxAction::Solo(solo_idx));
                        }
                    }
                }
                ui.add_space(4.0);

                if let Some(result) = studio.segmentation.clone() {
                    let count = result.layers.len();
                    ui.horizontal(|ui| {
                        if ui
                            .selectable_label(
                                !studio.show_source && studio.selected_layer.is_none(),
                                "合成视图",
                            )
                            .clicked()
                        {
                            studio.select_layer(ctx, None);
                        }
                        if studio.image.is_some()
                            && ui.selectable_label(studio.show_source, "原图对比").clicked()
                        {
                            studio.show_source = true;
                            studio.selected_layer = None;
                        }
                    });
                    ui.separator();
                    if studio.atelier.selected.len()>1{
                        ui.horizontal_wrapped(|ui|{
                            ui.strong(format!("已选 {} 层",studio.atelier.selected.len()));
                            for (title,show) in [("显示",true),("隐藏",false)]{
                                if ui.add_enabled(!busy,egui::Button::new(title).small()).clicked(){
                                    let chosen=studio.atelier.selected.clone();
                                    studio.edit_stack(|layers|for i in chosen{if let Some(l)=layers.get_mut(i)&&!l.locked{l.visible=show;}});
                                }
                            }
                            if ui.small_button("取消多选").clicked(){studio.atelier.selected.clear();}
                        });
                    }else if !compact{ui.weak("Ctrl 多选    Shift 连选    右键编辑");}
                    let query = studio.layer_search.trim().to_lowercase();
                    let filter = studio.layer_filter;
                    let solo_active_idx = studio.solo_snapshot.as_ref().map(|(i, _)| *i);
                    let mut select_idx: Option<usize> = None;

                    let groups: [(&str, &str, fn(&str) -> bool); 4] = [
                        ("头部与头发", "Head & Hair", |g| {
                            matches!(g, "hair_front" | "hair_back")
                        }),
                        ("面部与五官", "Face & Eyes", |g| {
                            matches!(
                                g,
                                "face" | "eyes" | "eyelashes" | "eyebrows" | "mouth" | "nose" | "ears"
                            )
                        }),
                        ("身体与服装", "Body & Outfit", |g| {
                            matches!(g, "body" | "clothes" | "arms_back" | "legs")
                        }),
                        ("其他与自定义", "Other / Custom", |g| {
                            !matches!(
                                g,
                                "hair_front"
                                    | "hair_back"
                                    | "face"
                                    | "eyes"
                                    | "eyelashes"
                                    | "eyebrows"
                                    | "mouth"
                                    | "nose"
                                    | "ears"
                                    | "body"
                                    | "clothes"
                                    | "arms_back"
                                    | "legs"
                            )
                        }),
                    ];

                    egui::ScrollArea::vertical().show(ui, |ui| {
                        let mut any_shown = false;
                        for (zh, en, matches_group) in groups {
                            let items: Vec<(
                                usize,
                                &crate::inference::Layer,
                                Option<&'static crate::layer_ir::SlotSpec>,
                            )> = result
                                .layers
                                .iter()
                                .enumerate()
                                .rev()
                                .filter(|(_, layer)| {
                                    if !query.is_empty()
                                        && !layer.name.to_lowercase().contains(&query)
                                        && !crate::layer_ir::part_title(&layer.name).contains(&query)
                                    {
                                        return false;
                                    }
                                    let slot = crate::layer_ir::match_slot(&layer.name);
                                    match filter {
                                        crate::LayerFilter::All => {}
                                        crate::LayerFilter::VisibleOnly if !layer.visible => {
                                            return false;
                                        }
                                        crate::LayerFilter::HiddenPartsOnly
                                            if !slot.is_some_and(|s| s.is_hidden_part) =>
                                        {
                                            return false;
                                        }
                                        _ => {}
                                    }
                                    let grp = slot.map_or("custom", |s| s.group);
                                    matches_group(grp)
                                })
                                .map(|(i, l)| (i, l, crate::layer_ir::match_slot(&l.name)))
                                .collect();
                            if items.is_empty() {
                                continue;
                            }
                            any_shown = true;
                            let header = format!("{} ({})", lang.pick(zh, en), items.len());
                            egui::CollapsingHeader::new(RichText::new(header).size(11.5).strong())
                                .default_open(true)
                                .show(ui, |ui| {
                                    ui.spacing_mut().item_spacing.y = 2.0;
                                    for (index, layer, slot) in items {
                                        let selected = studio.selected_layer == Some(index)||studio.atelier.selected.contains(&index);
                                        let is_solo = solo_active_idx == Some(index);
                                        let can_merge = index > 0
                                            && layer.visible
                                            && result.layers[index - 1].visible;
                                        let row_bg = if selected {
                                            theme::accent_lavender_bg()
                                        } else {
                                            Color32::TRANSPARENT
                                        };
                                        let row_stroke = if selected {
                                            Stroke::new(1.0_f32, theme::accent_coral())
                                        } else {
                                            Stroke::NONE
                                        };
                                        let thumb_id = studio.layer_thumb_id(ctx, index);
                                        egui::Frame::new()
                                            .fill(row_bg)
                                            .stroke(row_stroke)
                                            .corner_radius(CornerRadius::same(7))
                                            .inner_margin(Margin::symmetric(5, 3))
                                            .show(ui, |ui| {
                                                ui.horizontal(|ui| {
                                                    ui.spacing_mut().item_spacing.x = 5.0;
                                                    let eye_label = if layer.visible { "●" } else { "○" };
                                                    let eye_color = if layer.visible {
                                                        theme::status_ok()
                                                    } else {
                                                        theme::text_muted()
                                                    };
                                                    if ui
                                                        .add_enabled(
                                                            !busy,
                                                            egui::Button::new(
                                                                RichText::new(eye_label)
                                                                    .size(11.0)
                                                                    .color(eye_color),
                                                            )
                                                            .frame(false)
                                                            .min_size(egui::vec2(16.0, 22.0)),
                                                        )
                                                        .on_hover_text("切换显示/隐藏")
                                                        .clicked()
                                                    {
                                                        ctx_action = Some(LayerCtxAction::ToggleVis(index));
                                                    }
                                                    if layer.clipping_mask {
                                                        ui.label(
                                                            RichText::new("└")
                                                                .size(11.0)
                                                                .strong()
                                                                .color(theme::accent_gold()),
                                                        )
                                                        .on_hover_text("剪贴蒙版（已剪贴至下方图层）");
                                                    }
                                                    // Real cropped artwork miniature thumbnail (26x26)
                                                    let (trect, tresp) = ui.allocate_exact_size(
                                                        egui::vec2(26.0, 26.0),
                                                        egui::Sense::click(),
                                                    );
                                                    let tp = ui.painter_at(trect);
                                                    theme::draw_checkerboard(&tp, trect, 6.0);
                                                    if let Some(tid) = thumb_id {
                                                        tp.image(
                                                            tid,
                                                            trect,
                                                            egui::Rect::from_min_max(
                                                                egui::Pos2::ZERO,
                                                                egui::pos2(1.0, 1.0),
                                                            ),
                                                            Color32::WHITE,
                                                        );
                                                    }
                                                    tp.rect_stroke(
                                                        trect,
                                                        CornerRadius::same(5),
                                                        Stroke::new(
                                                            1.0_f32,
                                                            if selected {
                                                                theme::accent_coral()
                                                            } else {
                                                                theme::border_subtle()
                                                            },
                                                        ),
                                                        egui::StrokeKind::Inside,
                                                    );
                                                    if tresp.clicked() {
                                                        select_idx = Some(index);
                                                    }
                                                    let name_color = if layer.visible {
                                                        theme::text_primary()
                                                    } else {
                                                        theme::text_muted()
                                                    };
                                                    let display_name = if layer.locked {
                                                        format!("[锁] {}", crate::layer_ir::part_title(&layer.name))
                                                    } else {
                                                        crate::layer_ir::part_title(&layer.name)
                                                    };
                                                    let row_resp = ui.add(
                                                        egui::Button::new(
                                                            RichText::new(display_name)
                                                                .size(11.5)
                                                                .color(name_color),
                                                        )
                                                        .frame(false),
                                                    );
                                                    if row_resp.clicked() {
                                                        select_idx = Some(index);
                                                    }
                                                    let lname = layer.name.clone();
                                                    let vis = layer.visible;
                                                    let clipped = layer.clipping_mask;
                                                    let locked = layer.locked;
                                                    row_resp.context_menu(|ui| {
                                                        ui.label(
                                                            RichText::new(&lname)
                                                                .size(11.5)
                                                                .strong()
                                                                .color(theme::accent_coral()),
                                                        );
                                                        ui.separator();
                                                        let solo_txt = if is_solo {
                                                            "恢复全部图层显隐"
                                                        } else {
                                                            "★ 仅显示此层"
                                                        };
                                                        if ui.add_enabled(!busy, egui::Button::new(solo_txt)).clicked() {
                                                            ctx_action = Some(LayerCtxAction::Solo(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if vis { "隐藏此层" } else { "显示此层" }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleVis(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if clipped {
                                                                    "取消剪贴蒙版"
                                                                } else {
                                                                    "└ 创建剪贴蒙版"
                                                                }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleClip(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(
                                                                !busy,
                                                                egui::Button::new(if locked {
                                                                    "解锁图层"
                                                                } else {
                                                                    "[锁] 锁定图层"
                                                                }),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::ToggleLock(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(!busy && !locked, egui::Button::new("画笔精修"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::PaintLayer(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy, egui::Button::new("★ 精细选区 / 局部补画"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Retouch(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(!busy && index + 1 < count, egui::Button::new("↑ 上移一层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MoveUp(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && index > 0, egui::Button::new("↓ 下移一层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MoveDown(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && count < 128, egui::Button::new("复制图层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Duplicate(index));
                                                            ui.close();
                                                        }
                                                        if ui
                                                            .add_enabled(!busy && can_merge, egui::Button::new("向下合并可见层"))
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::MergeDown(index));
                                                            ui.close();
                                                        }
                                                        ui.separator();
                                                        if ui
                                                            .add_enabled(
                                                                !busy && count > 1 && !locked,
                                                                egui::Button::new(
                                                                    RichText::new("删除图层").color(theme::status_err()),
                                                                ),
                                                            )
                                                            .clicked()
                                                        {
                                                            ctx_action = Some(LayerCtxAction::Delete(index, lname.clone()));
                                                            ui.close();
                                                        }
                                                    });
                                                    ui.with_layout(
                                                        egui::Layout::right_to_left(egui::Align::Center),
                                                        |ui| {
                                                            if layer.opacity < 255 {
                                                                let pct = (f32::from(layer.opacity)
                                                                    / 255.0
                                                                    * 100.0)
                                                                    .round()
                                                                    as u8;
                                                                ui.label(
                                                                    RichText::new(format!("{pct}%"))
                                                                        .size(10.0)
                                                                        .color(theme::text_muted()),
                                                                );
                                                            }
                                                            let btag = layer.blend_mode.short_tag();
                                                            if !btag.is_empty() {
                                                                theme::badge(
                                                                    ui,
                                                                    btag,
                                                                    theme::accent_cyan(),
                                                                    theme::badge_cyan_bg(),
                                                                );
                                                            }
                                                            if is_solo {
                                                                theme::badge(
                                                                    ui,
                                                                    "独显",
                                                                    theme::accent_cyan(),
                                                                    theme::bg_elevated(),
                                                                );
                                                            }
                                                            if slot.is_some_and(|s| s.is_hidden_part) {
                                                                theme::badge(
                                                                    ui,
                                                                    lang.pick("补全", "Hid"),
                                                                    theme::accent_gold(),
                                                                    theme::accent_gold_bg(),
                                                                );
                                                            }
                                                        },
                                                    );
                                                });
                                            });
                                    }
                                });
                        }
                        if !any_shown {
                            ui.add_space(10.0);
                            ui.label(
                                RichText::new("当前筛选条件下无匹配图层")
                                    .size(11.5)
                                    .color(theme::text_muted()),
                            );
                        }
                    });
                    drop(result);
                    if let Some(idx) = select_idx {
                        let (ctrl,shift)=ctx.input(|i|(i.modifiers.command||i.modifiers.ctrl,i.modifiers.shift));
                        let many=&mut studio.atelier.selected;
                        let mut next=Some(idx);
                        if shift&&let Some(last)=studio.selected_layer{many.extend(idx.min(last)..=idx.max(last));}
                        else if ctrl{
                            if let Some(last)=studio.selected_layer{many.insert(last);}
                            if !many.insert(idx){many.remove(&idx);next=many.iter().next_back().copied();}
                        }else{many.clear();}
                        studio.show_source = false;
                        studio.select_layer(ctx,next);
                    }
                } else {
                    ui.add_space(12.0);
                    ui.label(
                        RichText::new("尚未拆分部件。点击「拆分部件」或直接将图片 / PSD 拖入窗口。")
                            .size(12.0)
                            .color(theme::text_muted()),
                    );
                }
            });
    }

    if let Some(action) = ctx_action {
        match action {
            LayerCtxAction::ToggleVis(idx) => {
                studio.solo_snapshot = None;
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.visible = !l.visible;
                    }
                });
            }
            LayerCtxAction::ToggleClip(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.clipping_mask = !l.clipping_mask;
                    }
                });
                studio.status = "已更新剪贴蒙版".into();
            }
            LayerCtxAction::ToggleLock(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(l) = layers.get_mut(idx) {
                        l.locked = !l.locked;
                    }
                });
            }
            LayerCtxAction::Solo(idx) => {
                studio.toggle_solo_layer(idx);
            }
            LayerCtxAction::MoveUp(idx) => {
                let len = studio.segmentation.as_ref().map_or(0, |d| d.layers.len());
                if idx + 1 < len {
                    studio.edit_stack(|layers| layers.swap(idx, idx + 1));
                    studio.selected_layer = Some(idx + 1);
                }
            }
            LayerCtxAction::MoveDown(idx) => {
                if idx > 0 {
                    studio.edit_stack(|layers| layers.swap(idx, idx - 1));
                    studio.selected_layer = Some(idx - 1);
                }
            }
            LayerCtxAction::Duplicate(idx) => {
                studio.edit_stack(|layers| {
                    if let Some(mut dup) = layers.get(idx).cloned() {
                        dup.name = format!("{}_副本", dup.name);
                        layers.insert(idx + 1, dup);
                    }
                });
                studio.selected_layer = Some(idx + 1);
                studio.status = "已复制图层 · 可按 Ctrl+Z 撤销".into();
            }
            LayerCtxAction::MergeDown(idx) => {
                if let Some(merged) = studio
                    .segmentation
                    .as_ref()
                    .and_then(|doc| doc.merge_visible_pair(idx))
                {
                    studio.edit_stack(|layers| {
                        layers[idx - 1] = merged;
                        layers.remove(idx);
                    });
                    studio.selected_layer = Some(idx - 1);
                    studio.status = "已向下合并可见层 · 可按 Ctrl+Z 撤销".into();
                }
            }
            LayerCtxAction::Delete(idx, name) => {
                let count = studio.segmentation.as_ref().map_or(0, |d| d.layers.len());
                if count > 1 {
                    studio.solo_snapshot = None;
                    studio.edit_stack(|layers| {
                        if idx < layers.len() {
                            layers.remove(idx);
                        }
                    });
                    studio.selected_layer = Some(idx.min(count.saturating_sub(2)));
                    studio.status = format!("已删除图层「{name}」· 可按 Ctrl+Z 撤销");
                }
            }
            LayerCtxAction::PaintLayer(idx) => {
                studio.select_layer(ctx, Some(idx));
                open_paint_layer = Some(idx);
            }
            LayerCtxAction::Retouch(idx) => {
                studio.select_layer(ctx, Some(idx));
                open_retouch = true;
            }
        }
    }

    // Right Panel: Contextual Layer Inspector / Canvas Summary + Workflow Handoff
    let mut save_production = false;
    if show_right_pane {
        let (right_def, right_range) = theme::side_panel_bounds(ctx, 300.0, 224.0, 390.0, show_left_pane);
        egui::SidePanel::right("properties")
            .default_width(right_def)
            .width_range(right_range)
            .frame(panel_frame)
            .show(ctx, |ui| {
                let inner_w = (ui.available_width() - 4.0).max(180.0);
                egui::ScrollArea::vertical()
                    .auto_shrink([false, false])
                    .show(ui, |ui| {
                    ui.set_max_width(inner_w);
                    ui.horizontal_wrapped(|ui|{
                        if ui.selectable_label(studio.show_generator,"创作角色").clicked(){studio.show_generator=true;}
                        if ui.selectable_label(!studio.show_generator,"部件与属性").clicked(){studio.show_generator=false;}
                    });
                    ui.separator();
                    if studio.confirm_layers{
                        theme::card_frame().show(ui,|ui|{
                            ui.strong("图片已放到画布，开始拆分部件吗？");
                            ui.horizontal_wrapped(|ui|{
                                if ui.add_enabled(!busy,theme::primary_button("拆分部件")).clicked(){studio.start_segmentation(ctx);}
                                if ui.button("稍后").clicked(){studio.confirm_layers=false;}
                            });
                        });
                        ui.add_space(8.);
                    }
                    if studio.show_generator{
                        studio.generation.set_context(studio.image.as_deref(),studio.segmentation.clone(),studio.selected_layer);
                        if let Some(product)=studio.generation.show(ui,port,busy,&studio.tools){
                            studio.open_generated(ctx,product);
                        }
                        return;
                    }
                    if auto&&(studio.image.is_some()||studio.segmentation.is_some()){
                        ui.heading("自动制作");
                        if let Some(doc)=&studio.segmentation {
                            ui.label(format!("沿用已有的 {} 个部件和手动调整",doc.layers.len()));
                        }else{ui.label("自动拆分部件、补全遮挡并制作可动模型。");}
                        if let Some(pre)=&studio.pipeline.preflight{
                            ui.weak(format!("{} × {}",pre.width,pre.height));
                            for w in pre.warnings.iter().take(2){ui.colored_label(theme::status_warn(),w);}
                        }
                        if ui.add_enabled(!busy,theme::primary_button("开始制作")).clicked(){studio.start_full_auto_pipeline(ctx,false);}
                        if ui.button("分步调整").clicked(){studio.settings.atelier.mode=crate::atelier::Mode::Assisted;studio.persist_settings();}
                        studio.pipeline.draw_readiness(ui);
                        if let Some(r)=&studio.pipeline.last_build{crate::motion_review::button(ui,&mut studio.atelier.review,r);}
                        if studio.pipeline.delivery_ready()&&ui.button("预览动作").clicked(){studio.stage=Stage::Preview;}
                        return;
                    }
                    if studio.image.is_some() && studio.segmentation.is_none(){
                        ui.strong("准备拆分");
                        if let Some(p)=&studio.pipeline.preflight&&let Some(w)=p.warnings.first(){ui.colored_label(theme::status_warn(),w);}
                        ui.label("按画面中的实际部件自动识别并拆分，完成后可继续精修。");
                        if ui.add_enabled(!busy,theme::primary_button("拆分部件")).clicked(){studio.start_segmentation(ctx);}
                    }
                    if studio.selected_layer.is_some() && studio.segmentation.is_some(){
                        ui.horizontal_wrapped(|ui|{
                            if ui.add_enabled(!busy,egui::Button::new("自动拆开")).on_hover_text("将互不相连的大块分开，保留细小碎片").clicked(){studio.split_selected(None);}
                            if ui.add_enabled(!busy,egui::Button::new(if studio.split_mode{"取消框选"}else{"框选拆分"})).clicked(){
                                studio.split_mode=!studio.split_mode;studio.split_drag=None;
                                if studio.split_mode{studio.set_layer_view_mode(crate::LayerViewMode::SelectedOnly);}
                            }
                        });
                        if studio.split_mode{ui.label("在画布拖出矩形，将框内部分移到新图层。");}
                    }
                    if let Some(context) = &studio.production_work {
                        ui.add_space(4.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                theme::badge(
                                    ui,
                                    "生产副本",
                                    theme::accent_coral(),
                                    theme::badge_coral_bg(),
                                );
                            });
                            ui.label(
                                RichText::new(format!("任务 {}", context.job_id))
                                    .size(10.5)
                                    .color(theme::text_muted()),
                            );
                            if ui
                                .add_enabled(
                                    !busy && studio.segmentation.is_some(),
                                    theme::primary_button(lang.pick(
                                        "保存精修并回流生产任务",
                                        "Save & Adopt to Production",
                                    ))
                                    .min_size(egui::vec2(ui.available_width(), 28.0)),
                                )
                                .on_hover_text("把当前图层保存为新手工版本，并让生产任务从图层阶段重新排队")
                                .clicked()
                            {
                                save_production = true;
                            }
                        });
                        ui.add_space(8.0);
                    }

                    if let (Some(index), Some(doc)) = (studio.selected_layer, &studio.segmentation)
                        && index < doc.layers.len()
                    {
                        let layer = &doc.layers[index];
                        let count = doc.layers.len();
                        let (mut visible, mut opacity) = (layer.visible, layer.opacity);
                        let mut blend_mode = layer.blend_mode;
                        let mut clipping_mask = layer.clipping_mask;
                        let mut locked = layer.locked;
                        let mut hue_shift = layer.hue_shift;
                        let mut sat_scale = layer.sat_scale;
                        let mut val_scale = layer.val_scale;
                        let mut draw_order = layer.draw_order_offset;
                        let mut mul_rgb = layer.multiply_color;
                        let mut scr_rgb = layer.screen_color;
                        let has_grade = layer.has_color_grade();
                        let name = layer.name.clone();
                        let can_merge = index > 0 && visible && doc.layers[index - 1].visible;
                        let is_solo = studio.solo_snapshot.as_ref().is_some_and(|(i, _)| *i == index);

                        ui.horizontal(|ui| {
                            ui.label(RichText::new("智能精修 · 图层属性").size(13.0).strong());
                            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                if ui
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new(if is_solo { "退出独显" } else { "★ 独显" }).small(),
                                    )
                                    .clicked()
                                {
                                    studio.toggle_solo_layer(index);
                                }
                            });
                        });
                        ui.add_space(4.0);

                        theme::card_frame().show(ui, |ui| {
                            ui.add_enabled_ui(!busy, |ui| {
                                ui.label(RichText::new("名称").size(11.0).color(theme::text_muted()));
                                let id = ui.id().with(("layer-name", index));
                                let mut updated = ui
                                    .data(|data| data.get_temp::<String>(id))
                                    .unwrap_or_else(|| name.clone());
                                let edit = ui.add(
                                    egui::TextEdit::singleline(&mut updated)
                                        .id(id)
                                        .char_limit(100)
                                        .desired_width(f32::INFINITY),
                                );
                                if edit.has_focus() {
                                    ui.data_mut(|data| data.insert_temp(id, updated.clone()));
                                } else {
                                    ui.data_mut(|data| data.remove::<String>(id));
                                }
                                if edit.lost_focus() && !updated.trim().is_empty() && name != updated.trim()
                                {
                                    if studio.segmentation.as_ref().is_some_and(|doc|
                                        doc.layers.iter().enumerate().any(|(i,l)| i!=index && l.name.eq_ignore_ascii_case(updated.trim()))) {
                                        studio.status = "已有同名图层，请换一个名称".into();
                                    } else {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.name = updated.trim().to_owned();
                                            }
                                        });
                                    }
                                }
                                ui.add_space(4.0);
                                ui.horizontal_wrapped(|ui| {
                                    if ui.checkbox(&mut visible, "显示").changed() {
                                        studio.solo_snapshot = None;
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.visible = visible;
                                            }
                                        });
                                    }
                                    if ui
                                        .checkbox(&mut clipping_mask, "└ 剪贴蒙版")
                                        .on_hover_text("只在下方图层的轮廓内显示，例如把瞳孔限制在眼白内")
                                        .changed()
                                    {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.clipping_mask = clipping_mask;
                                            }
                                        });
                                    }
                                    if ui
                                        .checkbox(&mut locked, "[锁] 锁定")
                                        .on_hover_text("锁定图层防止误擦除或误删")
                                        .changed()
                                    {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.locked = locked;
                                            }
                                        });
                                    }
                                });
                                ui.add_space(3.0);
                                // PS Blend Mode Selector
                                ui.horizontal(|ui| {
                                    ui.label(
                                        RichText::new("混合模式")
                                            .size(11.0)
                                            .color(theme::text_muted()),
                                    );
                                    let prev_blend = blend_mode;
                                    egui::ComboBox::from_id_salt(("layer-blend", index))
                                        .width(ui.available_width())
                                        .selected_text(blend_mode.label())
                                        .show_ui(ui, |ui| {
                                            for bm in crate::inference::BlendMode::ALL {
                                                ui.selectable_value(&mut blend_mode, bm, bm.label());
                                            }
                                        });
                                    if blend_mode != prev_blend {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.blend_mode = blend_mode;
                                            }
                                        });
                                    }
                                });
                                let pct = (f32::from(opacity) / 255.0 * 100.0).round() as u8;
                                ui.label(
                                    RichText::new(format!("不透明度：{pct}% · 绘制顺序偏移 {draw_order:+}"))
                                        .size(11.0)
                                        .color(theme::text_muted()),
                                );
                                if ui
                                    .add(egui::Slider::new(&mut opacity, 0..=255).show_value(false))
                                    .changed()
                                {
                                    studio.edit_stack(|layers| {
                                        if let Some(l) = layers.get_mut(index) {
                                            l.opacity = opacity;
                                        }
                                    });
                                }
                                if ui
                                    .add(
                                        egui::Slider::new(&mut draw_order, -50..=50)
                                            .text("前后顺序"),
                                    )
                                    .on_hover_text("调整动画中的前后遮挡关系，保留原有图层顺序")
                                    .changed()
                                {
                                    studio.edit_stack(|layers| {
                                        if let Some(l) = layers.get_mut(index) {
                                            l.draw_order_offset = draw_order;
                                        }
                                    });
                                }
                                ui.add_space(4.0);
                                ui.horizontal(|ui| {
                                    let up = ui
                                        .add_enabled(index + 1 < count, egui::Button::new("↑ 上移").small())
                                        .clicked();
                                    let down = ui
                                        .add_enabled(index > 0, egui::Button::new("↓ 下移").small())
                                        .clicked();
                                    let dup_clicked = ui
                                        .add_enabled(count < 128, egui::Button::new("复制").small())
                                        .clicked();
                                    let del_clicked = ui
                                        .add_enabled(
                                            count > 1 && !locked,
                                            egui::Button::new(
                                                RichText::new("删除").color(theme::status_err()),
                                            )
                                            .small(),
                                        )
                                        .clicked();
                                    if up || down {
                                        let target = if up { index + 1 } else { index - 1 };
                                        studio.edit_stack(|layers| layers.swap(index, target));
                                        studio.selected_layer = Some(target);
                                    } else if dup_clicked {
                                        studio.edit_stack(|layers| {
                                            if let Some(mut dup) = layers.get(index).cloned() {
                                                dup.name = format!("{}_副本", dup.name);
                                                layers.insert(index + 1, dup);
                                            }
                                        });
                                        studio.selected_layer = Some(index + 1);
                                        studio.status = "已复制图层 · 可按 Ctrl+Z 撤销".into();
                                    } else if del_clicked {
                                        studio.solo_snapshot = None;
                                        studio.edit_stack(|layers| {
                                            if index < layers.len() {
                                                layers.remove(index);
                                            }
                                        });
                                        studio.selected_layer =
                                            Some(index.min(count.saturating_sub(2)));
                                        studio.status = format!("已删除图层「{name}」· 可按 Ctrl+Z 撤销");
                                    }
                                });
                                if ui
                                    .add_enabled(
                                        can_merge && studio.selected_layer == Some(index) && !locked,
                                        egui::Button::new("向下合并可见层")
                                            .small()
                                            .min_size(egui::vec2(ui.available_width(), 24.0)),
                                    )
                                    .on_disabled_hover_text("需保证当前层与下一层均可见且未锁定")
                                    .clicked()
                                    && let Some(merged) = studio
                                        .segmentation
                                        .as_ref()
                                        .and_then(|doc| doc.merge_visible_pair(index))
                                {
                                    studio.edit_stack(|layers| {
                                        layers[index - 1] = merged;
                                        layers.remove(index);
                                    });
                                    studio.selected_layer = Some(index - 1);
                                    studio.status = "已向下合并可见层 · 可按 Ctrl+Z 撤销".into();
                                }
                                ui.add_space(4.0);
                                ui.horizontal(|ui| {
                                    let half = (ui.available_width() - 6.0) * 0.5;
                                    if ui
                                        .add_enabled(
                                            !busy && !locked,
                                            theme::outline_btn("单层精修", !busy && !locked)
                                                .min_size(egui::vec2(half, 26.0)),
                                        )
                                        .on_hover_text("用画笔、橡皮、吸管或魔棒修整选中部件，支持锁定透明度")
                                        .clicked()
                                    {
                                        open_paint_layer = Some(index);
                                    }
                                    if ui
                                        .add_enabled(
                                            !busy,
                                            theme::outline_btn("★ 精细选区补画", !busy)
                                                .min_size(egui::vec2(half, 26.0)),
                                        )
                                        .on_hover_text("点选或框选部件边缘，或局部补画缺失区域")
                                        .clicked()
                                    {
                                        open_retouch = true;
                                    }
                                });
                            });
                        });

                        // Non-Destructive PS HSV DIY Recolor + Cubism 5.3 Multiply/Screen Tint Card
                        ui.add_space(6.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new("部件调色")
                                        .size(12.0)
                                        .strong(),
                                );
                                if has_grade {
                                    ui.with_layout(
                                        egui::Layout::right_to_left(egui::Align::Center),
                                        |ui| {
                                            if ui.small_button("重置").clicked() {
                                                studio.edit_stack(|layers| {
                                                    if let Some(l) = layers.get_mut(index) {
                                                        l.reset_color_grade();
                                                    }
                                                });
                                            }
                                        },
                                    );
                                }
                            });
                            ui.add_space(3.0);
                            // Quick DIY color preset swatches (like v5_atelier mockup)
                            ui.horizontal(|ui| {
                                ui.spacing_mut().item_spacing.x = 5.0;
                                for (lbl, h, s, v, dot) in [
                                    ("原色", 0.0_f32, 1.0_f32, 1.0_f32, Color32::from_rgb(180, 192, 210)),
                                    ("樱粉", 145.0, 1.15, 1.06, Color32::from_rgb(244, 152, 186)),
                                    ("冰蓝", 32.0, 1.10, 1.04, Color32::from_rgb(103, 212, 249)),
                                    ("曜金", -115.0, 1.18, 1.08, Color32::from_rgb(245, 185, 113)),
                                    ("薰紫", 95.0, 1.12, 1.02, Color32::from_rgb(176, 146, 248)),
                                ] {
                                    let btn = egui::Button::new(
                                        RichText::new(lbl).size(10.0).color(theme::text_primary()),
                                    )
                                    .stroke(Stroke::new(1.2_f32, dot))
                                    .corner_radius(CornerRadius::same(10))
                                    .small();
                                    if ui.add(btn).clicked() {
                                        studio.edit_stack(|layers| {
                                            if let Some(l) = layers.get_mut(index) {
                                                l.hue_shift = h;
                                                l.sat_scale = s;
                                                l.val_scale = v;
                                            }
                                        });
                                    }
                                }
                            });
                            ui.add_space(3.0);
                            let mut grade_changed = false;
                            grade_changed |= ui
                                .add(egui::Slider::new(&mut hue_shift, -180.0..=180.0).text("色相 H"))
                                .changed();
                            grade_changed |= ui
                                .add(
                                    egui::Slider::new(&mut sat_scale, 0.0..=2.0)
                                        .text("饱和 S")
                                        .custom_formatter(|v, _| format!("{:.0}%", v * 100.0)),
                                )
                                .changed();
                            grade_changed |= ui
                                .add(
                                    egui::Slider::new(&mut val_scale, 0.25..=1.8)
                                        .text("明度 V")
                                        .custom_formatter(|v, _| format!("{:.0}%", v * 100.0)),
                                )
                                .changed();
                            egui::CollapsingHeader::new(
                                RichText::new("叠加颜色")
                                    .size(11.0)
                                    .color(theme::text_secondary()),
                            )
                            .id_salt(("cubism-mul-scr", index))
                            .default_open(expert_mode)
                            .show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(RichText::new("正片叠底").size(10.5));
                                    if ui.color_edit_button_rgb(&mut mul_rgb).changed() {
                                        grade_changed = true;
                                    }
                                    ui.label(RichText::new("滤色").size(10.5));
                                    if ui.color_edit_button_rgb(&mut scr_rgb).changed() {
                                        grade_changed = true;
                                    }
                                });
                            });
                            if grade_changed {
                                studio.edit_stack(|layers| {
                                    if let Some(l) = layers.get_mut(index) {
                                        l.hue_shift = hue_shift;
                                        l.sat_scale = sat_scale;
                                        l.val_scale = val_scale;
                                        l.multiply_color = mul_rgb;
                                        l.screen_color = scr_rgb;
                                    }
                                });
                            }
                        });
                    } else {
                        ui.label(RichText::new("画布概览").size(13.5).strong());
                        ui.add_space(4.0);
                        theme::card_frame().show(ui, |ui| {
                            if let Some(doc) = &studio.segmentation {
                                let (w, h) = doc.image.dimensions();
                                let vis_cnt = doc.layers.iter().filter(|l| l.visible).count();
                                let hidden_parts = doc
                                    .layers
                                    .iter()
                                    .filter(|l| {
                                        crate::layer_ir::match_slot(&l.name)
                                            .is_some_and(|s| s.is_hidden_part)
                                    })
                                    .count();
                                ui.horizontal_wrapped(|ui| {
                                    theme::status_pill(ui, Some(true), &format!("{w}×{h}"));
                                    theme::badge(
                                        ui,
                                        &format!("可见 {vis_cnt}/{}", doc.layers.len()),
                                        theme::accent_lavender(),
                                        theme::accent_lavender_bg(),
                                    );
                                    if hidden_parts > 0 {
                                        theme::badge(
                                            ui,
                                            &format!("隐藏件 {hidden_parts}"),
                                            theme::status_warn(),
                                            theme::status_warn_bg(),
                                        );
                                    }
                                });
                                ui.add_space(4.0);
                                ui.label(
                                    RichText::new("点击左侧图层可精修属性，右键图层可快速独显、排序、合并或局部补画。")
                                        .size(11.0)
                                        .color(theme::text_muted()),
                                );
                            } else if studio.image.is_some() {
                                ui.label(
                                    RichText::new("图片已就绪，点击「拆分部件」自动识别并拆出部件。完成后可继续精修。")
                                        .size(11.5)
                                        .color(theme::text_secondary()),
                                );
                                ui.add_space(6.0);
                                if ui
                                    .add_enabled(
                                        !busy,
                                        theme::primary_btn("拆分部件", !busy)
                                            .min_size(egui::vec2(ui.available_width(), 28.0)),
                                    )
                                    .clicked()
                                {
                                    studio.start_segmentation(ctx);
                                }
                            } else {
                                ui.label(
                                    RichText::new("拖入一张立绘 PNG/JPG 或分层 PSD 到画布即可开始，或按 Ctrl+K 呼出命令面板。")
                                        .size(11.5)
                                        .color(theme::text_muted()),
                                );
                            }
                        });
                    }

                    if let (Some(index), Some(manifest)) = (studio.selected_layer, &studio.layer_evidence)
                        && let Some(layer) = studio
                            .segmentation
                            .as_ref()
                            .and_then(|doc| doc.layers.get(index))
                    {
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.label(RichText::new("图层来源").size(12.0).strong());
                            for line in crate::remote_layers::evidence_summary(manifest, &layer.name) {
                                let color = if line.starts_with("需复核") {
                                    theme::status_warn()
                                } else {
                                    theme::text_muted()
                                };
                                ui.label(RichText::new(line).size(10.5).color(color));
                            }
                        });
                    }

                    if let Some(pf) = &studio.pipeline.preflight {
                        ui.add_space(8.0);
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new(lang.pick(
                                        "立绘检查",
                                        "Live2D Pre-Flight Gate",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                );
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    theme::badge(
                                        ui,
                                        if pf.overall_pass { "PASS" } else { "WARN" },
                                        if pf.overall_pass {
                                            theme::status_ok()
                                        } else {
                                            theme::status_warn()
                                        },
                                        if pf.overall_pass {
                                            theme::status_ok_bg()
                                        } else {
                                            theme::status_warn_bg()
                                        },
                                    );
                                });
                            });
                            ui.add_space(3.0);
                            ui.horizontal_wrapped(|ui| {
                                theme::status_pill(
                                    ui,
                                    Some(pf.resolution_ok),
                                    &format!("{}×{}", pf.width, pf.height),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(pf.front_symmetry_score >= 65.0),
                                    &format!("正脸对称 {:.0}%", pf.front_symmetry_score),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(pf.has_transparent_bg),
                                    if pf.has_transparent_bg {
                                        "透明底"
                                    } else {
                                        "待抠图"
                                    },
                                );
                                theme::status_pill(
                                    ui,
                                    Some(!pf.head_clipped),
                                    &format!("顶边距 {}px", pf.margins_px.top),
                                );
                            });
                            for w in pf.warnings.iter().take(2) {
                                ui.label(RichText::new(format!("• {w}")).size(10.0).color(theme::status_warn()));
                            }
                        });
                    }

                    if studio.segmentation.is_some() {
                        ui.add_space(8.0);
                        let qa_opt = studio.pipeline.layer_qa.clone();
                        ui.horizontal(|ui| {
                            ui.label("揭层偏移");
                            if ui.add_enabled(!busy, egui::Slider::new(&mut studio.pipeline.peel_shift_px, 1..=64).suffix(" px")).changed() {
                                studio.peel_px = studio.pipeline.peel_shift_px as f32;
                                studio.invalidate_composite_only();
                            }
                        });
                        if qa_opt.as_ref().is_none_or(|qa|qa.peel_test_shift_px != studio.pipeline.peel_shift_px as u32) {
                            ui.colored_label(theme::status_warn(), "图层或偏移已变化，请重新验缝");
                        }
                        let mut refresh_peel = false;
                        let mut compile_layers_now = false;
                        theme::card_frame().show(ui, |ui| {
                            ui.horizontal(|ui| {
                                ui.label(
                                    RichText::new(lang.pick(
                                        "图层覆盖与接缝",
                                        "LayerIR & Peel-Test QA",
                                    ))
                                    .size(12.0)
                                    .strong(),
                                );
                                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                                    if let Some(qa) = &qa_opt {
                                        let ok = qa.contract_passed && qa.peel_test_passed && qa.peel_test_shift_px == studio.pipeline.peel_shift_px as u32;
                                        theme::badge(
                                            ui,
                                            if ok { "PASS" } else { "CHECK" },
                                            if ok { theme::status_ok() } else { theme::status_warn() },
                                            if ok { theme::status_ok_bg() } else { theme::status_warn_bg() },
                                        );
                                    }
                                });
                            });
                            if let Some(qa) = &qa_opt {
                                ui.add_space(3.0);
                                ui.horizontal_wrapped(|ui| {
                                    theme::status_pill(
                                        ui,
                                        Some(qa.coverage_ratio >= 0.95),
                                        &format!("覆盖 {:.1}%", qa.coverage_ratio * 100.0),
                                    );
                                    if let Some(psnr) = qa.recompose_psnr_db {
                                        theme::status_pill(
                                            ui,
                                            Some(psnr >= 26.0),
                                            &format!("还原 {:.1} dB", psnr),
                                        );
                                    }
                                    theme::status_pill(
                                        ui,
                                        Some(qa.peel_test_passed),
                                        &format!(
                                            "左右移 {}px 最大缺口 {:.1}%",
                                            qa.peel_test_shift_px,
                                            qa.peel_test_max_exposed_hole_ratio.max(qa.peel_test_exposed_hole_ratio) * 100.0
                                        ),
                                    );
                                    theme::status_pill(
                                        ui,
                                        Some(qa.hidden_part_count >= 2),
                                        &format!("隐藏补全 {} 层", qa.hidden_part_count),
                                    );
                                });
                                for issue in qa.issues.iter().take(2) {
                                    ui.label(
                                        RichText::new(format!("• {issue}"))
                                            .size(10.0)
                                            .color(theme::status_warn()),
                                    );
                                }
                            }
                            ui.add_space(4.0);
                            ui.horizontal(|ui| {
                                if ui
                                    .add_enabled(
                                        !busy,
                                        egui::Button::new("重新验缝").small(),
                                    )
                                    .on_hover_text("按当前偏移检查前发和袖口下的补画，编译时使用同一偏移")
                                    .clicked()
                                {
                                    refresh_peel = true;
                                }
                                if ui
                                    .add_enabled(
                                        !busy,
                                        theme::outline_btn("编译模型", !busy).small(),
                                    )
                                    .on_hover_text("用当前图层生成模型包，包含 .model3、.moc3、.physics3 和 .vtube")
                                    .clicked()
                                {
                                    compile_layers_now = true;
                                }
                            });
                        });
                        if refresh_peel && let Some(seg) = studio.segmentation.clone() {
                            studio.pipeline.layer_qa = Some(crate::pipeline_bridge::compute_layer_qa_fast(
                                &seg, None, studio.pipeline.peel_shift_px as u32));
                            studio.status = format!("已复检图层接缝 · 偏移 {} px", studio.pipeline.peel_shift_px);
                        }
                        if compile_layers_now {
                            studio.start_compile_current_layers(ctx, false);
                        }
                    }

                    ui.add_space(8.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(
                            RichText::new(lang.pick("下一步", "Next Step & Auto Delivery"))
                                .size(12.5)
                                .strong(),
                        );
                        ui.add_space(4.0);
                        let has_layers = studio.segmentation.is_some();
                        let can_auto = !busy && (studio.image.is_some() || has_layers);
                        if ui
                            .add_enabled(
                                can_auto,
                                theme::primary_btn(
                                    lang.pick(
                                        "一键生成模型包",
                                        "⚡ One-Click Full Auto Live2D",
                                    ),
                                    can_auto,
                                )
                                .min_size(egui::vec2(ui.available_width(), 32.0)),
                            )
                            .on_hover_text("已有图层时直接使用当前分层。仅有立绘时先自动分层补画，再生成网格、绑定和物理效果")
                            .clicked()
                        {
                            if has_layers {
                                studio.start_compile_current_layers(ctx, true);
                            } else {
                                studio.start_full_auto_pipeline(ctx, true);
                            }
                        }
                        ui.add_space(4.0);
                        if ui
                            .add(
                                theme::outline_btn(
                                    lang.pick("下一步：网格与绑定精修 →", "Next: Rig & Mesh →"),
                                    true,
                                )
                                .min_size(egui::vec2(ui.available_width(), 28.0)),
                            )
                            .on_hover_text("Ctrl+2 · 调整九个方向的转头效果，检查网格与物理表现")
                            .clicked()
                        {
                            studio.stage = Stage::Rig;
                        }
                        ui.add_space(4.0);
                        if ui
                            .add_enabled(
                                !busy,
                                egui::Button::new(lang.pick(
                                    "导出 PSD / 模型包 (Ctrl+E)",
                                    "Export PSD / Pack (Ctrl+E)",
                                ))
                                .min_size(egui::vec2(ui.available_width(), 26.0)),
                            )
                            .on_hover_text(if has_layers {
                                "选择导出模型包、分层 PSD、图层清单或 PNG"
                            } else {
                                "请先完成分层，再导出模型包或分层 PSD"
                            })
                            .clicked()
                        {
                            studio.export_open = true;
                        }
                    });
                });
            });
    }

    // Center Studio Cyclorama Stage + Top Action Pill + Bottom Floating View/Peel Pill
    egui::CentralPanel::default()
        .frame(egui::Frame::new().fill(theme::bg_canvas()).inner_margin(Margin::symmetric(6, 6)))
        .show(ctx, |ui| {
            if !in_retouch && (studio.image.is_some()||studio.segmentation.is_some()||studio.paint.is_some()){theme::floating_pill_frame().show(ui, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.spacing_mut().item_spacing.x = 6.0;
                    ui.checkbox(&mut studio.checkerboard, lang.pick("棋盘底", "Grid"));
                    ui.separator();
                    if ui.small_button("－").clicked() {
                        studio.zoom = (studio.zoom / 1.25).clamp(0.18,12.);
                    }
                    ui.scope(|ui| {
                        ui.spacing_mut().slider_width = 68.0;
                        ui.add(
                            egui::Slider::new(&mut studio.zoom, 0.18..=12.)
                                .logarithmic(true)
                                .custom_formatter(|zoom, _| format!("{:.0}%", zoom * 100.0)),
                        );
                    });
                    if ui.small_button("＋").clicked() {
                        studio.zoom = (studio.zoom * 1.25).clamp(0.18,12.);
                    }
                    if ui
                        .small_button(lang.pick("适应", "Fit"))
                        .on_hover_text("滚轮缩放，拖动画布，中键平移，双击或 Ctrl+0 复位")
                        .clicked()
                    {
                        studio.zoom = 1.0;studio.atelier.pan=egui::Vec2::ZERO;
                    }
                    crate::atelier::backdrop_menu(studio,ui);
                    if studio.segmentation.is_some(){
                        if studio.original_preview.is_some(){ui.toggle_value(&mut studio.atelier.compare,"对照");}
                        if studio.atelier.play_layers.is_some(){
                            if ui.small_button("跳过回放").clicked(){studio.atelier.play_layers=None;}
                        }else if !crate::atelier::reduce_motion(ctx)&&ui.small_button("分层回放").on_hover_text("按图层顺序展开并复合，用于检查归属").clicked(){
                            studio.set_layer_view_mode(crate::LayerViewMode::Composite);
                            studio.atelier.play_layers=Some(ctx.input(|i|i.time));
                        }
                    }
                    ui.separator();
                    let in_paint = studio.paint.is_some();
                    let can_paint = !busy && (studio.image.is_some() || studio.segmentation.is_some());
                    if ui
                        .add_enabled(
                            can_paint,
                            egui::Button::new(if in_paint {
                                lang.pick("退出手绘", "Exit Paint")
                            } else if studio.selected_layer.is_some() {
                                lang.pick("精修当前层", "Paint Layer")
                            } else {
                                lang.pick("手绘精修", "Paint Edit")
                            })
                            .small(),
                        )
                        .on_disabled_hover_text(lang.pick("请先打开一张立绘或图层", "Open an illustration first"))
                        .clicked()
                    {
                        if in_paint {
                            studio.paint = None;
                        } else {
                            studio.start_paint();
                        }
                    }
                    let can_segment = !busy && studio.image.is_some();
                    let seg_label = if studio.manifest.is_some()
                        && EnvProbe::runtime_found(&studio.runtime)
                    {
                        lang.pick("拆分部件", "Split Parts")
                    } else {
                        lang.pick("拆分部件", "Split Parts")
                    };
                    if ui
                        .add_enabled(can_segment, theme::outline_btn(seg_label, can_segment).small())
                        .on_disabled_hover_text(lang.pick(
                            "请先打开一张立绘（PNG/JPG）",
                            "Open a portrait image (PNG/JPG) first",
                        ))
                        .clicked()
                    {
                        studio.start_segmentation(ctx);
                    }
                    if ui
                        .add_enabled(
                            !busy,
                            egui::Button::new(lang.pick("导入模型", "Import")).small(),
                        )
                        .on_hover_text(lang.pick("导入外部模型包", "Import external model pack"))
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::ImportModelPack);
                    }
                });
            });
            }
            ui.add_space(4.);
            if let Some(panel)=studio.retouch.as_mut(){
                let action=panel.show(ui,port);
                if !panel.open{studio.retouch=None;}
                if let Some(act)=action{studio.apply_retouch(ctx,act);}
                return;
            }
            if studio.generation.working(){
                ui.horizontal_wrapped(|ui|{
                    if !crate::atelier::reduce_motion(ctx){ui.spinner();}
                    ui.label(studio.generation.status_line());
                });
            }
            if let Some(editor) = &mut studio.paint {
                match editor.show(ui) {
                    paint::Outcome::Apply if !busy => {
                        if let Err(error) = studio.apply_paint(ctx) {
                            studio.error = Some(error.to_string());
                        }
                    }
                    paint::Outcome::Cancel => studio.paint = None,
                    paint::Outcome::Editing | paint::Outcome::Apply => {}
                }
                return;
            }

            let has_seg = studio.segmentation.is_some();
            let bottom_bar_h = if has_seg { 46.0 } else { 0.0 };
            let mut next_zoom = studio.zoom;
            let checkerboard = studio.checkerboard;
            let stage_size = egui::vec2(
                ui.available_width().max(120.0),
                (ui.available_height() - bottom_bar_h).max(160.0),
            );
            if studio.preview(ctx).is_none() {
                draw_empty_canvas(studio, ctx, ui, busy);
                return;
            }
            let Some(texture) = studio.preview(ctx) else {
                return;
            };
            let tex_id = texture.id();
            let original = texture.size_vec2();
            let (rect,resp)=ui.allocate_exact_size(stage_size,egui::Sense::click_and_drag());
            let a=&mut studio.atelier;
            crate::atelier::navigate(ctx,&resp,&mut a.pan,&mut next_zoom,!studio.split_mode);
            let bounds=if studio.show_source||!has_seg{a.source_box}else if studio.layer_view_mode==crate::LayerViewMode::SelectedOnly{a.solo_box}else{a.composite_box};
            let image_rect=crate::atelier::fit(rect.shrink(15.),original,bounds,next_zoom,a.pan);
            let size=image_rect.size();
            let stage_painter=ui.painter_at(rect);
            crate::atelier::background(&stage_painter,rect,studio.settings.atelier.backdrop);
            let painter=ui.painter_at(rect.intersect(image_rect));
            if checkerboard&&image_rect.intersects(rect){theme::draw_checkerboard(&painter,image_rect.intersect(rect),12.);}
            let time=ctx.input(|i|i.time);
            if let Some(start)=a.play_layers&&time-start<3.2&&let Some(seg)=&studio.segmentation&&!studio.split_mode&&!crate::atelier::reduce_motion(ctx){
                studio.live_preview.sync_segmentation(ctx,seg);
                studio.live_preview.reveal(&stage_painter,image_rect,((time-start)/3.2) as f32);
                crate::atelier::repaint(ctx);
            }else{
                a.play_layers=None;
                painter.image(tex_id,image_rect,egui::Rect::from_min_max(egui::Pos2::ZERO,egui::pos2(1.,1.)),Color32::WHITE);
                if a.compare&&!studio.show_source&&!studio.split_mode&&let Some(tex)=&studio.original_preview{
                    crate::atelier::compare(ui,rect,image_rect,tex,&mut a.divider,true);
                }
            }
            if studio.split_mode{
                        if resp.drag_started_by(egui::PointerButton::Primary){studio.split_drag=ctx.input(|i|i.pointer.press_origin()).filter(|p|image_rect.contains(*p));}
                        if let (Some(start),Some(end))=(studio.split_drag,resp.interact_pointer_pos()){
                            let rect=egui::Rect::from_two_pos(start,end).intersect(image_rect);
                            painter.rect_stroke(rect,1.,Stroke::new(2.0_f32,theme::accent_coral()),egui::StrokeKind::Inside);
                            if resp.drag_stopped() && rect.width()>2. && rect.height()>2.{
                                let lo=(rect.min-image_rect.min)/size;let hi=(rect.max-image_rect.min)/size;
                                studio.split_request=Some([lo.x,lo.y,hi.x,hi.y]);
                            }
                        }
                        if resp.drag_stopped(){studio.split_drag=None;}
                    }
                    if matches!(
                        studio.layer_view_mode,
                        crate::LayerViewMode::PeelShift | crate::LayerViewMode::Explode25D
                    ) {
                        stage_painter.rect_stroke(
                            image_rect,
                            CornerRadius::same(4),
                            Stroke::new(1.2_f32, theme::accent_coral()),
                            egui::StrokeKind::Outside,
                        );
                        let tag = if studio.layer_view_mode == crate::LayerViewMode::Explode25D {
                            format!("分层展开 · 偏移 {:.0}px", studio.peel_px)
                        } else {
                            format!("查看接缝 · 选中层偏移 +{:.0}px 检查遮挡补全", studio.peel_px)
                        };
                        stage_painter.text(
                            egui::pos2(rect.left() + 14.0, rect.top() + 14.0),
                            egui::Align2::LEFT_TOP,
                            tag,
                            egui::FontId::proportional(11.5),
                            theme::accent_coral(),
                        );
                    }
            studio.zoom = next_zoom;

            // Floating Bottom-Center View & 2.5D Peel Pill (Spatial Atelier Signature Bar)
            if has_seg {
                ui.add_space(5.0);
                ui.horizontal(|ui| {
                    let cur_mode = studio.layer_view_mode;
                    theme::floating_pill_frame().show(ui, |ui| {
                        ui.horizontal(|ui| {
                            ui.spacing_mut().item_spacing.x = 4.0;
                            for (mode, zh, en) in [
                                (crate::LayerViewMode::Source, "原图", "Source"),
                                (crate::LayerViewMode::Composite, "合成", "Composite"),
                                (crate::LayerViewMode::SelectedOnly, "单层", "Layer"),
                                (crate::LayerViewMode::PeelShift, "查看接缝", "Peel"),
                                (crate::LayerViewMode::Explode25D, "分层展开", "2.5D"),
                            ] {
                                let enabled = match mode {
                                    crate::LayerViewMode::Source => studio.image.is_some(),
                                    crate::LayerViewMode::SelectedOnly => {
                                        studio.selected_layer.is_some()
                                    }
                                    _ => true,
                                };
                                let active = cur_mode == mode;
                                let fill = if active {
                                    theme::accent_coral()
                                } else {
                                    Color32::TRANSPARENT
                                };
                                let fg = if active {
                                    theme::palette().accent_coral_ink
                                } else if enabled {
                                    theme::text_secondary()
                                } else {
                                    theme::palette().text_disabled
                                };
                                if ui
                                    .add_enabled(
                                        enabled,
                                        egui::Button::new(
                                            RichText::new(lang.pick(zh, en))
                                                .size(11.0)
                                                .strong()
                                                .color(fg),
                                        )
                                        .fill(fill)
                                        .stroke(Stroke::NONE)
                                        .corner_radius(CornerRadius::same(10)),
                                    )
                                    .clicked()
                                {
                                    studio.set_layer_view_mode(mode);
                                }
                            }
                            if matches!(
                                studio.layer_view_mode,
                                crate::LayerViewMode::PeelShift | crate::LayerViewMode::Explode25D
                            ) {
                                ui.separator();
                                ui.scope(|ui| {
                                    ui.spacing_mut().slider_width = 86.0;
                                    if ui
                                        .add(
                                            egui::Slider::new(&mut studio.peel_px, 1.0..=64.0).integer()
                                                .custom_formatter(|v, _| format!("+{v:.0}px")),
                                        )
                                        .changed()
                                    {
                                        if studio.layer_view_mode == crate::LayerViewMode::PeelShift {
                                            studio.pipeline.peel_shift_px = studio.peel_px as i32;
                                        }
                                        studio.invalidate_composite_only();
                                    }
                                });
                            }
                        });
                    });
                });
            }
        });
    if let Some(area)=studio.split_request.take(){studio.split_selected(Some(area));}
    if save_production {
        studio.start_production_adopt(ctx, port);
    }
    if let Some(idx) = open_paint_layer {
        studio.start_paint_layer(idx);
    }
    if open_retouch {
        studio.open_retouch();
    }
    if run_image_check {
        studio.run_image_check();
    }
    if run_split_parts {
        studio.start_segmentation(ctx);
    }
}

fn draw_empty_canvas(studio:&mut Studio,ctx:&egui::Context,ui:&mut egui::Ui,busy:bool){
    let rect=ui.available_rect_before_wrap();
    theme::draw_atelier_stage_bg(ui.painter(),rect,true);
    if !crate::atelier::reduce_motion(ctx)
        && let Some((texture,step,total,local)) = studio.generation.sampling_preview()
        && rect.width() > 220. && rect.height() > 210.
    {
        let edge = 256_f32.min(rect.width()-32.).min(rect.height()-106.);
        let size = texture.size_vec2();
        let size = size * (edge / size.x.max(size.y).max(1.));
        ui.vertical_centered(|ui| {
            ui.add_space(((rect.height() - size.y - 94.) * 0.5).max(4.));
            ui.heading(if local { "局部重绘中" } else { "角色生成中" });
            ui.add_space(10.);
            ui.add(egui::Image::new(texture).fit_to_exact_size(size).corner_radius(8.));
            ui.add_space(6.);
            ui.label(format!("采样预览　{step} / {total} 步"));
            ui.small("完成后可在候选区对比和采用");
        });
        return;
    }
    ui.vertical_centered(|ui|{
        ui.add_space((rect.height()*0.46-68.).max(8.));
        let making=studio.show_generator&&studio.settings.show_right_panel;
        ui.heading(if making{"角色画布"}else{"从哪里开始？"});
        ui.add_space(8.);
        ui.label(RichText::new(if making{"在右侧描述角色，或拖入参考图片"}else{"导入已有立绘，或从文字描述开始"}).color(theme::text_secondary()));
        ui.add_space(17.);
        if !making&&ui.add(theme::primary_button("生成新素材").min_size(egui::vec2(154.,35.))).clicked(){
            studio.show_generator=true;studio.settings.show_right_panel=true;
        }
        ui.add_space(6.);
        if ui.add_enabled(!busy,egui::Button::new("导入图片").min_size(egui::vec2(154.,32.))).clicked(){studio.choose_path(ctx,PathAction::Image);}
        if ui.add_enabled(!busy,egui::Button::new("导入分层文件").min_size(egui::vec2(154.,32.))).clicked(){studio.choose_path(ctx,PathAction::ImportPsd);}
    });
}

pub fn draw_settings_modal(
    studio: &mut Studio,
    ctx: &egui::Context,
    port: u16,
    settings_dirty: &mut bool,
) {
    if !studio.compliance_open {
        return;
    }
    theme::draw_modal_scrim(ctx);
    let lang = studio.settings.lang;
    let mut visible = studio.compliance_open;
    egui::Window::new(lang.pick(
        "设置 · 引擎 · 下载 · 诊断 · 合规 · 帮助",
        "Settings · Engines · Downloads · Diagnostics · Compliance · Help",
    ))
    .open(&mut visible)
    .collapsible(false)
    .frame(theme::modal_window_frame())
    .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
    .default_width(780.0)
    .default_height(560.0)
    .vscroll(true)
    .show(ctx, |ui| {
        ui.horizontal_wrapped(|ui| {
            ui.spacing_mut().item_spacing.x = 5.0;
            for (tab, zh, en) in [
                (SettingsTab::Engine, "引擎与密钥", "Engines & Keys"),
                (SettingsTab::Downloads, "模型与组件", "Models & Runtimes"),
                (SettingsTab::Diagnostics, "系统体检", "Diagnostics"),
                (SettingsTab::Compliance, "合规与隐私", "Compliance"),
                (SettingsTab::Help, "帮助与快捷键", "Help & Shortcuts"),
                (SettingsTab::Voice, "音频驱动", "Audio Driver"),
                (SettingsTab::LegacyApi, "本机 API 调试", "Local API Debug"),
            ] {
                if theme::segmented_tab(ui, studio.settings_tab == tab, lang.pick(zh, en)).clicked()
                {
                    studio.settings_tab = tab;
                }
            }
        });
        ui.separator();
        ui.add_space(4.0);

        match studio.settings_tab {
            SettingsTab::Engine => {
                studio.settings_center.draw_engine_settings(ui, ctx, port);
                #[cfg(windows)]
                if let Some(tray) = &mut studio.tray {
                    ui.add_space(6.0);
                    theme::card_frame().show(ui, |ui| {
                        ui.label(RichText::new("桌面托盘行为").size(12.5).strong());
                        tray.options(ui);
                    });
                }
            }
            SettingsTab::Downloads => {
                studio
                    .settings_center
                    .draw_downloads_and_capabilities(ui, ctx, port);
            }
            SettingsTab::Diagnostics => {
                studio
                    .settings_center
                    .draw_structured_diagnostics(ui, ctx, port);
                ui.add_space(6.0);
                studio.diagnostics.draw_diagnostics_inline(
                    ui,
                    ctx,
                    port,
                    &studio.runtime,
                    &mut studio.env_probe,
                );
            }
            SettingsTab::Compliance => {
                compliance::draw_compliance_content(
                    ui,
                    lang,
                    &mut studio.settings.consent,
                    settings_dirty,
                );
            }
            SettingsTab::Help => {
                studio.settings_center.draw_help_center(ui, ctx, lang);
            }
            SettingsTab::Voice => {
                theme::card_frame().show(ui, |ui| {
                    studio
                        .tools
                        .voice_controls(ui, &studio.settings.consent);
                });
            }
            SettingsTab::LegacyApi => {
                theme::card_frame().show(ui, |ui| {
                    ui.label(
                        RichText::new(lang.pick(
                            "本机接口调试（127.0.0.1）仅返回 JSON 数据",
                            "Local 127.0.0.1 headless API sidecar inspector (pure JSON, zero local Web UI):",
                        ))
                        .size(11.5)
                        .color(theme::text_muted()),
                    );
                    ui.add_space(6.0);
                    for group in [
                        "项目与作品",
                        "角色与创作",
                        "素材与分层",
                        "建模与交付",
                        "面捕与语音",
                        "任务中心",
                        "设置与诊断",
                    ] {
                        ui.collapsing(group, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                studio.compatibility.operations(ui, group, |_| true);
                            });
                        });
                    }
                });
            }
        }
    });
    studio.compliance_open = visible;
}

pub fn draw_export_modal(studio: &mut Studio, ctx: &egui::Context, busy: bool) {
    if !studio.export_open {
        return;
    }
    theme::draw_modal_scrim(ctx);
    let lang = studio.settings.lang;
    let has_layers = studio.segmentation.is_some();
    let can_compile = !busy && (studio.image.is_some() || has_layers);
    let can_export = !busy && has_layers;
    let can_save = !busy && (studio.image.is_some() || has_layers);
    let mut visible = studio.export_open;
    let mut close_now = false;
    let mut start_compile = false;
    let mut launch_pet = false;
    egui::Window::new(lang.pick("导出模型与素材", "Export & Deployable Live2D Delivery"))
        .open(&mut visible)
        .collapsible(false)
        .frame(theme::modal_window_frame())
        .anchor(egui::Align2::CENTER_CENTER, [0.0, 0.0])
        .default_width(540.0)
        .show(ctx, |ui| {
            theme::card_frame().show(ui, |ui| {
                ui.label(
                    RichText::new(lang.pick(
                        "① 模型包（.model3.json、.moc3、.physics3、.vtube、动作与表情）",
                        "1. Full-Auto Deployable Live2D Bundle (.model3 + .moc3 + .physics3 + .vtube):",
                    ))
                    .size(12.0)
                    .strong()
                    .color(theme::text_primary()),
                );
                ui.add_space(6.0);
                if ui
                    .add_enabled(
                        can_compile,
                        theme::primary_btn(
                            lang.pick(
                                "生成模型包",
                                "⚡ Compile Deployable Live2D Model Now",
                            ),
                            can_compile,
                        )
                        .min_size(egui::vec2(ui.available_width(), 34.0)),
                    )
                    .clicked()
                {
                    start_compile = true;
                    close_now = true;
                }
                if let Some(report) = &studio.pipeline.last_build {
                    studio.pipeline.draw_readiness(ui);
                    if crate::motion_review::button(ui,&mut studio.atelier.review,report){close_now=true;}
                    if ui.button("查看成品网格与绑定").on_hover_text("读取上一次导出的绑定快照，仅供检查").clicked() {
                        studio.inspection.open(ctx,report.model3_json.clone().into());
                        close_now=true;
                    }
                    ui.add_space(6.0);
                    egui::Frame::new()
                        .fill(theme::bg_elevated())
                        .stroke(Stroke::new(1.0_f32, theme::border_subtle()))
                        .corner_radius(CornerRadius::same(6))
                        .inner_margin(Margin::same(8))
                        .show(ui, |ui| {
                            ui.horizontal_wrapped(|ui| {
                                theme::status_pill(
                                    ui,
                                    Some(report.native_25d_ready),
                                    "内置 2.5D 运行时就绪",
                                );
                                theme::status_pill(
                                    ui,
                                    Some(report.moc3_written),
                                    &format!(".moc3 {} KB", report.moc3_bytes / 1024),
                                );
                                theme::status_pill(
                                    ui,
                                    Some(report.cubism_runtime_ready),
                                    if report.cubism_runtime_ready {
                                        "模型运行库已验证"
                                    } else {
                                        "模型运行库待验证"
                                    },
                                );
                            });
                            ui.label(
                                RichText::new(format!(
                                    "{} · {} 层 / {} 顶点 / {} 三角 / {} 参数 / {} 物理链",
                                    report.character_name,
                                    report.layer_count,
                                    report.total_vertices,
                                    report.total_triangles,
                                    report.parameter_count,
                                    report.physics_settings_count
                                ))
                                .size(11.0)
                                .color(theme::text_secondary()),
                            );
                            ui.label(
                                RichText::new(format!("模型文件 {}", report.model3_json))
                                    .size(10.0)
                                    .color(theme::text_muted()),
                            );
                            ui.add_space(4.0);
                            if ui
                                .add(theme::outline_btn("↗ 直出系统桌面透明桌宠", true).small())
                                .clicked()
                            {
                                launch_pet = true;
                                close_now = true;
                            }
                        });
                }
                ui.separator();
                ui.label(
                    RichText::new(lang.pick(
                        "② 可编辑素材（PSD、图层数据、绑定清单与 PNG）",
                        "2. Cubism 5.3 / External Editor Assets (PSD + LayerIR + Rig Manifest + PNG):",
                    ))
                    .size(11.5)
                    .color(theme::text_secondary()),
                );
                ui.add_space(4.0);
                if ui
                    .add_enabled(
                        can_export,
                        theme::outline_btn(
                            lang.pick(
                                "导出全部编辑素材",
                                "Export Editor Pack (RLE PSD + LayerIR + Manifest + PNG)",
                            ),
                            can_export,
                        )
                        .min_size(egui::vec2(ui.available_width(), 30.0)),
                    )
                    .clicked()
                {
                    studio.choose_path(ctx, PathAction::ExportModelPack);
                    close_now = true;
                }
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    let half = (ui.available_width() - 6.0) * 0.5;
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("分层 PSD (RLE)", "Layered PSD (RLE)"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::ExportPsd);
                        close_now = true;
                    }
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("PNG 图层包", "PNG Layer Pack"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::Export);
                        close_now = true;
                    }
                });
                ui.horizontal(|ui| {
                    let half = (ui.available_width() - 6.0) * 0.5;
                    if ui
                        .add_enabled(
                            can_export,
                            egui::Button::new(lang.pick("图层数据与清单", "LayerIR + Manifest"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.export_layer_ir_and_manifest();
                        close_now = true;
                    }
                    if ui
                        .add_enabled(
                            can_save,
                            egui::Button::new(lang.pick("项目快照 (project.json)", "Project Snapshot"))
                                .min_size(egui::vec2(half, 28.0)),
                        )
                        .clicked()
                    {
                        studio.choose_path(ctx, PathAction::SaveProject);
                        close_now = true;
                    }
                });
                ui.separator();
                ui.label(
                    RichText::new(lang.pick(
                        "本机服务导出（自动绑定模型 ZIP、分组 PSD）",
                        "Local compute sidecar delivery (Auto-Rig Live2D ZIP / Backend Grouped PSD):",
                    ))
                    .size(11.0)
                    .color(theme::text_muted()),
                );
                ui.horizontal_wrapped(|ui| {
                    studio.compatibility.operations(ui, "建模与交付", |path| {
                        matches!(path, "/export/live2d" | "/export/psd")
                    });
                });
            });
        });
    studio.export_open = visible && !close_now;
    if start_compile {
        if has_layers {
            studio.start_compile_current_layers(ctx, true);
        } else {
            studio.start_full_auto_pipeline(ctx, true);
        }
    }
    if launch_pet {
        studio.toggle_floating_desktop_pet(ctx);
    }
}
