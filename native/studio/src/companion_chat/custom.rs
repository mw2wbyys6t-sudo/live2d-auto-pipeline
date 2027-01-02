//! A separate client with no studio credentials, cookies or automatic redirects.
use super::*;
use ureq::tls::{RootCerts, TlsConfig, TlsProvider};
use url::{Host, Url};

#[derive(Default)]
pub(super) struct Service {
    enabled: bool,
    base: String,
    model: String,
    token: String,
    consent: bool,
}

pub(super) struct Request {
    endpoint: Url,
    model: String,
    token: String,
}

impl Service {
    pub(super) fn change_character(&mut self) {
        // Approval for one pet's history is not permission to send another's.
        self.consent = false;
    }

    pub(super) fn draw(&mut self, ui: &mut egui::Ui) {
        egui::CollapsingHeader::new(if self.enabled {
            "对话服务 · 自定义"
        } else {
            "对话服务 · 本机"
        })
        .show(ui, |ui| {
            if ui.checkbox(&mut self.enabled, "自定义对话 API").changed() {
                self.consent = false;
                self.token.clear();
            }
            if !self.enabled {
                return;
            }
            ui.label("服务地址");
            if ui
                .add(egui::TextEdit::singleline(&mut self.base).hint_text("https://域名/v1"))
                .changed()
            {
                self.consent = false;
                self.token.clear();
            }
            ui.label("模型名称");
            if ui.text_edit_singleline(&mut self.model).changed() {
                self.consent = false;
            }
            ui.add(
                egui::TextEdit::singleline(&mut self.token)
                    .password(true)
                    .hint_text("密钥，仅本次运行使用"),
            );
            ui.checkbox(
                &mut self.consent,
                "允许向此服务发送角色设定、已勾选的记忆和最近 12 条消息",
            );
            ui.small("支持兼容 chat/completions 的服务。开启主动问候后也会向此地址请求回复。");
        });
    }

    pub(super) fn request(&self) -> Result<Option<Request>, &'static str> {
        if !self.enabled {
            return Ok(None);
        }
        let mut endpoint = Url::parse(self.base.trim()).map_err(|_| "请输入完整服务地址")?;
        let local = match endpoint.host() {
            Some(Host::Domain("localhost")) => true,
            Some(Host::Ipv4(ip)) => ip.is_loopback(),
            Some(Host::Ipv6(ip)) => ip.is_loopback(),
            _ => false,
        };
        if !(endpoint.scheme() == "https" || (endpoint.scheme() == "http" && local))
            || endpoint.host_str().is_none()
            || !endpoint.username().is_empty()
            || endpoint.password().is_some()
            || endpoint.query().is_some()
            || endpoint.fragment().is_some()
        {
            return Err("请使用安全连接或本机地址，密钥须单独填写");
        }
        let path = endpoint.path().trim_end_matches('/');
        if !path.ends_with("/chat/completions") {
            endpoint.set_path(&format!("{path}/chat/completions"));
        } else {
            endpoint.set_path(&path.to_string());
        }
        if self.model.trim().is_empty() {
            return Err("请填写对话模型名称");
        }
        if self.token.chars().any(char::is_control) {
            return Err("请检查密钥格式");
        }
        if !self.consent {
            return Err("请先确认对话服务可使用的数据范围");
        }
        Ok(Some(Request {
            endpoint,
            model: self.model.trim().into(),
            token: self.token.trim().into(),
        }))
    }
}

