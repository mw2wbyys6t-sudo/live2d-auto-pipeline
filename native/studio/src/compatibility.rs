use std::{io::Read, sync::mpsc, time::Duration};

use eframe::egui;
use ureq::unversioned::multipart::Form;
use url::Url;

#[derive(Clone, Copy)]
struct Operation {
    label: &'static str,
    method: &'static str,
    path: &'static str,
    file_field: Option<&'static str>,
}

macro_rules! op {
    ($label:literal, $method:literal, $path:literal $(, $field:literal)?) => {
        Operation {
            label: $label,
            method: $method,
            path: $path,
            file_field: [$(Some($field),)? None][0],
        }
    };
}

// Production routes from api/main.go and the artwork, layer and rig registrations.
const GROUPS: &[(&str, &[Operation])] = &[
    (
        "项目与作品",
        &[
            op!("项目列表", "GET", "/projects"),
            op!("新建项目", "POST", "/projects"),
            op!("读取项目", "GET", "/projects/:id"),
            op!("保存项目", "PATCH", "/projects/:id"),
            op!("删除项目", "DELETE", "/projects/:id"),
            op!("作品历史", "GET", "/generations"),
            op!("最近作品", "GET", "/generations/latest"),
            op!("登记作品", "POST", "/generations"),
            op!("更新作品", "PATCH", "/generations"),
            op!("回收站", "GET", "/generations/trash"),
            op!("移入回收站", "POST", "/generations/trash"),
            op!("恢复作品", "POST", "/generations/restore"),
            op!("查看清理范围", "GET", "/generations/purge-plan"),
            op!("永久清理作品", "DELETE", "/generations"),
        ],
    ),
    (
        "角色与创作",
        &[
            op!("角色库", "GET", "/characters"),
            op!("新建角色", "POST", "/characters"),
            op!("读取角色", "GET", "/characters/:id"),
            op!("更新角色", "PUT", "/characters/:id"),
            op!("删除角色", "DELETE", "/characters/:id"),
            op!("添加参考图", "POST", "/characters/:id/references"),
            op!("提取角色特征", "POST", "/characters/:id/embedding"),
            op!("角色一致性生成", "POST", "/generate/character"),
            op!("独立生图", "POST", "/generate"),
            op!("上传立绘", "POST", "/upload", "file"),
            op!("保存手绘版本", "POST", "/projects/:id/artwork", "file"),
            op!("生图引擎", "GET", "/providers"),
        ],
    ),
    (
        "素材与分层",
        &[
            op!("兼容 PSD 导入", "POST", "/import/psd", "file"),
            op!("兼容 PNG 导入", "POST", "/import/pngs", "files"),
            op!("运行旧版分层", "POST", "/segment"),
            op!("读取图层", "GET", "/layers"),
            op!("保存图层属性", "PUT", "/layers"),
            op!("保存手动图层", "POST", "/layers/manual"),
            op!("PSD 规划", "POST", "/psd-plan"),
            op!("See-through 工作流", "POST", "/see-through"),
        ],
    ),
    (
        "建模与交付",
        &[
            op!("自动绑定与 Live2D 导出", "POST", "/export/live2d"),
            op!("读取绑定结构", "GET", "/rig-editor"),
            op!("保存绑定版本", "POST", "/rig-editor"),
            op!("重新编译模型", "POST", "/rig-editor/recompile"),
            op!("兼容 PSD 导出", "POST", "/export/psd"),
            op!("模型资源库", "GET", "/generations/models"),
            op!("部署桌宠", "POST", "/deploy/desktop"),
            op!("桌宠状态", "GET", "/deploy/desktop/status"),
        ],
    ),
    (
        "面捕与语音",
        &[
            op!("开始面捕", "POST", "/tracking/start"),
            op!("停止面捕", "POST", "/tracking/stop"),
            op!("面捕状态", "GET", "/tracking/status"),
            op!("角色对话", "POST", "/chat"),
            op!("请求流式回复", "POST", "/chat/stream"),
            op!("语音引擎状态", "GET", "/voice/status"),
            op!("内置50音色与克隆库", "GET", "/voice/list"),
            op!("合成语音与口型", "POST", "/voice/synthesize"),
            op!("零样本克隆音色", "POST", "/voice/clone", "file"),
            op!("融合音色", "POST", "/voice/blend"),
            op!("删除克隆音色", "DELETE", "/voice/profiles/:id"),
        ],
    ),
    (
        "任务中心",
        &[
            op!("生图任务列表", "GET", "/generate/tasks"),
            op!("查询或恢复任务", "GET", "/generate/tasks/:id"),
        ],
    ),
    (
        "设置与诊断",
        &[
            op!("读取设置", "GET", "/settings"),
            op!("保存设置", "PUT", "/settings"),
            op!("测试提供商", "POST", "/settings/test"),
            op!("GPU 状态", "GET", "/gpu"),
            op!("可选模型", "GET", "/models/optional"),
            op!("下载模型", "POST", "/models/optional/download"),
            op!("取消模型下载", "POST", "/models/optional/cancel"),
            op!("可选组件", "GET", "/capabilities"),
            op!("查询组件", "GET", "/capabilities/:id"),
            op!("下载组件", "POST", "/capabilities/download"),
            op!("服务健康", "GET", "/health"),
            op!("系统状态", "GET", "/status"),
            op!("运行诊断", "GET", "/diagnostics"),
            op!("版本信息", "GET", "/info"),
            op!("脚本清单", "GET", "/scripts"),
            op!("缓存用量", "GET", "/cache/stats"),
            op!("清理缓存", "POST", "/cache/clear"),
        ],
    ),
];

