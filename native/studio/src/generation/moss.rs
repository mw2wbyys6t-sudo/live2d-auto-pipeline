//! Billing consent, local result recovery and the OS credential boundary.
use super::*;
use std::path::Path;

pub(super) const MODEL: &str = "moss-image-sft-1.0";

pub(super) fn quote(width: u32, height: u32) -> Result<u32, String> {
    if ![width, height].into_iter().all(|v| (256..=2048).contains(&v) && v % 16 == 0)
        || width * height > 2_097_152
    {
        return Err("宽高须为 256 至 2048 之间的 16 的倍数，总像素不超过 2097152。".into());
    }
    Ok(if width * height <= 1_048_576 { 4 } else { 6 })
}

#[derive(Default)]
pub(super) struct Account {
    pub session: String,
    pub last_refresh: Option<Instant>,
    pub saved: Option<bool>,
    pub notice: String,
    pub confirmed: Option<Vec<u8>>,
}

impl Account {
    pub fn control(&mut self, ui: &mut egui::Ui) {
        let saved = *self.saved.get_or_insert_with(|| vault::read().is_some());
        let from_env = std::env::var_os("MOSS_API_KEY").is_some_and(|v| !v.is_empty());
        ui.horizontal_wrapped(|ui| {
            ui.weak("Image SFT 1.0 · 仅文生图");
            ui.hyperlink_to("官方说明", "https://platform.moss.cn/docs/models/moss-image-sft-1.0");
        });
        ui.horizontal(|ui| {
            let hint = if saved {
                "已保存至 Windows，留空沿用"
            } else if from_env {
                "已配置 MOSS_API_KEY"
            } else {
                "密钥，仅本次运行使用"
            };
            if ui.add(egui::TextEdit::singleline(&mut self.session).password(true)
                .desired_width((ui.available_width()-82.).max(80.)).char_limit(2048)
                .hint_text(hint)).changed() {
                self.confirmed = None;
                self.notice.clear();
            }
            if cfg!(windows) && !self.session.trim().is_empty() {
                if ui.small_button("记住密钥").on_hover_text("保存在当前用户的 Windows 凭据管理器").clicked() {
                    if vault::store(self.session.trim()) {
                        self.saved = Some(true);
                        self.session.clear();
                        self.notice = "已保存到 Windows 凭据管理器".into();
                    } else {
                        self.notice = "保存失败，仍可在本次会话使用".into();
                    }
                    self.confirmed = None;
                }
            } else if saved && ui.small_button("忘记密钥").clicked() {
                if vault::remove() {
                    self.saved = Some(false);
                    self.notice = "已移除保存的密钥".into();
                } else {
                    self.notice = "请在 Windows 凭据管理器中检查".into();
                }
                self.confirmed = None;
            }
        });
        if !self.notice.is_empty() {
            ui.weak(&self.notice);
        }
    }

    pub fn token(&self) -> Result<String, String> {
        let typed = self.session.trim();
        if !typed.is_empty() {
            return Ok(typed.to_owned());
        }
        if let Some(value) = vault::read() {
            return Ok(value);
        }
        if std::env::var_os("MOSS_API_KEY").is_some_and(|v| !v.is_empty()) {
            return Ok(String::new());
        }
        Err("请填入 MOSS 密钥，或在本机配置 MOSS_API_KEY。".into())
    }
}

