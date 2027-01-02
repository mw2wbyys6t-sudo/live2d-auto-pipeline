use std::{
    fs,
    io::{BufRead, BufReader},
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

use eframe::egui::{self, RichText};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::{api, i18n::Lang, param_mixer::ExpressionPreset, theme, workspace_store};

mod custom;
mod local;

pub const MAX_MEMORIES: usize = 20;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ChatMessage {
    pub role: String, // "user" | "assistant"
    pub content: String,
    #[serde(default)]
    pub emotion: String,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
struct PersistedPersona {
    persona: String,
    memories: Vec<String>,
    include_memories: bool,
    proactive_enabled: bool,
    #[serde(default)]
    local_actions:bool,
}

enum StreamEvent {
    Delta(String),
    Emotion(String),
    Done(Result<String, String>),
}

pub struct ChatUiSignals {
    pub speak_text: Option<String>,
    pub emotion_preset: Option<ExpressionPreset>,
}

pub struct CompanionChat {
    pub character_id: String,
    pub character_name: String,
    pub persona_prompt: String,
    pub memories: Vec<String>,
    pub new_memory_input: String,
    pub include_memories: bool,
    pub proactive_enabled: bool,
    pub emotion: String,
    pub input: String,
    pub messages: Vec<ChatMessage>,
    pub status: String,
    pub streaming_reply: String,
    last_interaction: Instant,
    cancel_flag: Option<Arc<AtomicBool>>,
    rx: Option<mpsc::Receiver<StreamEvent>>,
    loaded_persona: bool,
    service: custom::Service,
    local_actions: bool,
    pending_gesture: Option<String>,
}

impl Default for CompanionChat {
    fn default() -> Self {
        Self {
            character_id: "default_pet".into(),
            character_name: "默认桌宠".into(),
            persona_prompt: "你是一个温柔、活泼、会关心创作者的二次元桌宠伙伴，回复简洁自然。".into(),
            memories: Vec::new(),
            new_memory_input: String::new(),
            include_memories: true,
            proactive_enabled: false,
            emotion: "smile".into(),
            input: String::new(),
            messages: Vec::new(),
            status: "可设置角色性格，添加最多 20 条记忆".into(),
            streaming_reply: String::new(),
            last_interaction: Instant::now(),
            cancel_flag: None,
            rx: None,
            loaded_persona: false,
            service: Default::default(),
            local_actions:false,
            pending_gesture:None,
        }
    }
}

impl CompanionChat {
    fn persona_path(&self) -> Option<PathBuf> {
        let safe_id: String = self
            .character_id
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
            .take(48)
            .collect();
        if safe_id.is_empty() {
            return None;
        }
        let root = workspace_store::WorkspaceLayout::default_root()?;
        Some(root.join("chat").join(format!("{safe_id}.json")))
    }

    fn ensure_loaded(&mut self) {
        if self.loaded_persona {
            return;
        }
        self.loaded_persona = true;
        if let Some(path) = self.persona_path()
            && let Ok(bytes) = fs::read(path)
            && let Ok(saved) = serde_json::from_slice::<PersistedPersona>(&bytes)
        {
            if !saved.persona.trim().is_empty() {
                self.persona_prompt = saved.persona;
            }
            self.memories = saved.memories.into_iter().take(MAX_MEMORIES).collect();
            self.include_memories = saved.include_memories;
            self.proactive_enabled = saved.proactive_enabled;
            self.local_actions=saved.local_actions;
        }
    }

    fn persist_persona(&self) {
        let Some(path) = self.persona_path() else {
            return;
        };
        let doc = PersistedPersona {
            persona: self.persona_prompt.clone(),
            memories: self.memories.clone(),
            include_memories: self.include_memories,
            proactive_enabled: self.proactive_enabled,
            local_actions:self.local_actions,
        };
        let _ = workspace_store::write_json_atomic(&path, &doc);
    }

    pub fn poll(&mut self, ctx: &egui::Context, port: u16) -> Option<ExpressionPreset> {
        self.ensure_loaded();
        let mut emotion_change = None;
        let mut finished = false;
        if let Some(rx) = &self.rx {
            while let Ok(ev) = rx.try_recv() {
                match ev {
                    StreamEvent::Delta(chunk) => {
                        self.streaming_reply.push_str(&chunk);
                    }
                    StreamEvent::Emotion(emo) => {
                        self.emotion = emo.clone();
                        emotion_change = map_emotion_preset(&emo);
                    }
                    StreamEvent::Done(Ok(full)) => {
                        let content = if !full.trim().is_empty() {
                            full
                        } else {
                            std::mem::take(&mut self.streaming_reply)
                        };
                        let detected = detect_emotion(&content, &self.emotion);
                        self.emotion = detected.clone();
                        emotion_change = map_emotion_preset(&detected);
                        if !content.trim().is_empty() {
                            self.messages.push(ChatMessage {
                                role: "assistant".into(),
                                content,
                                emotion: detected,
                            });
                        }
                        self.streaming_reply.clear();
                        self.status = "回复完成，可点击朗读".into();
                        self.last_interaction = Instant::now();
                        finished = true;
                    }
                    StreamEvent::Done(Err(err)) => {
                        self.streaming_reply.clear();
                        self.status = if err.to_ascii_lowercase().contains("connection refused") {
                            "本机对话服务未连接，请检查模型或选择自定义服务".into()
                        } else {
                            format!("对话请求失败：{err}")
                        };
                        finished = true;
                    }
                }
            }
        }
        if finished {
            self.rx = None;
            self.cancel_flag = None;
        }
        // Optional 5-minute idle proactive greeting
        if self.proactive_enabled
            && self.rx.is_none()
            && self.last_interaction.elapsed() >= Duration::from_secs(300)
        {
            self.last_interaction = Instant::now();
            self.send_message(
                ctx,
                port,
                "（创作者已经安静工作了一会儿，请用一句温暖简短的话主动打招呼）".into(),
                true,
            );
        }
        emotion_change
    }

    pub(crate) fn cancel_for_switch(&mut self){
        if let Some(flag)=self.cancel_flag.take(){flag.store(true,Ordering::Relaxed);}
        self.rx=None;
    }
    pub fn send_message(
        &mut self,
        ctx: &egui::Context,
        port: u16,
        user_text: String,
        proactive: bool,
    ) {
        let trimmed = user_text.trim().to_owned();
        if trimmed.is_empty() || self.rx.is_some() {
            return;
        }
        let service = match if self.local_actions { Ok(None) }else{self.service.request()} {
            Ok(service) => service,
            Err(err) => { self.status = err.to_string(); if !proactive{self.input=trimmed;}return; }
        };
        if !proactive {
            self.messages.push(ChatMessage {
                role: "user".into(),
                content: trimmed.clone(),
                emotion: String::new(),
            });
        }
        self.streaming_reply.clear();
        self.last_interaction = Instant::now();
        self.status = "正在生成回复…".into();

        if self.local_actions {
            self.local_reply(&trimmed,proactive);
            ctx.request_repaint();
            return;
        }
        let mut system_prompt = self.persona_prompt.trim().to_owned();
        if self.include_memories && !self.memories.is_empty() {
            system_prompt.push_str("\n\n【角色记忆】\n");
            for m in &self.memories {
                system_prompt.push_str("- ");
                system_prompt.push_str(m);
                system_prompt.push('\n');
            }
        }
        let history: Vec<Value> = self
            .messages
            .iter()
            .rev()
            .take(12)
            .rev()
            .map(|m| serde_json::json!({"role": m.role, "content": m.content}))
            .collect();
        let payload = serde_json::json!({
            "message": trimmed,
            "character_id": self.character_id,
            "persona": system_prompt,
            "emotion": self.emotion,
            "history": history,
        });

        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_worker = Arc::clone(&cancel);
        let (tx, rx) = mpsc::channel();
        self.cancel_flag = Some(cancel);
        self.rx = Some(rx);
        let ctx = ctx.clone();

        std::thread::spawn(move || {
            let result = match service {
                Some(service) => service.reply(&payload, proactive, &cancel_worker),
                None => stream_chat_request(port, payload, &cancel_worker, &tx, &ctx),
            };
            let _ = tx.send(StreamEvent::Done(result));
            ctx.request_repaint();
        });
    }

    pub fn draw_inline(
        &mut self,
        ui: &mut egui::Ui,
        ctx: &egui::Context,
        port: u16,
        lang: Lang,
    ) -> ChatUiSignals {
        self.ensure_loaded();
        let mut signals = ChatUiSignals {
            speak_text: None,
            emotion_preset: None,
        };
        let busy = self.rx.is_some();

        ui.label(
            RichText::new(&self.status)
                .size(11.0)
                .color(theme::text_secondary()),
        );
        ui.add_space(4.0);

        ui.add_enabled_ui(!busy, |ui|{
            if ui.checkbox(&mut self.local_actions,"离线互动 · 规则回应，不联网").changed(){
                self.persist_persona();
            }
            if self.local_actions {ui.small("试试「挥手」「跳舞」「你记得什么」");}
            else {self.service.draw(ui);}
        });

        // Quick emotion selector
        ui.horizontal_wrapped(|ui| {
            ui.label(RichText::new("当前情绪:").size(11.0).color(theme::text_muted()));
            for (code, label) in [
                ("neutral", "自然"),
                ("smile", "微笑"),
                ("happy", "开心"),
                ("shy", "害羞"),
                ("surprised", "惊讶"),
                ("sad", "难过"),
                ("angry", "生气"),
            ] {
                if ui.selectable_label(self.emotion == code, label).clicked() {
                    self.emotion = code.into();
                    signals.emotion_preset = map_emotion_preset(code);
                }
            }
        });
        ui.add_space(4.0);

        // Message history
        egui::ScrollArea::vertical()
            .id_salt("companion-chat-history")
            .max_height(190.0)
            .stick_to_bottom(true)
            .show(ui, |ui| {
                if self.messages.is_empty() && self.streaming_reply.is_empty() {
                    ui.label(
                        RichText::new(lang.pick(
                            "暂无对话记录。发送消息即可与角色实时交流，并用本地离线音色朗读回复。",
                            "No messages yet. Send a message to chat and speak with local offline TTS.",
                        ))
                        .size(11.0)
                        .color(theme::text_muted()),
                    );
                }
                for msg in &self.messages {
                    let is_user = msg.role == "user";
                    let fill = if is_user {
                        theme::accent_lavender_bg()
                    } else {
                        theme::bg_elevated()
                    };
                    egui::Frame::new()
                        .fill(fill)
                        .corner_radius(egui::CornerRadius::same(6))
                        .inner_margin(egui::Margin::same(6))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());
                            let header = if is_user {
                                "我".to_owned()
                            } else if msg.emotion.is_empty() {
                                self.character_name.clone()
                            } else {
                                format!("{} · {}", self.character_name, msg.emotion)
                            };
                            ui.label(RichText::new(header).size(10.5).strong().color(theme::accent_cyan()));
                            ui.label(RichText::new(&msg.content).size(11.5));
                        });
                    ui.add_space(4.0);
                }
                if !self.streaming_reply.is_empty() {
                    egui::Frame::new()
                        .fill(theme::badge_cyan_bg())
                        .corner_radius(egui::CornerRadius::same(6))
                        .inner_margin(egui::Margin::same(6))
                        .show(ui, |ui| {
                            ui.set_width(ui.available_width());
                            ui.label(RichText::new(format!("{}（输入中…）", self.character_name)).size(10.5).strong());
                            ui.label(RichText::new(&self.streaming_reply).size(11.5));
                        });
                }
            });

        ui.add_space(4.0);
        ui.add(
            egui::TextEdit::multiline(&mut self.input)
                .desired_rows(2)
                .desired_width(f32::INFINITY)
                .hint_text("和角色说点什么…"),
        );
        ui.add_space(4.0);
        ui.horizontal_wrapped(|ui| {
            let can_send = !busy && !self.input.trim().is_empty();
            if ui
                .add_enabled(can_send, theme::primary_btn("发送对话", can_send))
                .clicked()
            {
                let text = std::mem::take(&mut self.input);
                self.send_message(ctx, port, text, false);
            }
            if busy && ui.button("停止生成").clicked() {
                if let Some(flag)=self.cancel_flag.take(){flag.store(true, Ordering::Relaxed);}
                self.rx=None;
                self.streaming_reply.clear();
                self.status="已停止接收回复".into();
            }
            if ui
                .add_enabled(!busy, egui::Button::new("立即打招呼").small())
                .clicked()
            {
                self.send_message(ctx, port, "你好呀，打个招呼吧！".into(), true);
            }
            if let Some(last_bot) = self
                .messages
                .iter()
                .rev()
                .find(|m| m.role == "assistant" && !m.content.trim().is_empty())
                && ui.small_button("朗读最新回复").clicked()
            {
                signals.speak_text = Some(last_bot.content.clone());
            }
            if !self.messages.is_empty() && ui.small_button("清空").clicked() {
                self.messages.clear();
            }
        });

        ui.add_space(6.0);
        ui.collapsing("人设提示词与本地记忆（最多 20 条）", |ui| {
            if ui
                .add(
                    egui::TextEdit::multiline(&mut self.persona_prompt)
                        .desired_rows(2)
                        .desired_width(f32::INFINITY),
                )
                .changed()
            {
                self.persist_persona();
            }
            ui.horizontal(|ui| {
                if ui
                    .checkbox(&mut self.include_memories, "对话附带本地记忆")
                    .changed()
                {
                    self.persist_persona();
                }
                if ui
                    .checkbox(&mut self.proactive_enabled, "空闲 5 分钟主动问候")
                    .changed()
                {
                    self.persist_persona();
                }
            });
            ui.horizontal(|ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut self.new_memory_input)
                        .hint_text("添加一条角色记忆…")
                        .desired_width(180.0),
                );
                if ui
                    .add_enabled(
                        self.memories.len() < MAX_MEMORIES && !self.new_memory_input.trim().is_empty(),
                        egui::Button::new("添加").small(),
                    )
                    .clicked()
                {
                    self.memories.push(self.new_memory_input.trim().to_owned());
                    self.new_memory_input.clear();
                    self.persist_persona();
                }
            });
            let mut remove_idx: Option<usize> = None;
            for (idx, mem) in self.memories.iter().enumerate() {
                ui.horizontal(|ui| {
                    ui.label(RichText::new(format!("• {mem}")).size(10.5));
                    if ui.small_button("×").clicked() {
                        remove_idx = Some(idx);
                    }
                });
            }
            if let Some(idx) = remove_idx {
                self.memories.remove(idx);
                self.persist_persona();
            }
        });

        signals
    }
}

