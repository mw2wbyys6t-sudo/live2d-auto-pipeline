use std::{
    net::{SocketAddr, TcpStream},
    path::Path,
    sync::mpsc,
    time::{Duration, Instant},
};

use eframe::egui;

/// Honest, non-blocking local environment readiness probe.
/// Never guesses or fakes statuses: reports exact TCP loopback reachability and file existence.
pub struct EnvProbe {
    pub api_online: Option<bool>,
    pub checked_port: u16,
    last_check: Option<Instant>,
    pending: Option<(u16, mpsc::Receiver<bool>)>,
}

impl Default for EnvProbe {
    fn default() -> Self {
        Self {
            api_online: None,
            checked_port: 8080,
            last_check: None,
            pending: None,
        }
    }
}

impl EnvProbe {
    pub fn request_refresh(&mut self, ctx: &egui::Context, port: u16) {
        if self.pending.is_some() {
            return;
        }
        self.checked_port = port;
        let (tx, rx) = mpsc::channel();
        self.pending = Some((port, rx));
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let addr = SocketAddr::from(([127, 0, 0, 1], port));
            let ok = TcpStream::connect_timeout(&addr, Duration::from_millis(220)).is_ok();
            let _ = tx.send(ok);
            ctx.request_repaint();
        });
    }

    pub fn poll(&mut self, ctx: &egui::Context, port: u16) {
        if let Some((pending_port, rx)) = &self.pending {
            match rx.try_recv() {
                Ok(ok) => {
                    if *pending_port == port {
                        self.api_online = Some(ok);
                    }
                    self.last_check = Some(Instant::now());
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.last_check = Some(Instant::now());
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        let stale = self.checked_port != port
            || self
                .last_check
                .is_none_or(|t| t.elapsed() >= Duration::from_secs(12));
        if stale && self.pending.is_none() {
            self.request_refresh(ctx, port);
        }
    }

    pub fn runtime_found(path: &Path) -> bool {
        !path.as_os_str().is_empty() && path.is_file()
    }
}
