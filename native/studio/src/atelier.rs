//! Shared view preferences and transient tools. No view operation edits a project.
use crate::{Stage,theme};
use eframe::egui::*;
use serde::{Deserialize,Serialize};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum Mode { Automatic, #[default] Assisted, Professional }
impl Mode {
    pub fn label(self)->&'static str { match self {
        Self::Automatic=>"自动制作",Self::Assisted=>"辅助创作",Self::Professional=>"专业编辑"
    }}
}
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Serialize, Deserialize)]
pub enum Pace { Quality, #[default] Balanced, Eco, Still }
impl Pace {
    fn label(self)->&'static str { match self {
        Self::Quality=>"精细",Self::Balanced=>"均衡",Self::Eco=>"节能",Self::Still=>"减少动效"
    }}
    pub fn edge(self)->u32 { match self {Self::Quality=>2400,Self::Eco=>800,_=>1440} }
}
#[derive(Clone, Debug, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Preferences {
    pub mode:Mode, pub pace:Pace, pub backdrop:u8, pub quiet:bool,
    pub full_body:bool,
    pub skip_motion_check:bool,
}
fn pace(ctx:&Context)->Pace{ctx.data(|d|d.get_temp(Id::new("atelier.pace")).unwrap_or_default())}
pub fn reduce_motion(ctx:&Context)->bool{matches!(pace(ctx),Pace::Still)}
pub fn repaint(ctx:&Context) {
    let ms=match pace(ctx) {Pace::Quality=>16,Pace::Balanced=>30,Pace::Eco=>58,Pace::Still=>65};
    ctx.request_repaint_after(std::time::Duration::from_millis(ms));
}
#[derive(Default)]
pub struct Atelier {
    pub pan:Vec2,
    pub selected:std::collections::BTreeSet<usize>,
    pub solo_box:Option<Rect>,
    pub composite_box:Option<Rect>,
    pub source_box:Option<Rect>,
    pub compare:bool, pub divider:f32,
    pub focus:Option<(bool,bool)>,
    pub previous:Option<Stage>,
    pub fullscreen:bool,
    pub preview_pan:Vec2,pub preview_zoom:f32,
    pub preview_face:bool,
    pub play_layers:Option<f64>,
    pub minimized:bool,pub summary:bool,pub error_detail:bool,
    pub review:Option<crate::motion_review::Panel>,
}
impl Atelier{
    pub fn reset(&mut self){
        *self=Self{focus:self.focus,fullscreen:self.fullscreen,previous:self.previous,divider:0.5,preview_zoom:1.,..Default::default()};
    }
}
pub fn shortcuts(st:&mut crate::Studio,ctx:&Context){
    let pref=&st.settings.atelier;
    ctx.data_mut(|d|d.insert_temp(Id::new("atelier.pace"),pref.pace));
    if !st.home&&!matches!(st.stage,Stage::Preview|Stage::Pet){st.atelier.previous=Some(st.stage);}
    if ctx.wants_keyboard_input(){return;}
    if ctx.input(|i|i.key_pressed(Key::F11)||(st.atelier.fullscreen&&i.key_pressed(Key::Escape))){
        st.atelier.fullscreen=!st.atelier.fullscreen;
        ctx.send_viewport_cmd(ViewportCommand::Fullscreen(st.atelier.fullscreen));
    }
    if ctx.input_mut(|i|i.consume_key(Modifiers::COMMAND,Key::Num0)) {
        st.rig.reset_zoom();st.atelier.pan=Vec2::ZERO;st.zoom=1.;st.atelier.preview_pan=Vec2::ZERO;
        st.atelier.preview_zoom=1.;st.atelier.preview_face=false;
    }
}
pub fn menu(st:&mut crate::Studio,ui:&mut Ui){
    let old=st.settings.atelier.clone();
    let a=&mut st.settings.atelier;
    ui.menu_button(format!("{}  ▾",a.mode.label()),|ui|{
        ui.strong("制作方式");
        for (m,hint) in [(Mode::Automatic,"沿用现有图层，一键完成建模"), (Mode::Assisted,"分步检查、确认和修正"),(Mode::Professional,"展开图层、网格和参数工具")] {
            if ui.selectable_value(&mut a.mode,m,m.label()).on_hover_text(hint).clicked(){
                st.settings.expert_mode=m==Mode::Professional;ui.close();
            }
        }
        ui.checkbox(&mut a.full_body,"验收时检查全身绑定");
        let mut check=!a.skip_motion_check;
        if ui.checkbox(&mut check,"制作后实机复核动作")
            .on_hover_text("自动播放舞步与挥手，保留异常画面。关闭后下次只执行结构检查。")
            .changed(){a.skip_motion_check=!check;}
        ui.separator();ui.strong("预览负载");
        for p in [Pace::Quality,Pace::Balanced,Pace::Eco,Pace::Still]{
            ui.selectable_value(&mut a.pace,p,p.label());
        }
        ui.checkbox(&mut a.quiet,"跳过分层演示");
        ui.weak("预览设置不影响导出分辨率");
    });
    if a.pace!=old.pace{
        st.layer_preview=None;st.composite_preview=None;
        if a.pace==Pace::Still{st.atelier.play_layers=None;}
    }
    if a.mode!=old.mode||a.pace!=old.pace||a.quiet!=old.quiet||a.full_body!=old.full_body||a.skip_motion_check!=old.skip_motion_check {st.persist_settings();}
}
pub fn background(p:&Painter,r:Rect,kind:u8){
    match kind{1=>{p.rect_filled(r,0.,Color32::from_rgb(236,236,239));},2=>{p.rect_filled(r,0.,Color32::from_rgb(24,25,32));},3=>theme::draw_checkerboard(p,r,15.),_=>theme::draw_atelier_stage_bg(p,r,true)}
}
pub fn navigate(ctx:&Context,resp:&Response,pan:&mut Vec2,zoom:&mut f32,drag:bool) {
    let r=resp.rect;
    if resp.hovered(){
        let (dy,scale,pt)=ctx.input(|i|(i.smooth_scroll_delta.y,i.zoom_delta(),i.pointer.hover_pos().unwrap_or(r.center())));
        let old=(*zoom).max(0.1);
        *zoom=(old*scale*(dy*0.0035).exp()).clamp(0.18,12.);
        let anchor=pt-r.center();
        *pan=anchor+(*pan-anchor)*(*zoom/old);
    }
    if (drag&&resp.dragged_by(PointerButton::Primary))||resp.dragged_by(PointerButton::Middle){*pan+=resp.drag_delta();}
    if resp.double_clicked(){*pan=Vec2::ZERO;*zoom=1.;}
    let bound=r.size()*(*zoom*0.5+0.4);
    *pan=pan.clamp(-bound,bound);
}
pub fn alpha_box(img:&image::RgbaImage)->Option<Rect>{
    let (w,h)=img.dimensions();
    let (mut x0,mut y0,mut x1,mut y1)=(w,h,0,0);
    for (x,y,p) in img.enumerate_pixels(){
        if p[3]>7{x0=x0.min(x);x1=x1.max(x+1);y0=y0.min(y);y1=y1.max(y+1);}
    }
    if x1<=x0||y1<=y0 {return None;}
    let wh=vec2(w as f32,h as f32);
    Some(Rect::from_min_max((vec2(x0 as f32,y0 as f32)/wh).to_pos2(),(vec2(x1 as f32,y1 as f32)/wh).to_pos2()))
}
pub fn fit(r:Rect,source:Vec2,bounds:Option<Rect>,zoom:f32,pan:Vec2)->Rect{
    let b=bounds.unwrap_or(Rect::from_min_max(Pos2::ZERO,pos2(1.,1.)));
    let visible=(source*b.size()).max(Vec2::splat(1.));
    let k=(r.width()/visible.x).min(r.height()/visible.y).max(0.01);
    let full=source*(k*zoom);
    Rect::from_min_size(r.center()+pan-full*b.center().to_vec2(),full)
}

