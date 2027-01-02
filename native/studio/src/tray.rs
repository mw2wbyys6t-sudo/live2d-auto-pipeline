use eframe::egui;
use tray_icon::{
    Icon, TrayIcon, TrayIconBuilder,
    menu::{Menu, MenuEvent, MenuItem},
};

pub struct Tray {
    _icon: TrayIcon,
    keep_pet: bool,
    exiting: bool,
    events: std::sync::mpsc::Receiver<MenuEvent>,
}

impl Tray {
    pub fn create(ctx: &egui::Context) -> Result<Self, Box<dyn std::error::Error>> {
        let menu = Menu::new();
        let show = MenuItem::with_id("show-studio", "显示工作台", true, None);
        let stop = MenuItem::with_id("stop-pet", "停止桌宠", true, None);
        let quit = MenuItem::with_id("exit-studio", "退出 Pygmalion Studio", true, None);
        menu.append_items(&[&show, &stop, &quit])?;
        let portrait = image::load_from_memory(include_bytes!("../assets/mascot.png"))?;
        let icon = portrait
            .crop_imm(994, 48, 248, 248)
            .thumbnail(32, 32)
            .into_rgba8();
        let icon = TrayIconBuilder::new()
            .with_menu(Box::new(menu))
            .with_tooltip("Pygmalion Studio")
            .with_icon(Icon::from_rgba(icon.into_raw(), 32, 32)?)
            .build()?;
        let ctx = ctx.clone();
        let (send, events) = std::sync::mpsc::channel();
        let _ = MenuEvent::set_event_handler(Some(std::sync::Arc::new(move |event| {
            let _ = send.send(event);
            ctx.request_repaint();
        })));
        Ok(Self {
            _icon: icon,
            keep_pet: crate::window_state::load_keep_pet(),
            exiting: false,
            events,
        })
    }

    pub fn update(&mut self, ctx: &egui::Context, tools: &mut crate::runtime_tools::Tools) -> (bool,bool) {
        for event in self.events.try_iter() {
            match event.id.0.as_str() {
                "show-studio" => {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Minimized(false));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                }
                "stop-pet" => {
                    tools.stop_pet();
                    crate::pet_center::stop_all_hosts();
                }
                "exit-studio" => {
                    self.exiting = true;

                }
                _ => {}
            }
        }
        if !self.exiting
            && self.keep_pet
            && tools.pet_running()
            && ctx.input(|input| input.viewport().close_requested())
        {
            ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
            return (true,false);
        }
        (false,std::mem::take(&mut self.exiting))
    }

    pub fn options(&mut self, ui: &mut egui::Ui) {
        if ui
            .checkbox(&mut self.keep_pet, "关闭主窗口后在托盘保留桌宠")
            .changed()
        {
            crate::window_state::save_keep_pet(self.keep_pet);
        }
    }
}
