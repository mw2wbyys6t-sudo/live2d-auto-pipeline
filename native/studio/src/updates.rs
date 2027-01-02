//! Windows stable channel. Only an installed, explicitly release-keyed build
//! may contact the channel. A signed manifest covers one single-file installer.
use base64::{Engine, engine::general_purpose::STANDARD};
use eframe::egui;
use ring::{digest, signature};
use serde::Deserialize;
use std::{
    fs::{self, File, OpenOptions},
    io::Read,
    path::{Path, PathBuf},
    process::Command,
    sync::{
        Arc, Mutex, OnceLock,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

const VERSION: &str = env!("CARGO_PKG_VERSION");
const KEY: Option<&str> = option_env!("PYGMALION_UPDATE_PUBLIC_KEY");
const RELEASES: &str = "https://github.com/mw2wbyys6t-sudo/live2d-auto-pipeline/releases";
const LIMIT: u64 = 128 * 1024;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope {
    payload: String,
    signature: String,
}
#[derive(Deserialize, Debug)]
#[serde(deny_unknown_fields)]
struct Release {
    product: String,
    version: String,
    files: Vec<Asset>,
}
#[derive(Deserialize, Debug)]
#[serde(deny_unknown_fields)]
struct Asset {
    name: String,
    size: u64,
    sha256: String,
}

fn version(s: &str) -> Result<[u32; 3], String> {
    let mut numbers = s.split('.');
    let mut v = [0_u32; 3];
    for n in &mut v {
        let t = numbers.next().ok_or("版本号不完整")?;
        *n = t.parse().map_err(|_| "仅接受正式版本号")?;
        if n.to_string() != t {
            return Err("版本格式不正确".into());
        }
    }
    if numbers.next().is_some() {
        return Err("仅接受三段版本号".into());
    }
    Ok(v)
}

fn signed_release(bytes: &[u8], key: &[u8]) -> Result<Release, String> {
    if bytes.len() as u64 > LIMIT {
        return Err("更新清单过大".into());
    }
    let envelope: Envelope = serde_json::from_slice(bytes).map_err(|_| "更新清单无效")?;
    let payload = STANDARD
        .decode(&envelope.payload)
        .map_err(|_| "更新内容无效")?;
    let sig = STANDARD
        .decode(&envelope.signature)
        .map_err(|_| "更新签名无效")?;
    signature::UnparsedPublicKey::new(&signature::ED25519, key)
        .verify(&payload, &sig)
        .map_err(|_| "更新签名不匹配，已停止")?;
    let data: Release = serde_json::from_slice(&payload).map_err(|_| "更新内容无法读取")?;
    version(&data.version)?;
    if data.product != "Pygmalion Studio/windows-x64/stable/v1" || data.files.len() != 1 {
        return Err("不支持的发布类型或安装文件数量有误".into());
    }
    let prefix = format!("Pygmalion-Studio-{}-x64", data.version);
    let asset = &data.files[0];
    if asset.name != format!("{prefix}.exe")
        || !(1..=2_147_483_647).contains(&asset.size)
        || asset.sha256.len() != 64
        || !asset.sha256.bytes().all(|x| x.is_ascii_hexdigit())
    {
        return Err("安装文件名或校验信息有误".into());
    }
    Ok(data)
}

fn verify(path: &Path, asset: &Asset) -> Result<File, String> {
    let mut opts = OpenOptions::new();
    opts.read(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        opts.share_mode(1); // FILE_SHARE_READ, retain handles through handoff.
    }
    let mut f = opts.open(path).map_err(|_| "无法读取安装文件")?;
    if f.metadata().map_err(|_| "无法读取安装文件信息")?.len() != asset.size {
        return Err("安装文件大小错误".into());
    }
    let mut hash = digest::Context::new(&digest::SHA256);
    let mut buf = vec![0; 256 * 1024];
    loop {
        let n = f.read(&mut buf).map_err(|_| "读取安装文件失败")?;
        if n == 0 {
            break;
        }
        hash.update(&buf[..n]);
    }
    let sum: String = hash
        .finish()
        .as_ref()
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();
    if !sum.eq_ignore_ascii_case(&asset.sha256) {
        return Err("安装文件校验失败，已停止".into());
    }
    Ok(f)
}

fn system_tool(name: &str) -> Result<Command, String> {
    let win = std::env::var_os("SystemRoot").ok_or("未找到 Windows 系统目录")?;
    #[cfg_attr(not(windows), allow(unused_mut))]
    let mut cmd = Command::new(PathBuf::from(win).join("System32").join(name));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }
    Ok(cmd)
}

fn fetch(url: &str, target: &Path, limit: u64, stop: &AtomicBool) -> Result<(), String> {
    // Disable curlrc, redirects to other protocols and credential forwarding.
    let mut process = system_tool("curl.exe")?
        .args([
            "-q",
            "--fail",
            "--silent",
            "--location",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--max-redirs",
            "5",
            "--retry",
            "1",
            "--connect-timeout",
            "15",
            "--speed-limit",
            "512",
            "--speed-time",
            "60",
            "--max-filesize",
            &limit.to_string(),
            "--output",
        ])
        .arg(target)
        .arg(url)
        .stdout(std::process::Stdio::null())
        .stderr(std::process::Stdio::null())
        .spawn()
        .map_err(|_| "系统下载组件不可用")?;
    loop {
        if stop.load(Ordering::Relaxed) || target.metadata().is_ok_and(|m| m.len() > limit) {
            let _ = process.kill();
            let _ = process.wait();
            return Err("已停止检查或文件超过大小限制".into());
        }
        if let Some(status) = process.try_wait().map_err(|_| "下载状态不可用")? {
            return if status.success() {
                Ok(())
            } else {
                Err("无法下载正式版，请稍后重试".into())
            };
        }
        std::thread::sleep(Duration::from_millis(150));
    }
}

fn installed_dir() -> Option<PathBuf> {
    let exe = std::env::current_exe().ok()?;
    let dir = exe.parent()?;
    (cfg!(windows) && dir.join("studio-stable.ini").is_file()).then(|| dir.to_owned())
}

struct Package {
    setup: PathBuf,
    _handles: Vec<File>,
    folder: tempfile::TempDir,
    version: String,
}

// An installer cannot remove its own files until it exits. Only reclaim
// a signed package on the next launch of that version (or a later one).
fn retire_installed(root: &Path, key: &[u8]) {
    let Ok(items) = root.read_dir() else {
        return;
    };
    for dir in items.flatten() {
        if !dir.file_name().to_string_lossy().starts_with("candidate-")
            || !dir.file_type().is_ok_and(|t| t.is_dir() && !t.is_symlink())
        {
            continue;
        }
        let path = dir.path();
        let meta = path.join("pygmalion-stable.json");
        if !meta
            .symlink_metadata()
            .is_ok_and(|m| m.is_file() && m.len() <= LIMIT)
        {
            continue;
        }
        let Ok(bytes) = fs::read(&meta) else {
            continue;
        };
        let Ok(release) = signed_release(&bytes, key) else {
            continue;
        };
        if version(&release.version).ok() > version(VERSION).ok() {
            continue;
        }
        for asset in &release.files {
            let _ = fs::remove_file(path.join(&asset.name));
        }
        if release.files.iter().all(|a| !path.join(&a.name).exists()) {
            let _ = fs::remove_file(meta);
            let _ = fs::remove_dir(path);
        }
    }
}

fn prepare<F>(
    root: &Path,
    key: &[u8],
    mut download: F,
    progress: &mpsc::Sender<Event>,
) -> Result<Option<Package>, String>
where
    F: FnMut(&str, &Path, u64) -> Result<(), String>,
{
    fs::create_dir_all(root).map_err(|_| "无法创建更新目录")?;
    let folder = tempfile::Builder::new()
        .prefix("candidate-")
        .tempdir_in(root)
        .map_err(|_| "无法创建临时目录")?;
    let meta = folder.path().join("pygmalion-stable.json");
    download(
        &format!("{RELEASES}/latest/download/pygmalion-stable.json"),
        &meta,
        LIMIT,
    )?;
    let data = signed_release(&fs::read(&meta).map_err(|_| "清单读取失败")?, key)?;
    if version(&data.version)? <= version(VERSION)? {
        return Ok(None);
    }
    let setup = folder.path().join(&data.files[0].name);
    let mut handles = Vec::new();
    for (i, asset) in data.files.iter().enumerate() {
        let _ = progress.send(Event::Progress(format!(
            "下载 {} · {}/{}",
            data.version,
            i + 1,
            data.files.len()
        )));
        let path = folder.path().join(&asset.name);
        download(
            &format!("{RELEASES}/download/v{}/{}", data.version, asset.name),
            &path,
            asset.size,
        )?;
        handles.push(verify(&path, asset)?);
    }
    Ok(Some(Package {
        setup,
        _handles: handles,
        folder,
        version: data.version,
    }))
}

enum Event {
    Progress(String),
    Finished(Result<Option<Package>, String>),
}
struct Channel {
    auto: bool,
    key: Option<Vec<u8>>,
    root: PathBuf,
    status: String,
    running: Option<mpsc::Receiver<Event>>,
    worker: Option<std::thread::JoinHandle<()>>,
    stop: Arc<AtomicBool>,
    pending: Option<Package>,
    next: Instant,
}
static INSTANCE: OnceLock<Mutex<Channel>> = OnceLock::new();

fn state() -> &'static Mutex<Channel> {
    INSTANCE.get_or_init(|| {
        let root = crate::recent::settings_dir()
            .unwrap_or_default()
            .join("stable-updates");
        let key = installed_dir()
            .and_then(|_| KEY)
            .and_then(|s| STANDARD.decode(s.trim()).ok())
            .filter(|k| k.len() == 32 && root.is_absolute());
        let auto = key.is_some() && !root.join("disabled").exists();
        let status = if key.is_none() {
            "此构建未启用正式版更新"
        } else if auto {
            "准备检查更新"
        } else {
            "已关闭自动更新"
        };
        Mutex::new(Channel {
            auto,
            key,
            root,
            status: status.into(),
            running: None,
            pending: None,
            worker: None,
            stop: Arc::new(AtomicBool::new(false)),
            next: Instant::now(),
        })
    })
}
impl Channel {
    fn start(&mut self, ctx: &egui::Context) {
        if self.running.is_some() || self.pending.is_some() {
            return;
        }
        let Some(key) = self.key.clone() else {
            return;
        };
        let root = self.root.clone();
        self.next = Instant::now() + Duration::from_secs(24 * 3600);
        self.stop = Arc::new(AtomicBool::new(false));
        let stop = self.stop.clone();
        let (tx, rx) = mpsc::channel();
        self.running = Some(rx);
        self.status = "正在检查正式版…".into();
        let ctx = ctx.clone();
        self.worker = Some(std::thread::spawn(move || {
            retire_installed(&root, &key);
            let result = prepare(
                &root,
                &key,
                |url, path, max| {
                    if stop.load(Ordering::Relaxed) {
                        return Err("更新已停止".into());
                    }
                    fetch(url, path, max, &stop)
                },
                &tx,
            );
            let _ = tx.send(Event::Finished(result));
            ctx.request_repaint();
        }));
    }
    fn set_auto(&mut self, on: bool) -> std::io::Result<()> {
        let file = self.root.join("disabled");
        fs::create_dir_all(&self.root)?;
        if on {
            if file.exists() {
                fs::remove_file(file)?;
            }
            self.next = Instant::now();
        } else {
            fs::write(file, b"off")?;
            self.stop.store(true, Ordering::Relaxed);
            self.pending = None;
            self.status = "已关闭自动更新".into();
        }
        self.auto = on;
        Ok(())
    }
}