pub fn compare(ui:&Ui,area:Rect,frame:Rect,image:&TextureHandle,amount:&mut f32,allow_drag:bool)->bool {
    if *amount<=0.{*amount=0.5;}
    let mut x=lerp(area.x_range(),*amount);
    let r=Rect::from_center_size(pos2(x,area.center().y),vec2(20.,area.height()));
    let resp=ui.interact(r,ui.id().with("source-match"),if allow_drag{Sense::drag()}else{Sense::hover()}).on_hover_cursor(CursorIcon::ResizeHorizontal);
    if resp.dragged()&&let Some(pos)=resp.interact_pointer_pos(){
        *amount=((pos.x-area.left())/area.width()).clamp(0.03,0.97);
        x=lerp(area.x_range(),*amount);
    }
    let p=ui.painter_at(area);
    let left=Rect::from_min_max(area.min,pos2(x,area.bottom()));
    let old=p.with_clip_rect(left);
    old.rect_filled(left,0.,theme::bg_canvas());
    old.image(image.id(),frame,Rect::from_min_max(Pos2::ZERO,pos2(1.,1.)),Color32::WHITE);
    p.vline(x,area.y_range(),Stroke::new(1.4_f32,theme::accent_lavender()));
    p.circle_filled(pos2(x,area.center().y),6.,theme::accent_lavender());
    for (a,title) in [(-1.,"原图"),(1.,"当前")]{
        let badge=Rect::from_center_size(pos2(x+a*33.,area.top()+20.),vec2(50.,22.));
        p.rect_filled(badge,6.,theme::top_bar_bg());p.text(badge.center(),Align2::CENTER_CENTER,title,FontId::proportional(12.),theme::text_primary());
    }
    resp.dragged()
}
pub fn backdrop_menu(st:&mut crate::Studio,ui:&mut Ui){
    let before=st.settings.atelier.backdrop;
    ui.menu_button("背景",|ui|{
        for (n,title) in ["工作室","浅灰","深灰","透明格"].iter().enumerate(){
            if ui.selectable_value(&mut st.settings.atelier.backdrop,n as u8,*title).clicked(){ui.close();}
        }
    });
    if st.settings.atelier.backdrop!=before{st.checkerboard=false;st.persist_settings();}
}
#[cfg(test)]
mod tests{
    use super::*;
    #[test]
    fn margins_do_not_steal_artwork_space(){
        let r=Rect::from_min_size(Pos2::ZERO,vec2(500.,300.));
        let mut img=image::RgbaImage::new(120,400);
        for x in 15..45{for y in 220..320{img.put_pixel(x,y,image::Rgba([100,150,190,255]));}}
        let b=alpha_box(&img).expect("visible content");
        let f=fit(r,vec2(120.,400.),Some(b),1.,Vec2::ZERO);
        assert!((f.height()*b.height()-300.).abs()<0.01);
        assert!((f.min+f.size()*b.center().to_vec2()).distance(r.center())<0.01);
    }
}