#[cfg(windows)]
mod vault {
    use windows_sys::Win32::Security::Credentials::*;
    fn target() -> Vec<u16> {
        "PygmalionStudio/MOSS/ImageSFT\0".encode_utf16().collect()
    }
    pub fn read() -> Option<String> {
        let mut ptr = std::ptr::null_mut();
        // CredReadW owns a single system allocation, including its blob.
        unsafe {
            if CredReadW(target().as_ptr(), CRED_TYPE_GENERIC, 0, &mut ptr) == 0 || ptr.is_null() {
                return None;
            }
            let len = (*ptr).CredentialBlobSize as usize;
            let data = (*ptr).CredentialBlob;
            let value = if (1..=2048).contains(&len) && !data.is_null() {
                std::str::from_utf8(std::slice::from_raw_parts(data, len)).ok().map(str::to_owned)
            } else {
                None
            };
            CredFree(ptr.cast());
            value
        }
    }
    pub fn store(value: &str) -> bool {
        if value.is_empty() || value.len() > 2048 || !value.bytes().all(|c| c.is_ascii_graphic()) {
            return false;
        }
        let mut name = target();
        let mut key = value.as_bytes().to_vec();
        let credential = CREDENTIALW {
            Type: CRED_TYPE_GENERIC,
            TargetName: name.as_mut_ptr(),
            Persist: CRED_PERSIST_LOCAL_MACHINE,
            CredentialBlob: key.as_mut_ptr(),
            CredentialBlobSize: key.len() as u32,
            ..Default::default()
        };
        // name and key live through the synchronous call. No secret in arguments or logs.
        let ok = unsafe { CredWriteW(&credential, 0) != 0 };
        key.fill(0);
        ok
    }
    pub fn remove() -> bool {
        unsafe { CredDeleteW(target().as_ptr(), CRED_TYPE_GENERIC, 0) != 0 }
    }
}
#[cfg(not(windows))]
mod vault {
    pub fn read() -> Option<String> { None }
    pub fn store(_: &str) -> bool { false }
    pub fn remove() -> bool { false }
}

fn valid(tag: &str) -> bool {
    tag.len() == 32 && tag.bytes().all(|c| c.is_ascii_hexdigit())
}

fn receipt(root: &Path, tag: &str) -> Option<serde_json::Value> {
    if !valid(tag) { return None; }
    let folder = root.join("Moss");
    let file = folder.join(format!("{tag}.json"));
    if folder.is_symlink() || file.is_symlink() || file.metadata().ok()?.len() > 8192 { return None; }
    let r: serde_json::Value = serde_json::from_slice(&std::fs::read(file).ok()?).ok()?;
    (r["model"] == MODEL && r["tag"] == tag && r["version"] == 1).then_some(r)
}

impl Memory {
    pub(super) fn reconcile_moss(&mut self) {
        let Some(root) = self.base.as_deref() else {return};
        let mut changed = false;
        for record in self.records.iter_mut().rev().filter(|r| r.source == Source::Moss.name()) {
            let tag = &record.tag;
            let Some(data) = receipt(root, tag) else {continue};
            let charge = data["estimated_credits"].as_u64().unwrap_or(0);
            let path = root.join(format!("{tag}.png"));
            let state = match data["state"].as_str() {
                Some("ready") if path.is_file() && !path.is_symlink() => {
                    if !self.assets.iter().any(|asset| &asset.id == tag) {
                        let detail = format!("MOSS · {} × {} · 预估 {charge} 积分",
                            record.draft.width, record.draft.height);
                        self.assets.insert(0, archive::Asset {
                            id: tag.clone(), prompt: record.draft.prompt.clone(), detail,
                        });
                        changed = true;
                    }
                    format!("已入库 · 预估 {charge} 积分")
                }
                Some("ready") => "本机图片已移走".to_owned(),
                Some("retry_download" | "downloading") if root.join("Moss").join(format!("{tag}.bin")).is_file() => {
                    "可重试下载".to_owned()
                }
                _ => "请核对用量，未自动重试".to_owned(),
            };
            if state != record.state {
                record.state = state;
                changed = true;
            }
        }
        if changed { self.changed(); }
    }
}

impl Panel {
    pub(super) fn moss_confirmation(&self) -> Vec<u8> {
        // All billable options and the final prompt are bound to one confirmation.
        // Never retain the token in history or in this comparison value.
        serde_json::to_vec(&(
            self.compose.prompt(&self.request.prompt), &self.request.negative_prompt,
            self.request.width, self.request.height, self.request.seed, self.art.steps,
            self.art.guidance, self.art.mode, self.compose.purpose,
        )).unwrap_or_default()
    }