pub fn tick(ctx: &egui::Context) {
    let Ok(mut c) = state().lock() else {
        return;
    };
    if c.auto && Instant::now() >= c.next {
        c.start(ctx);
    }
    if let Some(rx) = &c.running {
        ctx.request_repaint_after(Duration::from_millis(500));
        match rx.try_recv() {
            Ok(Event::Finished(result)) => {
                c.running = None;
                if !c.stop.load(Ordering::Relaxed) {
                    c.status = match result {
                        Ok(Some(package)) => {
                            let msg = format!("{} 已就绪，正常退出后安装", package.version);
                            c.pending = Some(package);
                            msg
                        }
                        Ok(None) => "当前已是最新正式版".into(),
                        Err(e) => e,
                    };
                }
            }
            Ok(Event::Progress(s)) => {
                if !c.stop.load(Ordering::Relaxed) {
                    c.status = s;
                }
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                c.running = None;
                c.status = "更新任务已中断".into();
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }
}

fn shortcut() -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|_| "无法定位程序")?;
    shortcut_file(&exe, None)
}

fn shortcut_file(exe: &Path, folder: Option<&Path>) -> Result<(), String> {
    let status = system_tool(r"WindowsPowerShell\v1.0\powershell.exe")?
        .env("PYGMALION_SHORTCUT_TARGET", exe)
        .env(
            "PYGMALION_LINK_DIR",
            folder.unwrap_or_else(|| Path::new("")),
        )
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            r#"
$ErrorActionPreference='Stop'
$exe=$env:PYGMALION_SHORTCUT_TARGET
$root=[IO.Path]::GetDirectoryName($exe)
$dir=$env:PYGMALION_LINK_DIR
if(!$dir){$dir=[Environment]::GetFolderPath('DesktopDirectory')}
$path=Join-Path $dir 'Pygmalion Studio.lnk'
$shortcut=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath=$exe
$shortcut.Arguments=''
$shortcut.WorkingDirectory=$root
$icon=Join-Path $root 'Pygmalion.ico'
$shortcut.IconLocation=if(Test-Path -LiteralPath $icon){"$icon,0"}else{"$exe,0"}
$shortcut.Save()
if(!(Test-Path -LiteralPath $path)){exit 1}
$stored=(New-Object -ComObject WScript.Shell).CreateShortcut($path)
if($stored.TargetPath -ne $exe -or $stored.WorkingDirectory -ne $root -or $stored.Arguments){exit 1}
"#,
        ])
        .status()
        .map_err(|_| "无法访问桌面快捷方式服务")?;
    if status.success() {
        Ok(())
    } else {
        Err("快捷方式创建失败，请检查桌面写入权限".into())
    }
}

