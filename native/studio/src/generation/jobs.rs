use super::*;
use std::sync::mpsc;

#[derive(Clone, Debug, Default, Deserialize)]
pub(super) struct Progress {
    pub stage: String,
    pub step: u32,
    pub total: u32,
    #[serde(default)]
    pub png: String,
    #[serde(default)]
    pub reason: String,
}
impl Progress {
    fn decode_preview(&self, ctx: &egui::Context) -> Option<egui::TextureHandle> {
        use base64::{Engine, engine::general_purpose::STANDARD};
        if self.png.len() > 72 * 1024 || self.step == 0 || self.step >= self.total {
            return None;
        }
        let bytes = STANDARD.decode(&self.png).ok()?;
        let reader =
            image::ImageReader::with_format(std::io::Cursor::new(&bytes), image::ImageFormat::Png);
        let (w, h) = reader.into_dimensions().ok()?;
        if w == 0 || h == 0 || w.max(h) > 128 {
            return None;
        }
        let image = image::load_from_memory_with_format(&bytes, image::ImageFormat::Png)
            .ok()?
            .into_rgba8();
        Some(ctx.load_texture(
            "采样缩略图",
            egui::ColorImage::from_rgba_unmultiplied([w as usize, h as usize], image.as_raw()),
            egui::TextureOptions::LINEAR,
        ))
    }
    pub fn text(&self) -> String {
        if self.stage == "step" && self.total > 0 {
            return format!("扩散采样  {}/{}", self.step, self.total);
        }
        match self.stage.as_str() {
            "prepare" => "准备描述",
            "reference" => "读取参考与遮罩",
            "load" => "校验并载入内置模型",
            "synthesis" => "编码画面与描述",
            "decode" => "解码及安全检查",
            "wait" => "等待服务返回图片",
            "download" => "下载并核对图片",
            "composite" => "贴回重绘区",
            "save" => "写入并验证图片",
            _ => "正在等待生成组件",
        }
        .into()
    }
}
pub(super) type Events = mpsc::Sender<(usize, Progress)>;

fn task_seed(source: Source, requested: i64) -> i64 {
    // Resolve once per batch. A failed/partial job and its retry must use the
    // same seed, and related views can share noise across all three poses.
    if matches!(source, Source::Builtin | Source::Local | Source::Moss) && requested == -1 {
        (uuid::Uuid::new_v4().as_u128() & 0x7fff_ffff) as i64
    } else {
        requested
    }
}

fn image_seed(seed: i64, mode: Mode, index: u32) -> i64 {
    if seed < 0 || mode.series() {
        seed
    } else {
        (seed + i64::from(index)) % 2_147_483_648
    }
}

#[derive(Default)]
pub(super) struct Batch {
    pub progress: Option<mpsc::Receiver<(usize, Progress)>>,
    pub current: Progress,
    pub prompts: Vec<String>,
    pub done: usize,
    pub index: usize,
    pub record: String,
    pub note: &'static str,
    local_edit: bool,
    preview: Option<(egui::TextureHandle, u32, u32)>,
}

impl Batch {
    fn advance(&mut self, ctx: &egui::Context, idx: usize, event: Progress) {
        if idx != self.index {
            self.preview = None;
            self.index = idx;
        }
        match event.stage.as_str() {
            "preview_off" => {
                self.preview = None;
                self.note = match event.reason.as_str() {
                    "offload" => "显存节省模式，仅显示真实进度",
                    "short" => "本轮采样较短，仅显示进度",
                    "check" => "过程图未通过检查，成品会单独检查",
                    _ => "过程图暂不可用，继续采样",
                };
            }
            "preview" => {
                if !crate::atelier::reduce_motion(ctx) {
                    self.preview = event
                        .decode_preview(ctx)
                        .map(|t| (t, event.step, event.total));
                    if self.preview.is_none() {
                        self.note = "无法读取过程图，继续采样";
                    }
                }
            }
            _ => self.current = event,
        }
    }
}