fn stream_chat_request(
    port: u16,
    payload: Value,
    cancel: &AtomicBool,
    tx: &mpsc::Sender<StreamEvent>,
    ctx: &egui::Context,
) -> Result<String, String> {
    let url = format!("http://127.0.0.1:{port}/api/chat/stream");
    let body_str = serde_json::to_string(&payload).map_err(|e| e.to_string())?;
    let agent = api::agent(Duration::from_secs(90));
    let mut resp = match agent
        .post(&url)
        .header("Content-Type", "application/json")
        .send(body_str.clone())
    {
        Ok(r) => r,
        Err(_) => {
            // Fallback to non-streaming POST /api/chat
            let fallback_url = format!("http://127.0.0.1:{port}/api/chat");
            let mut r = agent
                .post(&fallback_url)
                .header("Content-Type", "application/json")
                .send(body_str)
                .map_err(|e| e.to_string())?;
            let status = r.status().as_u16();
            let text = r.body_mut().read_to_string().map_err(|e| e.to_string())?;
            if status >= 400 {
                return Err(format!("HTTP {status}: {text}"));
            }
            let val: Value = serde_json::from_str(&text).map_err(|e| e.to_string())?;
            let reply = val
                .get("data")
                .and_then(|d| d.get("reply").or_else(|| d.get("content")))
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_owned();
            return Ok(reply);
        }
    };
    let status = resp.status().as_u16();
    if status >= 400 {
        let err_body = resp.body_mut().read_to_string().unwrap_or_default();
        return Err(format!("HTTP {status}: {err_body}"));
    }
    let reader = BufReader::new(resp.body_mut().as_reader());
    let mut full = String::new();
    for line_res in reader.lines() {
        if cancel.load(Ordering::Relaxed) {
            break;
        }
        let line = match line_res {
            Ok(l) => l,
            Err(_) => break,
        };
        if let Some(parsed) = parse_sse_line(&line) {
            match parsed {
                SseChunk::Delta(d) => {
                    full.push_str(&d);
                    let _ = tx.send(StreamEvent::Delta(d));
                    ctx.request_repaint();
                }
                SseChunk::Emotion(e) => {
                    let _ = tx.send(StreamEvent::Emotion(e));
                }
                SseChunk::Done => break,
            }
        }
    }
    Ok(full)
}