pub fn controls(ui: &mut egui::Ui) {
    let Ok(mut c) = state().lock() else {
        return;
    };
    ui.separator();
    ui.label(concat!("Pygmalion Studio  ", env!("CARGO_PKG_VERSION")));
    let mut on = c.auto;
    if ui
        .add_enabled(
            c.key.is_some(),
            egui::Checkbox::new(&mut on, "自动下载正式版，退出后安装"),
        )
        .changed()
        && c.set_auto(on).is_err()
    {
        c.status = "更新设置保存失败".into();
    }
    if ui
        .add_enabled(
            c.key.is_some() && c.running.is_none() && c.pending.is_none(),
            egui::Button::new("检查并下载更新"),
        )
        .clicked()
    {
        c.start(ui.ctx());
    }
    if c.pending.is_some() && ui.button("取消本次更新").clicked() {
        c.pending = None;
        c.status = "本次更新已取消".into();
    }
    if cfg!(windows) && ui.button("创建或修复桌面图标").clicked() {
        c.status = match shortcut() {
            Ok(()) => "桌面图标已创建".into(),
            Err(e) => e,
        };
    }
    ui.small(&c.status);
}

pub fn install_pending() {
    let Some(instance) = INSTANCE.get() else {
        return;
    };
    let Ok(mut state) = instance.lock() else {
        return;
    };
    state.stop.store(true, Ordering::Relaxed);
    if let Some(worker) = state.worker.take() {
        let _ = worker.join();
    }
    // A finished event may still be queued when the user closes the app.
    if let Some(rx) = state.running.take() {
        for event in rx.try_iter() {
            if let Event::Finished(Ok(Some(package))) = event
                && state.auto
            {
                state.pending = Some(package);
            }
        }
    }
    let Some(p) = state.pending.take() else {
        return;
    };
    let Some(dir) = installed_dir() else {
        return;
    };
    // The installer waits for this PID before touching any installed file.
    let mut destination = std::ffi::OsString::from("/DIR=");
    destination.push(dir);
    let mut log = std::ffi::OsString::from("/LOG=");
    log.push(state.root.join("last-install.log"));
    if Command::new(&p.setup)
        .current_dir(p.folder.path())
        .args([
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/NOCLOSEAPPLICATIONS",
        ])
        .arg(format!("/StudioWait={}", std::process::id()))
        .arg(destination)
        .arg(log)
        .spawn()
        .is_ok()
    {
        let _ = p.folder.keep();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use ring::signature::{Ed25519KeyPair, KeyPair};
    use serde_json::json;

    #[test]
    #[cfg(windows)]
    fn create_and_repair_only_a_temporary_shortcut() {
        let dir = tempfile::tempdir().expect("temp");
        let exe = std::env::current_exe().expect("exe");
        shortcut_file(&exe, Some(dir.path())).expect("create");
        shortcut_file(&exe, Some(dir.path())).expect("repair");
        let bytes = fs::read(dir.path().join("Pygmalion Studio.lnk")).expect("read");
        assert!(bytes.starts_with(&[0x4c, 0, 0, 0]));
    }

    fn signed(version: &str, change: impl Fn(&mut serde_json::Value)) -> (Vec<u8>, Vec<u8>) {
        let pair =
            Ed25519KeyPair::generate_pkcs8(&ring::rand::SystemRandom::new()).expect("test entropy");
        let key = Ed25519KeyPair::from_pkcs8(pair.as_ref()).expect("test signing key");
        let installer = b"setup".as_slice();
        let h = digest::digest(&digest::SHA256, installer);
        let sha: String = h.as_ref().iter().map(|b| format!("{b:02x}")).collect();
        let files = vec![json!({
            "name": format!("Pygmalion-Studio-{version}-x64.exe"),
            "sha256": sha,
            "size": installer.len(),
        })];
        let mut msg = json!({"product":"Pygmalion Studio/windows-x64/stable/v1","version":version,"files":files});
        change(&mut msg);
        let bytes = msg.to_string();
        let envelope = json!({"payload":STANDARD.encode(&bytes),"signature":STANDARD.encode(key.sign(bytes.as_bytes()))});
        (
            key.public_key().as_ref().to_vec(),
            envelope.to_string().into_bytes(),
        )
    }

    #[test]
    fn reject_wrong_identity_unsafe_filename_and_prerelease() {
        let (mut key, envelope) = signed("1.0.0", |_| {});
        key[1] ^= 1;
        assert!(signed_release(&envelope, &key).is_err());
        for bad_name in [
            "../evil.exe",
            "xxx-1.bin",
            "Pygmalion-Studio-1.0.0-x64-1.bin",
            "Pygmalion-Studio-1.0.0-x64.EXE",
        ] {
            let (key, envelope) = signed("1.0.0", |v| {
                v["files"][0]["name"] = json!(bad_name);
            });
            assert!(signed_release(&envelope, &key).is_err());
        }
        let (key, envelope) = signed("1.0.0", |v| {
            let extra = v["files"][0].clone();
            v["files"].as_array_mut().expect("files array").push(extra);
        });
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0", |v| v["files"] = json!([]));
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0", |v| v["files"][0]["size"] = json!(0));
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0", |v| v["files"][0]["size"] = json!(2_147_483_648_u64));
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0", |v| v["files"][0]["sha256"] = json!("not-hex"));
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0-beta.1", |_| {});
        assert!(signed_release(&envelope, &key).is_err());
        let (key, envelope) = signed("1.0.0", |v| v["product"] = json!("other"));
        assert!(signed_release(&envelope, &key).is_err());
        assert!(version("0.10.11").expect("ver") > version("0.9.99").expect("ver"));
    }

    #[test]
    fn same_or_older_release_never_downloads_an_install_file() {
        for tag in [VERSION, "0.0.1"] {
            let (key, bytes) = signed(tag, |_| {});
            let dir = tempfile::tempdir().expect("temp");
            let (tx, _) = mpsc::channel();
            let result = prepare(
                dir.path(),
                &key,
                |url, p, _| {
                    assert!(url.ends_with("/latest/download/pygmalion-stable.json"));
                    fs::write(p, &bytes).expect("write");
                    Ok(())
                },
                &tx,
            )
            .expect("no update");
            assert!(result.is_none());
        }
    }

    #[test]
    fn only_fully_verified_single_installer_is_staged() {
        let (key, bytes) = signed("99.0.1", |_| {});
        let dir = tempfile::tempdir().expect("temp");
        let (tx, _) = mpsc::channel();
        for body in [b"setup".as_slice(), b"bad!!".as_slice(), b"bad".as_slice()] {
            let setup = prepare(
                dir.path(),
                &key,
                |url, path, _| {
                    assert!(url.starts_with(RELEASES));
                    let data = if url == format!("{RELEASES}/latest/download/pygmalion-stable.json") {
                        bytes.as_slice()
                    } else if url
                        == format!(
                            "{RELEASES}/download/v99.0.1/Pygmalion-Studio-99.0.1-x64.exe"
                        )
                    {
                        body
                    } else {
                        panic!("unexpected installer slice or URL requested: {url}");
                    };
                    fs::write(path, data).expect("write");
                    Ok(())
                },
                &tx,
            );
            if body == b"setup" {
                let p = setup.expect("valid candidate").expect("new release");
                assert!(p.setup.is_file());
                assert!(p.setup.ends_with("Pygmalion-Studio-99.0.1-x64.exe"));
                assert_eq!(p._handles.len(), 1);
                drop(p);
            } else {
                assert!(setup.is_err());
            }
            assert_eq!(dir.path().read_dir().expect("list").count(), 0);
        }
    }

    #[test]
    #[ignore = "requires a real signed local bundle"]
    fn publisher_manifest_and_inno_installer_are_compatible() {
        let dir = PathBuf::from(std::env::var_os("STUDIO_SIGNED_FIXTURE").expect("dir"));
        let key = STANDARD
            .decode(std::env::var("STUDIO_FIXTURE_KEY").expect("key"))
            .expect("base64");
        let bytes = fs::read(dir.join("pygmalion-stable.json")).expect("manifest");
        let data = signed_release(&bytes, &key).expect("signature");
        assert_eq!(VERSION, data.version);
        assert_eq!(data.files.len(), 1);
        verify(&dir.join(&data.files[0].name), &data.files[0]).expect("actual installer bytes");
    }
}
