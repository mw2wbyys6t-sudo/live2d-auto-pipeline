mod pet;
mod runtime;
mod window_state;
use runtime::Runtime;
use std::path::PathBuf;
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindowBuilder};

fn launcher(url: &Url) -> bool {
    matches!(
        (url.scheme(), url.host_str(), url.port()),
        ("tauri", Some("localhost"), None) | ("http" | "https", Some("tauri.localhost"), None)
    )
}
fn find_go_binary(app: &AppHandle) -> Option<PathBuf> {
    let name = if cfg!(windows) {
        "live2d-api.exe"
    } else {
        "live2d-api"
    };
    let mut paths = Vec::new();
    if cfg!(debug_assertions) {
        paths.push(
            PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join("../api")
                .join(name),
        );
    }
    let root = app.path().resource_dir().ok()?;
    paths.extend([
        root.join(name),
        root.join("bin").join(name),
        root.join("resources").join(name),
    ]);
    paths.into_iter().find(|p| p.is_file())
}
#[tauri::command]
fn check_backend(state: tauri::State<Runtime>) -> bool {
    state.origin().is_ok()
}
#[tauri::command]
fn backend_error(state: tauri::State<Runtime>) -> Option<String> {
    state.error.lock().unwrap().clone()
}

#[tauri::command]
fn compose_feedback(
    window: tauri::WebviewWindow,
    recipient: String,
    body: String,
) -> Result<(), String> {
    if window.label() != "main"
        || recipient != option_env!("NEXT_PUBLIC_FEEDBACK_EMAIL").map(str::trim).filter(|s| !s.is_empty()).unwrap_or("2643023410@qq.com")
        || !recipient.contains('@')
        || !recipient
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"@.-_+".contains(&c))
        || body.trim().is_empty()
        || body.len() > 16000
    {
        return Err("请检查反馈邮箱与正文".into());
    }
    #[cfg(windows)]
    {
        use windows_sys::Win32::UI::Shell::ShellExecuteW;
        let mut mail = Url::parse(&format!("mailto:{recipient}")).map_err(|e| e.to_string())?;
        mail.query_pairs_mut()
            .append_pair("subject", "Pygmalion Studio 用户反馈")
            .append_pair("body", &body);
        let wide: Vec<u16> = mail
            .as_str()
            .replace('+', "%20")
            .replacen(
                &format!("mailto:{}", recipient.replace('+', "%20")),
                &format!("mailto:{recipient}"),
                1,
            )
            .encode_utf16()
            .chain([0])
            .collect();
        let null = std::ptr::null();
        if unsafe { ShellExecuteW(std::ptr::null_mut(), null, wide.as_ptr(), null, null, 1) }
            as isize
            > 32
        {
            return Ok(());
        }
    }
    Err("无法打开默认邮件应用，请复制反馈".into())
}
async fn update(app: AppHandle) -> Result<(), String> {
    use tauri_plugin_updater::UpdaterExt;
    let updater = app.updater().map_err(|e| e.to_string())?;
    if let Some(update) = updater.check().await.map_err(|e| e.to_string())? {
        update
            .download_and_install(|_, _| {}, || {})
            .await
            .map_err(|e| e.to_string())?;
        app.state::<Runtime>().shutdown();
        app.restart();
    }
    Ok(())
}
pub fn run() {
    tauri::Builder::default().plugin(tauri_plugin_updater::Builder::new().build())
    .manage(Runtime::default())
    .invoke_handler(tauri::generate_handler![runtime::enter_studio,check_backend,backend_error,compose_feedback,pet::pet_launch,pet::pet_stop,pet::pet_cursor,pet::pet_surfaces,pet::pet_passthrough,pet::pet_drag,pet::pet_move,pet::pet_package])
    .setup(|app|{
        let keep = tauri::menu::CheckMenuItem::with_id(app,"keep-pet","关闭工作室时保留桌宠",true,window_state::keep_pet(app.handle()),None::<&str>)?;
        let menu=tauri::menu::Menu::with_items(app,&[
            &keep,
            &tauri::menu::MenuItem::with_id(app,"show-main","打开工作室",true,None::<&str>)?,
            &tauri::menu::MenuItem::with_id(app,"stop-pets","停止全部桌宠",true,None::<&str>)?,
            &tauri::menu::MenuItem::with_id(app,"update","检查并安装更新（请先保存）",true,None::<&str>)?,
            &tauri::menu::MenuItem::with_id(app,"exit-app","退出全部服务",true,None::<&str>)?,
        ])?;
        let mut tray=tauri::tray::TrayIconBuilder::new().tooltip("Pygmalion Studio").menu(&menu).on_menu_event(move |app,event|match event.id.as_ref(){
            "keep-pet"=>if let Ok(enabled)=keep.is_checked(){if window_state::set_keep_pet(app,enabled).is_err(){let _=keep.set_checked(!enabled);}},
            "show-main"=>if let Some(w)=app.get_webview_window("main"){let _=w.show();let _=w.unminimize();let _=w.set_focus();},
            "stop-pets"=>{let _=pet::pet_stop(app.clone());},
            "update"=>{let handle=app.clone();tauri::async_runtime::spawn(async move {let result=update(handle.clone()).await;if let Some(w)=handle.get_webview_window("main"){let _=w.eval(if result.is_ok(){"alert('当前已是最新版本')"}else{"alert('更新失败，请检查网络和更新签名')"});}});},
            "exit-app"=>app.exit(0),_=>{}
        });
        if let Some(icon)=app.default_window_icon(){tray=tray.icon(icon.clone());}tray.build(app)?;
        let handle=app.handle().clone();
        WebviewWindowBuilder::new(app,"main",WebviewUrl::App("index.html".into())).title("Pygmalion Studio").inner_size(1280.,800.).min_inner_size(800.,600.).center()
        .on_navigation(move|url|launcher(url) || handle.state::<Runtime>().origin().is_ok_and(|base|base.origin()==url.origin()))
        .on_new_window(|_,_|tauri::webview::NewWindowResponse::Deny)
        .initialization_script(r#"window.open=(href)=>{if(href && new URL(href,location.href).origin===location.origin)location.assign(href);return null};document.addEventListener('click',e=>{const a=e.target.closest?.('a[target=_blank],a[target=_new]');if(a){e.preventDefault();window.open(a.href)}},true);"#).build()?;
        if let Some(main)=app.get_webview_window("main"){window_state::restore(&main);}
        let runtime=app.state::<Runtime>();
        if let Err(e)=runtime.start(app.handle()){*runtime.error.lock().unwrap()=Some(e);}
        Ok(())
    })
    .on_window_event(|window,event|{
        if matches!(event,tauri::WindowEvent::Moved(_)|tauri::WindowEvent::CloseRequested{..}){pet::save_position(window);}
        if let tauri::WindowEvent::CloseRequested{api,..}=event{
            if window.label()=="main" {
                window_state::save(window);
                if window_state::keep_pet(window.app_handle()) && window.app_handle().webview_windows().keys().any(|k|k.starts_with("pet-")) {api.prevent_close();let _=window.hide();}
                else {window.app_handle().exit(0);}
            }
        }
    })
    .build(tauri::generate_context!()).expect("无法初始化桌面应用")
    .run(|app,event|if let tauri::RunEvent::Exit=event{app.state::<Runtime>().shutdown();});
}