    pub(super) fn moss_consent(&mut self, ui: &mut egui::Ui, mode: Mode) -> bool {
        let (w, h) = (self.request.width, self.request.height);
        if mode.uses_image() {
            ui.weak("此模型只接受文字。参考或重绘请改用内置、本机或可编辑的 API。");
            self.compose.moss.confirmed = None;
            return false;
        }
        let Ok(credits) = quote(w, h) else {
            ui.weak("MOSS 尺寸需为 16 的倍数，每边 256 至 2048，总像素不超过 2097152。");
            self.compose.moss.confirmed = None;
            return false;
        };
        let fresh = self.moss_confirmation();
        let mut agreed = self.compose.moss.confirmed.as_ref() == Some(&fresh);
        if self.art.memory.records.first().is_some_and(|r| r.source == Source::Moss.name()
            && r.draft.prompt == self.request.prompt && r.draft.width == w && r.draft.height == h) {
            ui.weak("最近已有相同描述与尺寸，重新生成将另行计费。可先查看历史。");
        }
        ui.weak(format!("单张约 ¥{:.2} · {credits} 积分 · 不开智能改写", credits as f32 * 0.05));
        ui.checkbox(&mut agreed, "同意向 MOSS 发送本次文字并付费生成 1 张");
        self.compose.moss.confirmed = agreed.then_some(fresh);
        agreed
    }

