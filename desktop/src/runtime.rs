use std::{
    io::{BufRead, BufReader, Read, Write},
    net::{TcpListener, TcpStream},
    process::{Child, Command, Stdio},
    sync::Mutex,
    time::{Duration, Instant},
};
use tauri::{AppHandle, Manager, Url};

#[derive(Default)]
pub struct Runtime {
    process: Mutex<Option<Process>>,
    pub error: Mutex<Option<String>>,
}
struct Process {
    child: Child,
    port: u16,
    secret: String,
    ready: bool,
    #[cfg(windows)]
    _job: std::os::windows::io::OwnedHandle,
}

#[cfg(windows)]
fn job(child: &Child) -> std::io::Result<std::os::windows::io::OwnedHandle> {
    use std::os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle};
    use windows_sys::Win32::System::JobObjects::*;
    // 先纳入作业再写入启动凭据，确保 Go 派生的工作进程属于同一作业。
    unsafe {
        let raw = CreateJobObjectW(std::ptr::null(), std::ptr::null());
        if raw.is_null() {
            return Err(std::io::Error::last_os_error());
        }
        let handle = OwnedHandle::from_raw_handle(raw);
        let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        if SetInformationJobObject(
            raw,
            JobObjectExtendedLimitInformation,
            (&info as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
            std::mem::size_of_val(&info) as u32,
        ) == 0
            || AssignProcessToJobObject(raw, child.as_raw_handle()) == 0
        {
            return Err(std::io::Error::last_os_error());
        }
        Ok(handle)
    }
}
impl Drop for Process {
    fn drop(&mut self) {
        drop(self.child.stdin.take());
        let deadline = Instant::now() + Duration::from_secs(7);
        while Instant::now() < deadline {
            if let Ok(Some(_)) = self.child.try_wait() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}
fn probe(port: u16, pid: u32, secret: &str) -> std::io::Result<bool> {
    let timeout = Duration::from_secs(2);
    let mut stream = TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), timeout)?;
    stream.set_read_timeout(Some(timeout))?;
    stream.set_write_timeout(Some(timeout))?;
    write!(stream,"GET /__desktop/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {secret}\r\nConnection: close\r\n\r\n")?;
    let mut response = String::new();
    stream.take(8192).read_to_string(&mut response)?;
    Ok(valid(&response, pid))
}
fn valid(response: &str, pid: u32) -> bool {
    response
        .split_once("\r\n\r\n")
        .is_some_and(|(headers, body)| {
            headers.starts_with("HTTP/1.1 200 ")
                && body == format!("pygmalion-studio|v{}-go|1|{pid}", env!("CARGO_PKG_VERSION"))
        })
}
// 首次随机分配，随后保留 WebView 存储源。冲突时不接管现有服务，也不切换到空白用户配置。
fn reserve_origin(dir: &std::path::Path) -> Result<TcpListener, String> {
    std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let file = dir.join("studio-origin.port");
    let port = match std::fs::read_to_string(&file) {
        Ok(value) => value
            .trim()
            .parse::<u16>()
            .ok()
            .filter(|p| *p >= 1024)
            .ok_or("工作室本地端口配置无效")?,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => 0,
        Err(e) => return Err(e.to_string()),
    };
    let socket = TcpListener::bind(("127.0.0.1", port))
        .map_err(|e| format!("工作室本地地址不可用，请检查是否已启动另一实例。{e}"))?;
    if port == 0 {
        let assigned = socket.local_addr().map_err(|e| e.to_string())?.port();
        std::fs::File::create_new(file)
            .and_then(|mut f| write!(f, "{assigned}"))
            .map_err(|e| e.to_string())?;
    }
    Ok(socket)
}
#[test]
fn stable_origin() {
    let dir = std::env::temp_dir().join(uuid::Uuid::new_v4().to_string());
    let first = reserve_origin(&dir).unwrap();
    let addr = first.local_addr().unwrap();
    assert!(reserve_origin(&dir).is_err());
    drop(first);
    assert_eq!(reserve_origin(&dir).unwrap().local_addr().unwrap(), addr);
    std::fs::remove_file(dir.join("studio-origin.port")).unwrap();
    std::fs::remove_dir(dir).unwrap();
}
impl Runtime {
    pub fn origin(&self) -> Result<Url, String> {
        let guard = self.process.lock().unwrap();
        let p = guard
            .as_ref()
            .filter(|p| p.ready)
            .ok_or("工作室服务尚未就绪")?;
        Url::parse(&format!("http://127.0.0.1:{}", p.port)).map_err(|e| e.to_string())
    }
    pub fn shutdown(&self) {
        let owned = self.process.lock().unwrap().take();
        drop(owned);
    }
    pub fn start(&self, app: &AppHandle) -> Result<(), String> {
        let binary = super::find_go_binary(app).ok_or("缺少已打包的工作室核心，请修复安装。")?;
        let dir = app.path().app_data_dir().map_err(|e| e.to_string())?;
        let listener = reserve_origin(&dir)?;
        let port = listener.local_addr().map_err(|e| e.to_string())?.port();
        let secret = format!(
            "{}{}",
            uuid::Uuid::new_v4().simple(),
            uuid::Uuid::new_v4().simple()
        );
        let acl=serde_json::json!({"identifier":"managed-studio","windows":["main","pet-*"],"remote":{"urls":[format!("http://127.0.0.1:{port}/*")]},"permissions":["core:default"]}).to_string();
        app.add_capability(acl.as_str())
            .map_err(|e| e.to_string())?;
        let mut command = Command::new(&binary);
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        command
            .args([
                "-desktop-managed",
                "-host",
                "127.0.0.1",
                "-port",
                &port.to_string(),
            ])
            .env_remove("LIVE2D_PPROF")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped());
        if !cfg!(debug_assertions) {
            command.current_dir(binary.parent().unwrap());
        }
        drop(listener);
        let mut child = command.spawn().map_err(|e| e.to_string())?;
        #[cfg(windows)]
        let handle = job(&child).map_err(|e| {
            let _ = child.kill();
            let _ = child.wait();
            e.to_string()
        })?;
        let stdout = child.stdout.take().unwrap();
        let mut process = Process {
            child,
            port,
            secret: secret.clone(),
            ready: false,
            #[cfg(windows)]
            _job: handle,
        };
        writeln!(process.child.stdin.as_mut().unwrap(), "{secret}").map_err(|e| e.to_string())?;
        let pid = process.child.id();
        *self.process.lock().unwrap() = Some(process);
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let marker = format!("PYGMALION_READY:{port}");
            for line in BufReader::new(stdout).split(b'\n').map_while(Result::ok) {
                if String::from_utf8_lossy(&line).trim() == marker {
                    let _ = tx.send(());
                }
            }
        });
        let app = app.clone();
        std::thread::spawn(move || {
            let runtime = app.state::<Runtime>();
            let announced = rx.recv_timeout(Duration::from_secs(30)).is_ok();
            let mut failures = 0;
            loop {
                let ok = announced && probe(port, pid, &secret).unwrap_or(false);
                let mut guard = runtime.process.lock().unwrap();
                let Some(p) = guard.as_mut() else { return };
                let status = p.child.try_wait();
                failures = if ok { 0 } else { failures + 1 };
                if !matches!(status, Ok(None)) || !announced || failures >= 3 {
                    let message = match status {
                        Ok(Some(code)) => {
                            format!("工作室核心已退出（{code}）。请检查 backend.log 后重启。")
                        }
                        _ => "核心启动超时或身份、版本、健康检查失败。请检查安装和 backend.log。"
                            .into(),
                    };
                    *runtime.error.lock().unwrap() = Some(message.clone());
                    let owned = guard.take();
                    drop(guard);
                    for window in app.webview_windows().values() {
                        let _ = window.eval(format!(
                            "document.title='核心已停止'; window.alert({});",
                            serde_json::to_string(&message).unwrap()
                        ));
                    }
                    drop(owned);
                    return;
                }
                p.ready = ok;
                drop(guard);
                std::thread::sleep(Duration::from_secs(if ok { 4 } else { 1 }));
            }
        });
        Ok(())
    }
}
#[tauri::command]
pub fn enter_studio(
    window: tauri::WebviewWindow,
    state: tauri::State<Runtime>,
) -> Result<(), String> {
    if window.label() != "main" || !super::launcher(&window.url().map_err(|e| e.to_string())?) {
        return Err("仅允许启动页进入工作台".into());
    }
    let base = state.origin()?;
    let (port, secret) = {
        let guard = state.process.lock().unwrap();
        let p = guard.as_ref().ok_or("核心已退出")?;
        (p.port, p.secret.clone())
    };
    let mut cookie = tauri::webview::Cookie::new(format!("pygmalion_{port}"), secret);
    cookie.set_domain("127.0.0.1");
    cookie.set_path("/");
    cookie.set_http_only(true);
    window.set_cookie(cookie).map_err(|e| e.to_string())?;
    window
        .navigate(base.join("/studio").unwrap())
        .map_err(|e| e.to_string())
}
#[test]
fn verify_identity() {
    let r = format!(
        "HTTP/1.1 200 OK\r\n\r\npygmalion-studio|v{}-go|1|42",
        env!("CARGO_PKG_VERSION")
    );
    assert!(valid(&r, 42));
    assert!(!valid(&r, 43));
    assert!(!valid(&r.replace("|1|", "|2|"), 42));
    assert!(!valid("HTTP/1.1 200 OK\r\n\r\n", 42));
}
