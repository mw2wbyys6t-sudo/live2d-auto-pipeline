use std::{
    io::{BufRead, BufReader, Read, Write},
    net::{TcpListener, TcpStream},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    sync::mpsc,
    time::{Duration, Instant},
};

use crate::{api, recent};

const READY_PREFIX: &str = "PYGMALION_READY:";
const HEALTH_PATH: &str = "/__desktop/health";

/// 托管的后端子进程。Drop 时先关闭 stdin 通知 Go 优雅退出，再按超时等待并强杀。
struct ManagedChild {
    child: Child,
    #[cfg(windows)]
    _job: std::os::windows::io::OwnedHandle,
}

impl Drop for ManagedChild {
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

pub struct Runtime {
    child: Option<ManagedChild>,
    pending: Option<mpsc::Receiver<Result<Ready, String>>>,
    port: u16,
    status: String,
    managed: bool,
}

struct Ready {
    child: ManagedChild,
    port: u16,
    token: String,
}

impl Runtime {
    /// 寻找随包分发的 Go 核心。找不到时退回外部调试模式 127.0.0.1:8080。
    fn find_go_binary() -> Option<PathBuf> {
        if let Some(path) = std::env::var_os("PYGMALION_API_BINARY")
            .filter(|value| !value.is_empty())
        {
            let path = PathBuf::from(path);
            if path.is_file() {
                return Some(path);
            }
        }
        let name = if cfg!(windows) {
            "live2d-api.exe"
        } else {
            "live2d-api"
        };
        let dir = std::env::current_exe().ok()?.parent()?.to_path_buf();
        [
            dir.join(name),
            dir.join("bin").join(name),
            dir.join("resources").join(name),
        ]
        .into_iter()
        .find(|path| path.is_file())
    }

    pub fn start() -> Self {
        api::configure(None);
        let Some(binary) = Self::find_go_binary() else {
            return Self {
                child: None,
                pending: None,
                port: 8080,
                status: "外部调试模式 · 127.0.0.1:8080".into(),
                managed: false,
            };
        };
        let (tx, rx) = mpsc::channel();
        std::thread::spawn(move || {
            let _ = tx.send(launch(&binary));
        });
        Self {
            child: None,
            pending: Some(rx),
            port: 8080,
            status: "正在启动本机核心…".into(),
            managed: false,
        }
    }

    pub fn port(&self) -> u16 {
        self.port
    }

    pub fn status(&self) -> &str {
        &self.status
    }

    pub fn managed(&self) -> bool {
        self.managed
    }

    pub fn is_pending(&self) -> bool {
        self.pending.is_some()
    }