pub struct Workbench {
    operation: Option<Operation>,
    open: bool,
    port: u16,
    id: String,
    query: String,
    payload: String,
    files: String,
    download_path: String,
    response: String,
    pending: Option<mpsc::Receiver<String>>,
}

impl Default for Workbench {
    fn default() -> Self {
        Self {
            operation: None,
            open: false,
            port: 8080,
            id: String::new(),
            query: String::new(),
            payload: "{}".into(),
            files: String::new(),
            download_path: String::new(),
            response: String::new(),
            pending: None,
        }
    }
}

impl Workbench {
    pub fn port(&self) -> u16 {
        self.port
    }

    /// 由托管的 Go 核心或运行时回退逻辑更新当前端口。
    pub fn set_port(&mut self, port: u16) {
        if port >= 1 {
            self.port = port;
        }
    }
    pub fn operations(&mut self, ui: &mut egui::Ui, group: &str, include: impl Fn(&str) -> bool) {
        let Some((_, operations)) = GROUPS.iter().find(|(name, _)| *name == group) else {
            return;
        };
        for &op in *operations {
            if include(op.path)
                && ui
                    .add_enabled(self.pending.is_none(), egui::Button::new(op.label))
                    .clicked()
            {
                self.operation = Some(op);
                self.open = true;
                self.id.clear();
                self.query.clear();
                self.payload = "{}".into();
                self.files.clear();
                self.download_path.clear();
                self.response.clear();
                ui.close();
            }
        }
    }