pub fn activity(st:&mut crate::Studio,ctx:&Context){
    let running=st.pipeline.is_building();
    if !running&&!st.pipeline.retryable&&!st.atelier.summary{return;}
    TopBottomPanel::top("build_status").frame(Frame::new().fill(theme::bg_surface()).inner_margin(Margin::symmetric(12,6))).show(ctx,|ui|{
        if running{
            let p=&mut st.pipeline;
            let step=p.current_step;
            ui.horizontal_wrapped(|ui|{
                if !reduce_motion(ctx)&&!p.progress_label.starts_with("已暂停"){ui.spinner();}
                ui.strong(format!("制作   {}/{}",step,p.total_steps));
                ui.label(&p.progress_label);
                if let Some(start)=p.started{ui.weak(format!("{} 秒",start.elapsed().as_secs()));}
                if ui.small_button(if st.atelier.minimized{"展开"}else{"收起"}).clicked(){st.atelier.minimized=!st.atelier.minimized;}
                if p.control=="cancel"{ui.weak("将在当前步骤结束后停止");}
                else{
                    if p.control=="pause"{
                        if !p.progress_label.starts_with("已暂停"){ui.weak("等待当前步骤结束");}
                        if ui.small_button("继续").clicked(){p.request("run");}
                    }else if ui.small_button("暂停").on_hover_text("当前步骤写入完成后暂停，最长一小时").clicked(){p.request("pause");}
                    if ui.small_button("停止制作").on_hover_text("在下一步骤开始前停止，保留已完成图层").clicked(){p.request("cancel");}
                }
            });
            if !st.atelier.minimized{
                ui.horizontal_wrapped(|ui|{
                    for (i,name) in ["素材检查","部件与补画","接缝检查","布点与绑定","动作与贴图","核对输出"].iter().enumerate(){
                        let completed=i+1<step as usize;
                        let col=if completed{theme::status_ok()}else if i+1==step as usize{theme::accent_lavender()}else{theme::text_muted()};
                        ui.label(RichText::new(format!("{}  {}",i+1,name)).size(12.).color(col));
                        if i<5 {ui.weak("—");}
                    }
                });
            }
        }else if st.pipeline.retryable{
            ui.horizontal_wrapped(|ui|{
                ui.label(if st.pipeline.control=="cancel"{"已停止，原工程保留"}else{"未完成制作，当前编辑已保留"});
                if ui.add_enabled(st.job.is_none(),Button::new("按当前工程重试")).clicked(){st.start_full_auto_pipeline(ctx,false);}
                if let Some(path)=st.pipeline.recovery_layers()&&st.segmentation.is_none()&&st.job.is_none()&&ui.button("打开已完成图层").clicked(){
                    st.apply_path(ctx,crate::PathAction::Reopen,path);
                }
                if ui.small_button("收起").clicked(){st.pipeline.retryable=false;}
            });
        }else{
            ui.horizontal_wrapped(|ui|{
                if let Some(r)=&st.pipeline.last_build{
                    crate::motion_review::button(ui,&mut st.atelier.review,r);
                    ui.label(format!("{} 层   {} 顶点   {} 变形器   {} 参数   {} 组物理",r.layer_count,r.total_vertices,r.deformer_count,r.parameter_count,r.physics_settings_count));
                }
                if let Some(r)=&st.pipeline.last_build
                    && ui.button("成品网格").on_hover_text("查看刚刚编译的网格、权重和关键形").clicked(){
                    st.inspection.open(ctx,r.model3_json.clone().into());
                }
                if ui.button("检查绑定").clicked(){st.home=false;st.stage=Stage::Rig;st.atelier.summary=false;}
                if ui.button("预览").clicked(){st.home=false;st.stage=Stage::Preview;st.atelier.summary=false;}
                if st.pipeline.delivery_ready()&&ui.button("确认输出").clicked(){st.export_open=true;}
                if ui.small_button("关闭").clicked(){st.atelier.summary=false;}
            });
        }
    });
}