    /// 每帧轮询启动结果与子进程存活状态；返回需要展示给用户的错误（如有）。
    pub fn poll(&mut self) -> Option<String> {
        if let Some(rx) = &self.pending {
            match rx.try_recv() {
                Ok(Ok(ready)) => {
                    self.pending = None;
                    self.port = ready.port;
                    self.managed = true;
                    self.status = format!("本机核心已就绪 · 127.0.0.1:{}", ready.port);
                    api::configure(Some(api::Session {
                        port: ready.port,
                        token: Some(ready.token),
                    }));
                    self.child = Some(ready.child);
                }
                Ok(Err(error)) => {
                    self.pending = None;
                    self.port = 8080;
                    self.managed = false;
                    self.status = format!("核心启动失败，已回退 127.0.0.1:8080：{error}");
                    api::configure(None);
                    return Some(format!("本机核心启动失败：{error}"));
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.pending = None;
                    self.port = 8080;
                    self.managed = false;
                    self.status = "核心启动线程提前退出，已回退 127.0.0.1:8080".into();
                    api::configure(None);
                    return Some("本机核心启动线程提前退出".into());
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        if let Some(managed) = &mut self.child
            && let Ok(Some(code)) = managed.child.try_wait()
        {
            self.child = None;
            self.port = 8080;
            self.managed = false;
            self.status = format!("本机核心已退出（{code}），已回退 127.0.0.1:8080");
            api::configure(None);
            return Some(format!("本机核心已退出（{code}）"));
        }
        None
    }
}

impl Drop for Runtime {
    fn drop(&mut self) {
        api::configure(None);
        // 子进程句柄随 self.child 一起 Drop；若仍在启动线程中，线程结束时同样会回收。
    }
}

fn launch(binary: &Path) -> Result<Ready, String> {
    let root = recent::settings_dir().ok_or("无法确定本地配置目录")?;
    let listener = reserve_origin(&root)?;
    let port = listener.local_addr().map_err(|e| e.to_string())?.port();
    let token = format!(
        "{}{}",
        uuid::Uuid::new_v4().simple(),
        uuid::Uuid::new_v4().simple()
    );
    let mut command = Command::new(binary);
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
        .stdout(Stdio::piped())
        .stderr(Stdio::null());
    if let Some(parent) = binary.parent() {
        command.current_dir(parent);
    }
    drop(listener);
    let mut child = command.spawn().map_err(|e| e.to_string())?;
    #[cfg(windows)]
    let handle = job(&child).map_err(|e| {
        let _ = child.kill();
        let _ = child.wait();
        e.to_string()
    })?;
    let stdout = child.stdout.take().ok_or("无法读取核心启动输出")?;
    if let Some(stdin) = child.stdin.as_mut()
        && let Err(error) = writeln!(stdin, "{token}")
    {
        let _ = child.kill();
        let _ = child.wait();
        return Err(format!("写入启动凭据失败：{error}"));
    }
    let pid = child.id();
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let marker = format!("{READY_PREFIX}{port}");
        for line in BufReader::new(stdout).split(b'\n').map_while(Result::ok) {
            if String::from_utf8_lossy(&line).trim() == marker {
                let _ = tx.send(());
                return;
            }
        }
    });
    if rx.recv_timeout(Duration::from_secs(30)).is_err() {
        let _ = child.kill();
        let _ = child.wait();
        return Err("核心启动超时（未收到 READY 标记）".into());
    }
    let mut last_error = String::new();
    for _ in 0..40 {
        match probe(port, pid, &token) {
            Ok(true) => {
                return Ok(Ready {
                    child: ManagedChild {
                        child,
                        #[cfg(windows)]
                        _job: handle,
                    },
                    port,
                    token,
                });
            }
            Ok(false) => last_error = "健康检查身份、版本或 PID 不匹配".into(),
            Err(error) => last_error = error.to_string(),
        }
        std::thread::sleep(Duration::from_millis(250));
    }
    let _ = child.kill();
    let _ = child.wait();
    Err(last_error)
}

/// Exercise the same managed-process handshake as the desktop without opening a window.
pub fn check_bundled() -> Result<serde_json::Value, String> {
    let binary = Runtime::find_go_binary().ok_or("未找到随包 Go 核心")?;
    let started = Instant::now();
    let ready = launch(&binary)?;
    let report = serde_json::json!({
        "ready": true,
        "shell_version": env!("CARGO_PKG_VERSION"),
        "engine_version": format!("v{}-go", env!("CARGO_PKG_VERSION")),
        "identity_verified": true,
        "pid_verified": true,
        "managed": true,
        "port": ready.port,
        "seconds": started.elapsed().as_secs_f64(),
    });
    drop(ready);
    Ok(report)
}

fn probe(port: u16, pid: u32, token: &str) -> std::io::Result<bool> {
    let timeout = Duration::from_secs(2);
    let mut stream = TcpStream::connect_timeout(&([127, 0, 0, 1], port).into(), timeout)?;
    stream.set_read_timeout(Some(timeout))?;
    stream.set_write_timeout(Some(timeout))?;
    write!(
        stream,
        "GET {HEALTH_PATH} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nAuthorization: Bearer {token}\r\nConnection: close\r\n\r\n"
    )?;
    let mut response = String::new();
    stream.take(8192).read_to_string(&mut response)?;
    Ok(valid_identity(&response, pid, env!("CARGO_PKG_VERSION")))
}

pub fn valid_identity(response: &str, pid: u32, version: &str) -> bool {
    response
        .split_once("\r\n\r\n")
        .is_some_and(|(headers, body)| {
            headers.starts_with("HTTP/1.1 200 ")
                && body.trim_end_matches(['\r', '\n'])
                    == format!("pygmalion-studio|v{version}-go|1|{pid}")
        })
}

/// 首次随机分配并落盘，后续复用；若被占用则拒绝接管已有实例（与 Tauri 宿主一致）。
fn reserve_origin(dir: &Path) -> Result<TcpListener, String> {
    std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    let file = dir.join("studio-origin.port");
    let port = match std::fs::read_to_string(&file) {
        Ok(value) => value
            .trim()
            .parse::<u16>()
            .ok()
            .filter(|port| *port >= 1024)
            .ok_or("工作室本地端口配置无效")?,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => 0,
        Err(error) => return Err(error.to_string()),
    };
    let socket = TcpListener::bind(("127.0.0.1", port))
        .map_err(|e| format!("工作室本地地址不可用，请检查是否已启动另一实例。{e}"))?;
    if port == 0 {
        let assigned = socket.local_addr().map_err(|e| e.to_string())?.port();
        let mut file_handle = std::fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&file)
            .map_err(|e| e.to_string())?;
        write!(file_handle, "{assigned}").map_err(|e| e.to_string())?;
    }
    Ok(socket)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identity_requires_exact_version_and_pid() {
        let response = "HTTP/1.1 200 OK\r\n\r\npygmalion-studio|v0.10.12-go|1|42";
        assert!(valid_identity(response, 42, "0.10.12"));
        assert!(!valid_identity(response, 43, "0.10.12"));
        assert!(!valid_identity(response, 42, "0.10.13"));
        assert!(!valid_identity("HTTP/1.1 200 OK\r\n\r\n", 42, "0.10.12"));
        assert!(!valid_identity(&response.replace("|1|", "|2|"), 42, "0.10.12"));
    }

    #[test]
    fn stable_port_is_reused_and_busy_port_rejected() {
        let dir = std::env::temp_dir().join(format!("pygmalion-origin-{}", uuid::Uuid::new_v4()));
        let first = reserve_origin(&dir).unwrap();
        let addr = first.local_addr().unwrap();
        assert!(reserve_origin(&dir).is_err());
        drop(first);
        assert_eq!(reserve_origin(&dir).unwrap().local_addr().unwrap(), addr);
        let _ = std::fs::remove_file(dir.join("studio-origin.port"));
        let _ = std::fs::remove_dir(dir);
    }
}