impl Request {
    pub(super) fn reply(
        self,
        payload: &Value,
        proactive: bool,
        cancel: &AtomicBool,
    ) -> Result<String, String> {
        if cancel.load(Ordering::Relaxed) {
            return Err("已停止".into());
        }
        let mut messages = vec![serde_json::json!({"role":"system","content":payload["persona"]})];
        if let Some(history) = payload["history"].as_array() {
            messages.extend(history.iter().cloned());
        }
        if proactive {
            messages.push(serde_json::json!({"role":"user","content":payload["message"]}));
        }
        let body =
            serde_json::json!({"model":self.model,"messages":messages,"stream":false}).to_string();
        let agent: ureq::Agent = ureq::Agent::config_builder()
            .tls_config(
                TlsConfig::builder()
                    .provider(TlsProvider::NativeTls)
                    .root_certs(RootCerts::PlatformVerifier)
                    .build(),
            )
            .max_redirects(0)
            .http_status_as_error(false)
            .timeout_global(Some(Duration::from_secs(75)))
            .build()
            .into();
        let mut request = agent
            .post(self.endpoint.as_str())
            .header("Content-Type", "application/json");
        if !self.token.is_empty() {
            request = request.header("Authorization", format!("Bearer {}", self.token));
        }
        let mut response = request
            .send(body.as_bytes())
            .map_err(|_| "无法连接对话服务，请检查地址和网络")?;
        if !response.status().is_success() {
            return Err(format!(
                "服务返回 {}，请检查地址、模型和密钥",
                response.status().as_u16()
            ));
        }
        let text = response
            .body_mut()
            .with_config()
            .limit(2_000_000)
            .read_to_string()
            .map_err(|_| "回复太长或连接已断开")?;
        if cancel.load(Ordering::Relaxed) {
            return Err("已停止".into());
        }
        let answer: Value =
            serde_json::from_str(&text).map_err(|_| "对话服务返回的内容无法识别")?;
        answer["choices"][0]["message"]["content"]
            .as_str()
            .map(str::trim)
            .filter(|s| !s.is_empty())
            .map(str::to_owned)
            .ok_or_else(|| "对话服务未返回文字".into())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    #[test]
    fn no_external_chat_without_consent_or_valid_endpoint() {
        let mut s = Service {
            enabled: true,
            model: "demo".into(),
            base: "https://example.org/v1".into(),
            ..Default::default()
        };
        assert!(s.request().is_err());
        s.consent = true;
        assert_eq!(
            s.request().unwrap().unwrap().endpoint.path(),
            "/v1/chat/completions"
        );
        for base in [
            "http://example.org",
            "https://user:key@example.org",
            "https://example.org?token=a",
            "file:///x",
        ] {
            s.base = base.into();
            assert!(s.request().is_err());
        }
    }
    #[test]
    fn loopback_chat_sends_one_turn_and_session_token() {
        let socket = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let s = Service {
            enabled: true,
            consent: true,
            model: "demo".into(),
            base: format!("http://{}/v1/", socket.local_addr().unwrap()),
            token: "session-test".into(),
        };
        let worker = std::thread::spawn(move || {
            let (mut stream, _) = socket.accept().unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(5)))
                .unwrap();
            let mut reader = BufReader::new(&mut stream);
            let mut headers = String::new();
            while !headers.ends_with("\r\n\r\n") {
                assert_ne!(reader.read_line(&mut headers).unwrap(), 0);
            }
            let headers = headers.to_ascii_lowercase();
            assert!(headers.starts_with("post /v1/chat/completions "));
            assert!(headers.contains("authorization: bearer session-test"));
            let n = headers
                .lines()
                .find_map(|l| l.strip_prefix("content-length: "))
                .unwrap()
                .parse::<usize>()
                .unwrap();
            let mut raw = vec![0; n];
            reader.read_exact(&mut raw).unwrap();
            let v: Value = serde_json::from_slice(&raw).unwrap();
            assert_eq!(v["messages"].as_array().unwrap().len(), 2);
            assert_eq!(v["messages"][1]["content"], "你好");
            let reply = r#"{"choices":[{"message":{"content":"早上好"}}]}"#;
            write!(
                stream,
                "HTTP/1.1 200 OK\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{}",
                reply.len(),
                reply
            )
            .unwrap();
        });
        let v = serde_json::json!({"persona":"测试","history":[{"role":"user","content":"你好"}],"message":"你好"});
        let result = s
            .request()
            .unwrap()
            .unwrap()
            .reply(&v, false, &AtomicBool::new(false))
            .unwrap();
        assert_eq!(result, "早上好");
        worker.join().unwrap();
    }
}
