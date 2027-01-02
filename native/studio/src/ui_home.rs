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
            if logo(ui,st,48.).on_hover_text("返回待机，保留当前项目").clicked(){st.home=true;}
        });
        ui.add_space(20.);
        if tool(ui,0,lang.pick3("创想工作区","Atelier","制作スタジオ"),!st.home&&!matches!(st.stage,Stage::Pet|Stage::Preview)&&!st.local_library){enter(st);}
        if tool(ui,1,lang.pick3("项目库","Library","ライブラリ"),st.local_library||st.library_hub.open){st.local_library=!st.local_library;if st.local_library{st.characters.open_library();}}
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
        let ready=st.characters.active().is_some()||st.image.is_some()||st.segmentation.is_some();
        ui.vertical_centered(|ui|{
            ui.add_space((r.height()*0.47-148.).max(12.));
            if logo(ui,st,108.).clicked(){enter(st)}
            ui.add_space(20.);
            ui.label(RichText::new("Pygmalion Studio").size(31.).strong());
            ui.add_space(6.);
            ui.label(RichText::new(if ready{format!("{}   ·   已保留当前进度",st.active_character_name())}else{"从一张图开始，创造你的角色".into()}).color(theme::text_secondary()).size(15.));
            ui.add_space(28.);
            if ui.add(theme::primary_button(lang.pick3("新建角色","New Character","新規キャラクター")).min_size(vec2(210.,44.))).clicked(){st.characters.new_dialog();}
            if ready&&ui.button("继续当前角色").clicked(){st.home=false;}
            ui.add_space(8.);
            if ui.link("打开项目库").clicked(){st.characters.open_library();st.local_library=true;}
            crate::characters::home_shortcuts(st,ui);
            if !ready&&let Some(path)=st.recovery.path.clone()&&ui.link("恢复上次本地草稿").clicked(){st.apply_path(ctx,PathAction::OpenProject,path);}
        });
    });
}

pub fn library(st:&mut Studio,ctx:&Context,busy:bool){
    if !st.local_library{return;}
    let mut keep=true;
    let mut close=false;
    Window::new("项目库").id(Id::new("local_library")).open(&mut keep).anchor(Align2::CENTER_CENTER,Vec2::ZERO)
    .collapsible(false).default_width(650.).max_height((ctx.content_rect().height()-100.).max(310.)).vscroll(true).show(ctx,|ui|{
        crate::characters::library_rows(st,ui);
        if !st.local_library{close=true;return;}
        if st.characters.active().is_some() || st.segmentation.is_some() || st.image.is_some(){
            ui.strong(format!("当前角色   ·   {}",st.active_character_name()));
            ui.horizontal_wrapped(|ui| {
                for (title,stage) in [("继续创作",Stage::Create),("调整桌宠",Stage::Pet),("预览角色",Stage::Preview)]{
                    if ui.button(title).clicked(){if stage==Stage::Create{enter(st);}else{st.home=false;st.stage=stage;} close=true;}
                }
                if ui.add_enabled(!busy,Button::new("另存项目")).clicked(){st.choose_path(ctx,PathAction::SaveProject);close=true;}
            });
            ui.separator();
        }
        ui.horizontal(|ui|{
            ui.strong("最近使用");
            if ui.add_enabled(!busy,Button::new("打开本地项目…")).clicked(){st.choose_path(ctx,PathAction::OpenProject);close=true;}
        });
        if let Some(path)=st.recovery.path.clone(){
            if ui.add_enabled(!busy,Button::new("打开最近的自动保存副本")).on_hover_text(path.display().to_string()).clicked(){st.apply_path(ctx,PathAction::OpenProject,path);close=true;}
        }
        if st.recent.is_empty(){ui.weak("打开图片或保存项目后，可以在这里找到它。");}
        for item in st.recent.clone(){
            let name=item.path.file_name().unwrap_or_default().to_string_lossy();
            let name=if name.eq_ignore_ascii_case("project.json"){item.path.parent().and_then(|p|p.file_name()).map_or(name.clone(),|x|x.to_string_lossy())}else{name};
            let exists=item.path.exists();
            let title=if exists{name.into_owned()}else{format!("{name}    ·    文件已移动")};
            if ui.add_enabled(!busy&&exists,Button::new(title).min_size(vec2(ui.available_width(),32.))).on_hover_text(item.path.display().to_string()).clicked(){
                st.home=false;st.apply_path(ctx,item.action,item.path);close=true;break;
            }
        }
        ui.separator();
        ui.horizontal_wrapped(|ui|{
            for (name,tab) in [("作品",LibraryTab::Works),("角色",LibraryTab::Characters),("已存项目",LibraryTab::Projects),("回收站",LibraryTab::Trash)]{
                if ui.button(name).clicked(){st.library_hub.open_tab(tab,ctx,st.compatibility.port());close=true;}
            }
        });
    });
    st.local_library=keep&&!close;
}

pub fn preview(st:&mut Studio,ctx:&Context){
    CentralPanel::default().show(ctx,|ui|{
        ui.horizontal_wrapped(|ui|{
            ui.strong("预览");
            if st.segmentation.is_some(){
                ui.label(st.active_character_name());
                ui.checkbox(&mut st.live_preview.auto_showcase,"自动演示");
                if ui.selectable_label(st.atelier.preview_face,"面部特写").clicked(){st.atelier.preview_face=!st.atelier.preview_face;st.atelier.preview_zoom=1.;st.atelier.preview_pan=Vec2::ZERO;}
                if st.original_preview.is_some(){ui.toggle_value(&mut st.atelier.compare,"对照原图");}
                if st.motion.has_document() && ui.button(if st.motion.is_playing(){"暂停动作"}else{"播放动作"}).clicked(){st.motion.toggle_play();}
                if ui.button("调整桌宠").clicked(){st.stage=Stage::Pet;}
                if ui.button(if st.floating_pet.open{"收起桌宠"}else{"放到桌面"}).clicked(){st.toggle_floating_desktop_pet(ctx);}
            }
            if ui.button("项目库").clicked(){st.local_library=true;}
        });
        ui.horizontal_wrapped(|ui|{
            crate::atelier::backdrop_menu(st,ui);
            if ui.small_button("适应").clicked(){st.atelier.preview_pan=Vec2::ZERO;st.atelier.preview_zoom=1.;st.atelier.preview_face=false;}
            ui.weak("滚轮缩放    拖动平移    双击复位    F11 全屏");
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