impl Panel {
    /// Safety-checked miniature of the current candidate, never an accepted product.
    pub fn sampling_preview(&self) -> Option<(&egui::TextureHandle, u32, u32, bool)> {
        let batch = &self.art.batch;
        let (image, step, total) = batch.preview.as_ref()?;
        if !self.working()
            || self
                .cancellation
                .as_ref()
                .is_some_and(|c| c.load(Ordering::Relaxed))
        {
            return None;
        }
        Some((image, *step, *total, batch.local_edit))
    }
    pub fn working(&self) -> bool {
        self.pending.is_some()
    }
    pub fn status_line(&self) -> String {
        if !self.working() {
            return self.status.clone();
        }
        if !self.active_id.is_empty() {
            if let Some(t) = self.tasks.iter().find(|v| v.id == self.active_id) {
                return format!("{}  {}%", task_status(&t.status), t.progress.min(100));
            }
            return "等待原服务上报状态".into();
        }
        let b = &self.art.batch;
        let index = if b.prompts.len() > 1 {
            format!(
                "第 {}/{} 张 · ",
                (b.index + 1).min(b.prompts.len()),
                b.prompts.len()
            )
        } else {
            String::new()
        };
        format!("{index}{}", b.current.text())
    }
    pub(super) fn launch(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        tools: &crate::runtime_tools::Tools,
        mode: Mode,
    ) -> Result<(), String> {
        if self.pending.is_some() {
            return Err("上一任务仍在执行".into());
        }
        let moss = self.compose.source == Source::Moss;
        if moss {
            if mode.uses_image() || mode.series() {
                return Err("MOSS 仅支持单张文生图，未发送参考文件。".into());
            }
            let snapshot = self.moss_confirmation();
            if self.compose.moss.confirmed.as_ref() != Some(&snapshot) || snapshot.is_empty() {
                return Err("参数已更改，请再次核对本次费用。".into());
            }
            self.compose.send_prompt = true;
        }
        let active = if mode.uses_image() {
            if self.art.refs.is_empty() {
                if self.art.relink {
                    return Err("请重新添加原参考图，或点击新建开始另一轮。".into());
                }
                if self.request.prompt.contains("部件") && self.art.context.layer.is_some() {
                    self.add_reference(self.art.context.snapshot(ctx, true));
                } else if let Some(candidate) = self.compose.history.get(self.compose.selected) {
                    self.add_reference(Reference::open(
                        ctx,
                        candidate.product.image.path(),
                        "选中候选",
                    ));
                } else {
                    self.add_reference(self.art.context.snapshot(ctx, false));
                }
                self.art.mode = mode;
            }
            let r = self
                .art
                .refs
                .first()
                .ok_or("请先添加参考图或选择画布")?
                .clone();
            if mode == Mode::Patch && !r.restricted() {
                self.show_reference(ctx, true);
                return Err("请先拖动框选重绘范围，然后再发送。".into());
            }
            Some(r)
        } else {
            None
        };
        let c = &self.compose;
        let service = c.source == Source::Service;
        if active.is_some() && service {
            return Err(
                "原服务仅支持文字，参考与重绘请切换到内置、本机或支持编辑的自定义接口。".into(),
            );
        }
        if c.source == Source::Custom && active.is_some() && !self.art.send_image {
            return Err("请核对选中图片并确认发送本次图片。".into());
        }
        if c.source == Source::Service && !c.send_prompt {
            return Err("请先同意发送本次描述。".into());
        }
        let nanos = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_nanos();
        let id = format!("native_{}_{nanos}", std::process::id());
        let base = c.prompt(&self.request.prompt);
        if base.trim().is_empty() && !mode.uses_image() {
            return Err("请输入创作要求或选择角色预设。".into());
        }
        let tag = uuid::Uuid::new_v4().simple().to_string();
        let count = if service || moss {
            1
        } else if mode.series() {
            3
        } else {
            self.request.candidates.min(4)
        };
        let payload = c.payload(&self.request, &id)?;
        let seed = task_seed(c.source, self.request.seed);
        let reduced = crate::atelier::reduce_motion(ctx);
        let preview = self.art.preview && !reduced;
        let mut jobs = Vec::new();
        let mut prompts = Vec::new();
        for n in 0..count {
            let mut data: serde_json::Value =
                serde_json::from_slice(&payload).map_err(|_| "请求无效")?;
            let (role, hint) = mode.recipe(n);
            let prompt = if hint.is_empty() {
                base.clone()
            } else if base.trim().is_empty() {
                hint.to_owned()
            } else {
                format!("{hint}, {base}")
            };
            data["prompt"] = prompt.clone().into();
            if !service {
                data["mode"] = role.into();
                if role == "new" && c.guide_figure(&prompt) {
                    data["figure_guide"] = true.into();
                }
                if moss {
                    let root = self.art.memory.base.as_ref().ok_or("请先设置可写的本机素材库。")?;
                    data["art_root"] = root.to_string_lossy().to_string().into();
                    data["request_tag"] = tag.clone().into();
                }
                if matches!(c.source, Source::Builtin | Source::Local | Source::Moss) {
                    data["seed"] = image_seed(seed, mode, n).into();
                }
                if c.source == Source::Builtin {
                    data["preview"] = preview.into();
                }
                if c.source != Source::Custom {
                    data["steps"] = self.art.steps.into();
                    data["guidance"] = self.art.guidance.into();
                }
                if let Some(reference) = active.as_ref() {
                    data["reference"] = reference.image.path().to_string_lossy().to_string().into();
                    data["strength"] = self.art.strength.into();
                    if role == "patch" {
                        if let Some(bounds) = reference.rect {
                            data["rect"] = serde_json::json!(bounds);
                        } else if let Some(mask) = &reference.layer {
                            data["mask"] = mask.path().to_string_lossy().to_string().into();
                        }
                    }
                    if c.source == Source::Custom {
                        data["send_image"] = self.art.send_image.into();
                    }
                }
            }
            let json = serde_json::to_vec(&data).map_err(|_| "任务写入失败")?;
            if json.len() > 65536 {
                return Err("请求内容过长，请精简描述。".into());
            }
            prompts.push(prompt);
            jobs.push(json);
        }
        let timeout = Duration::from_secs(if c.source == Source::Builtin {
            3 * 3600
        } else {
            1200
        });
        let mut draft = self.draft();
        if moss { draft.count = 1; }
        draft.mode = mode;
        draft.seed = seed;
        let record = Record {
            draft,
            source: c.source.name().into(),
            state: "运行中".into(),
            with_image: active.is_some(),
            tag: tag.clone(),
        };
        self.art.memory.records.insert(0, record);
        let prior = (moss && self.art.memory.records.len() > 32)
            .then(|| self.art.memory.records[32].clone());
        self.art.memory.records.truncate(32);
        self.art.memory.changed();
        if moss && let Err(e) = self.art.memory.save() {
            self.art.memory.records.remove(0);
            if let Some(record) = prior {self.art.memory.records.push(record);}
            return Err(format!("{e}。未提交计费任务。"));
        }
        self.art.previous = active.clone();
        self.art.local_session =
            (c.source == Source::Local).then(|| (c.local.clone(), c.checkpoint.clone()));
        self.started = Some(Instant::now());
        let (send, receive) = mpsc::channel();
        let (events, progress) = mpsc::channel();
        self.art.batch = Batch {
            progress: Some(progress),
            prompts,
            record: tag,
            local_edit: mode.localized(),
            note: match c.source {
                Source::Moss => "单张同步请求，不提供中间图。停止等待后结果仍会存入本机。",
                Source::Builtin if reduced => "减少动效已开启，仅显示进度",
                Source::Builtin if !preview => "本次已关闭过程图",
                Source::Builtin => "采样期间最多显示两张经检查的缩略图",
                _ => "此接口未提供过程图，等待完整结果",
            },
            ..Batch::default()
        };
        self.pending = Some(receive);
        let cancel = Arc::new(AtomicBool::new(false));
        self.cancellation = Some(cancel.clone());
        self.active_id = if service { id } else { String::new() };
        self.last_poll = None;
        self.compose.send_prompt = false;
        self.compose.moss.confirmed = None;
        self.art.send_image = false;
        self.status = String::new();
        let python = std::env::var("PYGMALION_ART_PYTHON")
            .unwrap_or_else(|_| tools.python_executable().to_owned());
        let root = tools.repo_root();
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            // Keep normalized PNG copies alive regardless of UI changes.
            let _reference = active;
            for (i, payload) in jobs.into_iter().enumerate() {
                if cancel.load(Ordering::Relaxed) {
                    break;
                }
                let _ = events.send((i, Progress::default()));
                let result = if service {
                    String::from_utf8(payload)
                        .map_err(|_| "参数编码失败".to_string())
                        .and_then(|s| generate(port, s).map_err(|e| e.to_string()))
                } else {
                    run_worker(&python, &root, payload, cancel.clone(), timeout, &events, i)
                };
                let failed = result.is_err();
                if send.send(result).is_err() {
                    break;
                }
                ctx.request_repaint();
                if failed {
                    break;
                }
            }
        });
        Ok(())
    }

    pub(super) fn poll_results(&mut self, ctx: &egui::Context) {
        let Some(rx) = self.pending.as_ref() else {
            return;
        };
        let batch = &mut self.art.batch;
        while let Some((idx, event)) = batch.progress.as_ref().and_then(|rx| rx.try_recv().ok()) {
            batch.advance(ctx, idx, event);
        }
        if crate::atelier::reduce_motion(ctx) {
            batch.preview = None;
        }
        ctx.request_repaint_after(Duration::from_millis(240));
        let cancelled = self
            .cancellation
            .as_ref()
            .is_some_and(|v| v.load(Ordering::Relaxed));
        let result = if cancelled && !self.active_id.is_empty() {
            Err("已停止等待，服务端可能仍在处理。".into())
        } else {
            match rx.try_recv() {
                Ok(res) => res,
                Err(mpsc::TryRecvError::Empty) => return,
                Err(mpsc::TryRecvError::Disconnected) => Err(if cancelled {
                    "任务已取消"
                } else {
                    "生成组件连接中断"
                }
                .into()),
            }
        };
        let prompt = batch
            .prompts
            .get(batch.done)
            .cloned()
            .unwrap_or_else(|| std::mem::take(&mut self.compose.pending_prompt));
        let result = if cancelled {
            Err("已取消本地等待。服务端已接收的请求可能继续计算。".into())
        } else {
            result
        };
        match result.and_then(|p| Candidate::load(ctx, p, prompt)) {
            Ok(mut candidate) => {
                if !batch.record.is_empty() {
                    candidate.origin = self.art.previous.clone();
                }
                self.status = candidate.product.notices.clone();
                self.compose.history.insert(0, candidate);
                self.compose.history.truncate(4);
                self.compose.selected = 0;
                batch.done += 1;
                self.art.arrived = Some(Instant::now());
                if batch.done < batch.prompts.len() {
                    ctx.request_repaint();
                    return;
                }
            }
            Err(e) => {
                self.status = if batch.done > 0 {
                    format!("已保留 {} 张，后续任务中断。{e}", batch.done)
                } else {
                    e
                };
            }
        }
        if let Some(r) = self
            .art
            .memory
            .records
            .iter_mut()
            .find(|r| r.tag == batch.record)
        {
            r.state = if cancelled {
                "已取消".into()
            } else if batch.done == batch.prompts.len() {
                format!("已完成 {} 张", batch.done)
            } else {
                format!("失败，已完成 {} 张", batch.done)
            };
            self.art.memory.changed();
        }
        self.art.memory.reconcile_moss();
        self.art.batch = Batch::default();
        self.pending = None;
        self.cancellation = None;
        self.started = None;
        self.active_id.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use base64::{Engine, engine::general_purpose::STANDARD};
    use std::io::Write;

    #[test]
    fn resolved_batch_is_repeatable_and_series_share_the_seed() {
        let seed = task_seed(Source::Builtin, -1);
        assert!((0..=i32::MAX as i64).contains(&seed));
        assert_eq!(task_seed(Source::Builtin, seed), seed);
        assert_eq!(image_seed(i32::MAX as i64, Mode::New, 2), 1);
        assert_eq!(image_seed(seed, Mode::Views, 2), seed);
        assert_eq!(image_seed(seed, Mode::Expressions, 1), seed);
        assert_eq!(task_seed(Source::Custom, -1), -1);
    }

    #[test]
    fn progress_reads_all_complete_events_once() {
        let f = tempfile::NamedTempFile::new().unwrap();
        let mut out = std::fs::OpenOptions::new()
            .append(true)
            .open(f.path())
            .unwrap();
        let mut cursor = 0;
        let (tx, rx) = mpsc::channel();
        let row = br#"{"stage":"step","step":2,"total":9}"#;
        out.write_all(row).unwrap();
        read_progress(f.as_file(), &mut cursor, &tx, 2);
        assert_eq!(cursor, 0);
        assert!(rx.try_recv().is_err());
        out.write_all(b"\ninvalid\n").unwrap();
        out.write_all(row).unwrap();
        out.write_all(b"\n").unwrap();
        for _ in 0..2 {
            read_progress(f.as_file(), &mut cursor, &tx, 2);
        }
        assert_eq!(
            rx.try_iter().map(|(i, p)| (i, p.step)).collect::<Vec<_>>(),
            [(2, 2), (2, 2)]
        );
    }

    #[test]
    fn preview_is_bounded_and_cleared_on_new_candidate_or_rejection() {
        let ctx = egui::Context::default();
        let mut batch = Batch::default();
        let frame = |width| {
            let mut data = std::io::Cursor::new(Vec::new());
            image::RgbaImage::new(width, 96)
                .write_to(&mut data, image::ImageFormat::Png)
                .unwrap();
            Progress {
                stage: "preview".into(),
                step: 5,
                total: 8,
                png: STANDARD.encode(data.into_inner()),
                ..Default::default()
            }
        };
        batch.advance(&ctx, 0, frame(128));
        assert_eq!(batch.preview.as_ref().unwrap().0.size(), [128, 96]);
        batch.advance(&ctx, 1, Progress::default());
        assert!(batch.preview.is_none());
        batch.advance(&ctx, 1, frame(129));
        assert!(batch.preview.is_none());
        batch.advance(&ctx, 1, frame(96));
        batch.advance(
            &ctx,
            1,
            Progress {
                stage: "preview_off".into(),
                reason: "check".into(),
                ..Default::default()
            },
        );
        assert!(batch.preview.is_none() && batch.note.contains("检查"));
    }
}