    pub(super) fn retry_download(&mut self, ctx: &egui::Context,
                                  tools: &crate::runtime_tools::Tools, index: usize) -> Result<(), String> {
        if self.working() {return Err("请等待当前任务完成。".into())}
        let record = self.art.memory.records.get(index).ok_or("任务不存在")?;
        let base = self.art.memory.base.as_ref().ok_or("本机素材库不可用")?;
        if record.source != Source::Moss.name() || !valid(&record.tag) || record.state != "可重试下载" {
            return Err("此任务无法下载。".into());
        }
        let payload = serde_json::to_vec(&serde_json::json!({
            "engine": "moss_download", "download_only":true, "art_root":base, "request_tag":record.tag,
        })).map_err(|_| "无法建立恢复任务")?;
        let (send, receive) = mpsc::channel();
        let (events, progress) = mpsc::channel();
        let cancel = Arc::new(AtomicBool::new(false));
        self.art.batch = Batch::default();
        self.art.batch.progress = Some(progress);
        self.art.batch.prompts = vec![record.draft.prompt.clone()];
        self.art.batch.record = record.tag.clone();
        self.art.batch.note = "仅下载现有结果，不会重新生图";
        self.art.previous = None;
        self.pending = Some(receive);
        self.cancellation = Some(cancel.clone());
        self.started = Some(Instant::now());
        let ctx = ctx.clone();
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        std::thread::spawn(move || {
            let _ = send.send(run_worker(&python, &root, payload, cancel,
                                         Duration::from_secs(130), &events, 0));
            ctx.request_repaint();
        });
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn moss_is_text_only_scoped_and_billed_by_area() {
        let mut panel = Panel::default();
        panel.compose.source = Source::Moss;
        panel.request.prompt = "成年旅人，墨绿短发".into();
        panel.compose.token = "OTHER-PROVIDER".into();
        panel.compose.moss.session = "UNIT-TEST".into();
        assert!(panel.compose.payload(&panel.request, "private-character-id").is_err());
        panel.compose.send_prompt = true;
        let data = panel.compose.payload(&panel.request, "private-character-id").unwrap();
        let job: serde_json::Value = serde_json::from_slice(&data).unwrap();
        assert_eq!(job["model"], MODEL);
        assert_eq!(job["token"], "UNIT-TEST");
        assert_eq!(job["approved_credits"], 4);
        assert_eq!(job["prompt_enhance"], false);
        assert!(job.get("reference").is_none() && job.get("endpoint").is_none());
        assert!(!job.to_string().contains("OTHER-PROVIDER"));
        assert!(!job.to_string().contains("private-character-id"));
        assert_eq!(quote(768, 1280), Ok(4));
        assert_eq!(quote(1024, 1536), Ok(6));
        assert!(quote(2048, 2048).is_err() && quote(2048, 511).is_err());
        let confirmed = panel.moss_confirmation();
        panel.request.width = 1280;
        assert_ne!(confirmed, panel.moss_confirmation());
        assert!(!String::from_utf8(confirmed).unwrap().contains("UNIT-TEST"));
        assert!(!serde_json::to_string(&panel.draft()).unwrap().contains("UNIT-TEST"));
    }

    #[test]
    fn saved_moss_image_survives_a_lost_ui_response_once() {
        let root = tempfile::tempdir().unwrap();
        let mut memory = Memory::load_at(Some(root.path().to_owned()));
        let tag = "a".repeat(32);
        memory.records.push(Record {draft: Default::default(), source: Source::Moss.name().into(),
            state: "运行中".into(), with_image:false, tag:tag.clone()});
        memory.save().unwrap();
        std::fs::create_dir(root.path().join("Moss")).unwrap();
        let path = root.path().join(format!("Moss/{tag}.json"));
        let mut receipt = serde_json::json!({"version":1,"tag":tag,"model":MODEL,"state":"retry_download","estimated_credits":4});
        std::fs::write(root.path().join(format!("Moss/{tag}.bin")), b"unit").unwrap();
        std::fs::write(&path, receipt.to_string()).unwrap();
        let mut recovered = Memory::load_at(Some(root.path().to_owned()));
        assert_eq!(recovered.records[0].state, "可重试下载");
        receipt["state"] = "ready".into();
        std::fs::write(&path, receipt.to_string()).unwrap();
        image::RgbaImage::new(4,4).save(root.path().join(format!("{tag}.png"))).unwrap();
        recovered.reconcile_moss();
        recovered.save().unwrap();
        let next = Memory::load_at(Some(root.path().to_owned()));
        assert_eq!(next.assets.len(), 1);
        assert_eq!(next.assets[0].id, tag);
        assert!(next.path(&tag).unwrap().is_file());
        assert!(next.records[0].state.starts_with("已入库"));
    }

    #[test]
    fn export_control_pair_without_credentials_or_network() {
        let prompt = "画一位原创的成年女性星图修复师，二次元风格。孔雀蓝色的及肩直发，琥珀色眼睛，耳侧别一枚小小的黄铜星形发卡。象牙白短夹克配深蓝翻领，内穿赭色衬衣，深蓝及膝百褶裙，棕色系带短靴。全身站姿，神情温和又专注。";
        let mut panel = Panel::default();
        panel.compose.source = Source::Moss;
        panel.compose.moss.session = "TEST-ONLY".into();
        panel.compose.send_prompt = true;
        panel.request.prompt = prompt.into();
        panel.request.width = 768;
        panel.request.height = 1280;
        panel.request.seed = 170121;
        let mut pair = vec![];
        for purpose in [brief::Purpose::Free, brief::Purpose::Model] {
            panel.compose.purpose = purpose;
            let bytes = panel.compose.payload(&panel.request, "").unwrap();
            let mut job: serde_json::Value = serde_json::from_slice(&bytes).unwrap();
            job.as_object_mut().unwrap().remove("token");
            job["steps"] = 32.into();
            job["guidance"] = 3.into();
            assert_eq!(job["approved_credits"], 4);
            pair.push(job);
        }
        assert_eq!(pair[0]["prompt"], prompt);
        assert!(pair[1]["prompt"].as_str().unwrap().starts_with(prompt));
        assert!(pair[1]["prompt"].as_str().unwrap().contains("领口"));
        assert!(pair[1]["prompt"].as_str().unwrap().contains("正面平视"));
        if let Some(path) = std::env::var_os("STUDIO_MOSS_TEST_RECIPE") {
            let mut file = std::fs::OpenOptions::new().write(true).create_new(true).open(path).unwrap();
            serde_json::to_writer_pretty(&mut file, &pair).unwrap();
        }
    }
}