#[derive(Debug, PartialEq, Eq)]
enum SseChunk {
    Delta(String),
    Emotion(String),
    Done,
}

fn parse_sse_line(line: &str) -> Option<SseChunk> {
    let trimmed = line.trim();
    let data = trimmed.strip_prefix("data:")?.trim();
    if data.is_empty() {
        return None;
    }
    if data == "[DONE]" {
        return Some(SseChunk::Done);
    }
    if let Ok(val) = serde_json::from_str::<Value>(data) {
        if val.get("done").and_then(|v| v.as_bool()) == Some(true) {
            return Some(SseChunk::Done);
        }
        if let Some(emo) = val.get("emotion").and_then(|v| v.as_str())
            && !emo.is_empty()
        {
            return Some(SseChunk::Emotion(emo.to_owned()));
        }
        if let Some(delta) = val
            .get("delta")
            .or_else(|| val.get("content"))
            .or_else(|| val.get("reply"))
            .and_then(|v| v.as_str())
            && !delta.is_empty()
        {
            return Some(SseChunk::Delta(delta.to_owned()));
        }
        return None;
    }
    Some(SseChunk::Delta(data.to_owned()))
}

pub fn detect_emotion(text: &str, fallback: &str) -> String {
    if text.contains("开心") || text.contains("太棒") || text.contains("哈哈") {
        "happy".into()
    } else if text.contains("害羞") || text.contains("脸红") || text.contains("不好意思") {
        "shy".into()
    } else if text.contains("惊讶") || text.contains("哇") || text.contains("居然") {
        "surprised".into()
    } else if text.contains("难过") || text.contains("抱歉") || text.contains("委屈") {
        "sad".into()
    } else if text.contains("生气") || text.contains("哼") {
        "angry".into()
    } else {
        fallback.to_owned()
    }
}

