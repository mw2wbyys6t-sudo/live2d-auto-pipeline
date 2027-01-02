use super::*;

impl CompanionChat {
    pub fn select_pet(&mut self, id: &str, name: &str) {
        let id = if id == "pet_default" {
            "default_pet"
        } else {
            id
        };
        if self.character_id != id {
            if let Some(flag) = self.cancel_flag.take() {
                flag.store(true, Ordering::Relaxed);
            }
            let mut service = std::mem::take(&mut self.service);
            service.change_character();
            *self = Self {
                character_id: id.into(),
                service,
                ..Default::default()
            };
            self.ensure_loaded();
        }
        self.character_name = name.into();
    }
    pub fn take_gesture(&mut self) -> Option<String> {
        self.pending_gesture.take()
    }

    pub(super) fn local_reply(&mut self, text: &str, proactive: bool) {
        let (gesture, emotion, reply) = if text.contains("跳舞") || text.contains("舞蹈") {
            ("dance", "happy", "来，跟我一起打拍子！".to_string())
        } else if text.contains("挥手") || text.contains("你好") || proactive {
            (
                "wave",
                "smile",
                format!("你好呀，我是{}。今天一起做点什么？", self.character_name),
            )
        } else if text.contains("记得") || text.contains("记忆") {
            (
                "nod",
                "smile",
                if self.include_memories {
                    self.memories
                        .last()
                        .map(|m| format!("你最近告诉我，{m}"))
                        .unwrap_or_else(|| "还没有保存记忆，可以在下面添加一条。".into())
                } else {
                    "你已关闭使用记忆，本次不读取。".into()
                },
            )
        } else if text.contains("累") || text.contains("难过") || text.contains("伤心") {
            (
                "nod",
                "sad",
                "让眼睛和肩膀休息一会儿吧。我在这里陪你。".into(),
            )
        } else if text.contains("点头") || text.contains("加油") {
            ("nod", "happy", "嗯！今天的进度也值得庆祝。".into())
        } else {
            (
                "look",
                "neutral",
                "离线互动支持挥手、点头、跳舞、问候和回忆。开放式对话请切换到模型服务。".into(),
            )
        };
        self.pending_gesture = Some(gesture.into());
        self.emotion = emotion.into();
        self.messages.push(ChatMessage {
            role: "assistant".into(),
            content: reply,
            emotion: self.emotion.clone(),
        });
        self.status = "已用离线规则回应。动作根据角色资源匹配。".into();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn gesture_local_memory_and_switch_are_scoped() {
        let mut chat = CompanionChat {
            local_actions: true,
            ..Default::default()
        };
        chat.memories.push("private".into());
        chat.include_memories = false;
        let ctx = egui::Context::default();
        chat.send_message(&ctx, 0, "你记得什么？".into(), false);
        assert!(!chat.messages.last().unwrap().content.contains("private"));
        chat.send_message(&ctx, 0, "跳舞".into(), false);
        assert_eq!(chat.take_gesture().as_deref(), Some("dance"));
        assert!(chat.rx.is_none());
        chat.select_pet("test-second", "Second");
        assert!(chat.messages.is_empty());
        assert!(!chat.memories.iter().any(|m| m == "private"));
    }
}