    pub fn update(&mut self, ctx: &egui::Context, consent: &crate::compliance::ConsentState) {
        if let Some(pending) = &self.pending {
            match pending.try_recv() {
                Ok(response) => {
                    self.response = response;
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Disconnected) => {
                    self.response = "请求提前结束".into();
                    self.pending = None;
                }
                Err(mpsc::TryRecvError::Empty) => {}
            }
        }
        let Some(op) = self.operation else { return };
        let consent_block = if op.path == "/rig-editor/recompile" && !consent.allow_experimental_moc3 {
            Some("已拦截：实验性 .moc3 重编译默认隔离，需在「设置 / 合规与许可」勾选授权。")
        } else if op.path == "/tracking/start" && !consent.camera_local_consent {
            Some("已拦截：启动本地摄像头面捕需先勾选「仅本地处理画面，零上传」隐私授权。")
        } else {
            None
        };
        let mut open = self.open;
        egui::Window::new(op.label)
            .id(egui::Id::new("legacy-operation"))
            .open(&mut open)
            .collapsible(false)
            .frame(crate::theme::modal_window_frame())
            .default_width(560.0)
            .vscroll(true)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let (fg, bg) = match op.method {
                        "GET" => (crate::theme::status_ok(), crate::theme::status_ok_bg()),
                        "DELETE" => (crate::theme::status_err(), crate::theme::status_err_bg()),
                        _ => (
                            crate::theme::accent_lavender(),
                            crate::theme::accent_lavender_bg(),
                        ),
                    };
                    crate::theme::badge(ui, op.method, fg, bg);
                    ui.monospace(format!("/api{}", op.path));
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        ui.add(egui::DragValue::new(&mut self.port).range(1..=65535));
                        ui.label(
                            egui::RichText::new("端口")
                                .size(11.5)
                                .color(crate::theme::text_muted()),
                        );
                    });
                });
                ui.separator();
                if let Some(reason) = consent_block {
                    ui.label(
                        egui::RichText::new(reason)
                            .size(11.5)
                            .color(crate::theme::status_warn()),
                    );
                    ui.add_space(4.0);
                }
                if op.path.contains(":id") {
                    ui.label(
                        egui::RichText::new("资源 ID")
                            .size(11.5)
                            .color(crate::theme::text_muted()),
                    );
                    ui.add(egui::TextEdit::singleline(&mut self.id).desired_width(f32::INFINITY));
                }
                ui.label(
                    egui::RichText::new("查询参数（例如 project_id=123）")
                        .size(11.5)
                        .color(crate::theme::text_muted()),
                );
                ui.add(egui::TextEdit::singleline(&mut self.query).desired_width(f32::INFINITY));
                if !matches!(op.method, "GET" | "DELETE") {
                    ui.label(
                        egui::RichText::new("请求参数（JSON）")
                            .size(11.5)
                            .color(crate::theme::text_muted()),
                    );
                    ui.add(
                        egui::TextEdit::multiline(&mut self.payload)
                            .font(egui::TextStyle::Monospace)
                            .desired_width(f32::INFINITY)
                            .desired_rows(4),
                    );
                }
                if op.file_field.is_some() {
                    ui.label(
                        egui::RichText::new("要上传的文件路径（每行一个）")
                            .size(11.5)
                            .color(crate::theme::text_muted()),
                    );
                    ui.add(
                        egui::TextEdit::multiline(&mut self.files)
                            .font(egui::TextStyle::Monospace)
                            .desired_width(f32::INFINITY)
                            .desired_rows(2),
                    );
                }
                if op.path == "/export/live2d" {
                    ui.label(
                        egui::RichText::new("ZIP 下载保存路径")
                            .size(11.5)
                            .color(crate::theme::text_muted()),
                    );
                    ui.add(
                        egui::TextEdit::singleline(&mut self.download_path)
                            .desired_width(f32::INFINITY),
                    );
                }
                ui.add_space(4.0);
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(
                            self.pending.is_none() && consent_block.is_none(),
                            crate::theme::primary_button("执行请求"),
                        )
                        .clicked()
                    {
                        let (send, receive) = mpsc::channel();
                        let (port, id, query, payload, files) = (
                            self.port,
                            self.id.clone(),
                            self.query.clone(),
                            self.payload.clone(),
                            self.files.clone(),
                        );
                        let download_path = self.download_path.clone();
                        let ctx = ctx.clone();
                        std::thread::spawn(move || {
                            let response =
                                request(op, port, &id, &query, &payload, &files, &download_path)
                                    .unwrap_or_else(|error| format!("请求失败：{error}"));
                            let _ = send.send(response);
                            ctx.request_repaint();
                        });
                        self.pending = Some(receive);
                    }
                    if self.pending.is_some() {
                        ui.spinner();
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.small_button("清空响应").clicked() {
                            self.response.clear();
                        }
                    });
                });
                ui.add_space(4.0);
                ui.add(
                    egui::TextEdit::multiline(&mut self.response)
                        .font(egui::TextStyle::Monospace)
                        .interactive(false)
                        .desired_width(f32::INFINITY)
                        .desired_rows(10),
                );
            });
        self.open = open;
    }
}