pub fn map_emotion_preset(emotion: &str) -> Option<ExpressionPreset> {
    match emotion {
        "neutral" => Some(ExpressionPreset::Neutral),
        "smile" => Some(ExpressionPreset::Smile),
        "happy" => Some(ExpressionPreset::Happy),
        "surprised" => Some(ExpressionPreset::Surprised),
        "angry" => Some(ExpressionPreset::Angry),
        "sad" => Some(ExpressionPreset::Sad),
        "shy" => Some(ExpressionPreset::Shy),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sse_line_parsing_handles_json_plain_and_done() {
        assert_eq!(
            parse_sse_line("data: {\"delta\":\"你好\"}"),
            Some(SseChunk::Delta("你好".into()))
        );
        assert_eq!(
            parse_sse_line("data: {\"emotion\":\"happy\"}"),
            Some(SseChunk::Emotion("happy".into()))
        );
        assert_eq!(parse_sse_line("data: [DONE]"), Some(SseChunk::Done));
        assert_eq!(parse_sse_line("event: ping"), None);
    }

    #[test]
    fn emotion_detection_maps_to_expression_presets() {
        assert_eq!(detect_emotion("哈哈太棒了！", "neutral"), "happy");
        assert_eq!(map_emotion_preset("happy"), Some(ExpressionPreset::Happy));
        assert_eq!(map_emotion_preset("shy"), Some(ExpressionPreset::Shy));
    }
}