fn request(
    op: Operation,
    port: u16,
    id: &str,
    query: &str,
    payload: &str,
    files: &str,
    download_path: &str,
) -> Result<String, Box<dyn std::error::Error>> {
    let mut url = Url::parse(&format!("http://127.0.0.1:{port}"))?;
    {
        let mut path = url.path_segments_mut().map_err(|_| "无效服务地址")?;
        path.clear().push("api");
        for segment in op.path.trim_start_matches('/').split('/') {
            if segment == ":id" {
                if id.trim().is_empty() || matches!(id.trim(), "." | "..") {
                    return Err("请输入有效的资源 ID".into());
                }
                path.push(id.trim());
            } else {
                path.push(segment);
            }
        }
    }
    if !query.trim().is_empty() {
        url.set_query(Some(query.trim()));
    }
    let agent: ureq::Agent = crate::api::agent(Duration::from_secs(600));
    let uri = url.as_str();
    let mut response = if op.method == "POST"
        && let Some(file_field) = op.file_field
    {
        let fields: serde_json::Map<String, serde_json::Value> = serde_json::from_str(payload)?;
        let mut form = Form::new();
        for (key, value) in &fields {
            form = form.text(key.as_str(), value.as_str().ok_or("表单参数必须是字符串")?);
        }
        for file in files.lines().map(str::trim).filter(|path| !path.is_empty()) {
            form = form.file(file_field, file)?;
        }
        agent.post(uri).send(form)?
    } else {
        match op.method {
            "GET" => agent.get(uri).call()?,
            "DELETE" => agent.delete(uri).call()?,
            method => {
                let payload: serde_json::Value = serde_json::from_str(payload)?;
                let req = match method {
                    "POST" => agent.post(uri),
                    "PUT" => agent.put(uri),
                    "PATCH" => agent.patch(uri),
                    _ => return Err("不支持的请求方法".into()),
                };
                req.header("Content-Type", "application/json")
                    .send(payload.to_string())?
            }
        }
    };
    let status = response.status();
    if status.is_success()
        && response
            .headers()
            .get("content-type")
            .is_some_and(|value| value.as_bytes().starts_with(b"application/zip"))
    {
        if download_path.trim().is_empty() {
            return Err("请输入 ZIP 保存路径".into());
        }
        let destination = std::path::Path::new(download_path.trim());
        let folder = destination
            .parent()
            .filter(|path| !path.as_os_str().is_empty())
            .unwrap_or(std::path::Path::new("."));
        let mut output = tempfile::NamedTempFile::new_in(folder)?;
        const MAX_DOWNLOAD_BYTES: u64 = 128 * 1024 * 1024;
        let mut limited = response
            .body_mut()
            .as_reader()
            .take(MAX_DOWNLOAD_BYTES + 1);
        let size = std::io::copy(&mut limited, &mut output)?;
        if size > MAX_DOWNLOAD_BYTES {
            return Err("下载文件超过 128 MiB 安全上限".into());
        }
        output
            .persist_noclobber(destination)
            .map_err(|error| error.error)?;
        return Ok(format!(
            "HTTP {status}\n{}（{size} 字节）",
            destination.display()
        ));
    }
    let mut bytes = Vec::new();
    response
        .body_mut()
        .as_reader()
        .take(256 * 1024)
        .read_to_end(&mut bytes)?;
    let output = serde_json::from_slice::<serde_json::Value>(&bytes)
        .and_then(|json| serde_json::to_string_pretty(&json))
        .unwrap_or_else(|_| String::from_utf8_lossy(&bytes).into_owned());
    Ok(format!("HTTP {status}\n{output}"))
}
