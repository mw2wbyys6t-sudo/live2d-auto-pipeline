use std::io::{Cursor, Read};
use std::sync::{OnceLock, RwLock};
use std::time::Duration;

use base64::Engine as _;
use serde::Serialize;
use serde::de::DeserializeOwned;
use ureq::http::Request;
use ureq::http::header::HeaderValue;
use ureq::middleware::MiddlewareNext;
use ureq::{Agent, Body, SendBody};

/// 当前由原生工作台托管的 Go 后端会话。`token` 为空表示外部调试模式（默认 8080）。
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Session {
    pub port: u16,
    pub token: Option<String>,
}

static SESSION: OnceLock<RwLock<Option<Session>>> = OnceLock::new();

fn cell() -> &'static RwLock<Option<Session>> {
    SESSION.get_or_init(|| RwLock::new(None))
}

pub fn configure(session: Option<Session>) {
    if let Ok(mut guard) = cell().write() {
        *guard = session;
    }
}

pub fn session() -> Option<Session> {
    cell().read().ok().and_then(|guard| guard.clone())
}

fn managed_origin(port: u16) -> String {
    format!("http://127.0.0.1:{port}")
}

/// 托管模式下的认证头：所有请求带 Cookie；非 GET/HEAD 还须带匹配 Origin。
pub fn auth_headers(session: &Session, method: &str) -> Vec<(&'static str, String)> {
    let Some(token) = &session.token else {
        return Vec::new();
    };
    let mut headers = vec![(
        "Cookie",
        format!("pygmalion_{}={}", session.port, token),
    )];
    if !matches!(method, "GET" | "HEAD") {
        headers.push(("Origin", managed_origin(session.port)));
    }
    headers
}

fn is_session_uri(uri: &ureq::http::Uri, port: u16) -> bool {
    uri.scheme_str() == Some("http")
        && uri.host() == Some("127.0.0.1")
        && uri.port_u16() == Some(port)
}

fn inject_auth(
    mut request: Request<SendBody>,
    next: MiddlewareNext,
) -> Result<ureq::http::Response<Body>, ureq::Error> {
    if let Some(session) = session()
        && is_session_uri(request.uri(), session.port)
    {
        let method = request.method().as_str().to_ascii_uppercase();
        for (name, value) in auth_headers(&session, &method) {
            if let Ok(header) = HeaderValue::from_str(&value) {
                request.headers_mut().insert(name, header);
            }
        }
    }
    next.handle(request)
}

/// 所有本机 API 请求统一走此构造器：禁用代理/重定向，状态码交由调用方判断，并注入托管会话认证头。
pub fn agent(timeout: Duration) -> Agent {
    ureq::Agent::config_builder()
        .proxy(None)
        .max_redirects(0)
        .http_status_as_error(false)
        .timeout_global(Some(timeout))
        .middleware(inject_auth)
        .build()
        .into()
}

/// 统一解析 Go API 的外层响应（`success`/`data`/`error`/`message`）。
pub fn decode_envelope<T: DeserializeOwned>(
    mut response: ureq::http::Response<ureq::Body>,
) -> Result<T, String> {
    let status = response.status();
    let mut bytes = Vec::new();
    response
        .body_mut()
        .as_reader()
        .take(16 * 1024 * 1024 + 1)
        .read_to_end(&mut bytes)
        .map_err(|error| format!("读取响应失败：{error}"))?;
    if bytes.len() > 16 * 1024 * 1024 {
        return Err("响应体超过 16 MiB 上限".into());
    }
    let value: serde_json::Value = serde_json::from_slice(&bytes)
        .map_err(|_| format!("HTTP {status}：响应不是有效 JSON"))?;
    let failed = value.get("success").and_then(serde_json::Value::as_bool) == Some(false);
    let has_error = value.get("error").and_then(serde_json::Value::as_str).is_some();
    if !status.is_success() || failed || has_error {
        let message = value
            .get("error")
            .and_then(serde_json::Value::as_str)
            .or_else(|| value.get("message").and_then(serde_json::Value::as_str))
            .or_else(|| {
                value
                    .pointer("/data/rejected/0/error")
                    .and_then(serde_json::Value::as_str)
            })
            .unwrap_or("服务返回失败");
        return Err(format!("HTTP {status}：{message}"));
    }
    let data = value.get("data").cloned().unwrap_or(value);
    serde_json::from_value(data).map_err(|error| format!("响应结构不符合预期：{error}"))
}

pub fn get_json<T: DeserializeOwned>(
    port: u16,
    path: &str,
    timeout: Duration,
) -> Result<T, String> {
    let response = agent(timeout)
        .get(format!("http://127.0.0.1:{port}{path}"))
        .call()
        .map_err(|error| error.to_string())?;
    decode_envelope(response)
}

pub fn post_json<T: DeserializeOwned, B: Serialize>(
    port: u16,
    path: &str,
    body: &B,
    timeout: Duration,
) -> Result<T, String> {
    let payload = serde_json::to_string(body).map_err(|error| error.to_string())?;
    let response = agent(timeout)
        .post(format!("http://127.0.0.1:{port}{path}"))
        .header("Content-Type", "application/json")
        .send(payload)
        .map_err(|error| error.to_string())?;
    decode_envelope(response)
}

pub fn png_data_url(image: &image::RgbaImage) -> Result<String, String> {
    let mut bytes = Vec::new();
    image::DynamicImage::ImageRgba8(image.clone())
        .write_to(&mut Cursor::new(&mut bytes), image::ImageFormat::Png)
        .map_err(|error| format!("PNG 编码失败：{error}"))?;
    Ok(format!(
        "data:image/png;base64,{}",
        base64::engine::general_purpose::STANDARD.encode(bytes)
    ))
}

pub fn decode_png_data_url(value: &str) -> Result<image::RgbaImage, String> {
    let encoded = value
        .strip_prefix("data:image/png;base64,")
        .ok_or("需要 PNG data URL")?;
    if encoded.len() > 48 * 1024 * 1024 {
        return Err("PNG 编码超过 48 MiB 上限".into());
    }
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(encoded)
        .map_err(|_| "PNG base64 编码无效".to_string())?;
    image::load_from_memory(&bytes)
        .map(|image| image.into_rgba8())
        .map_err(|error| format!("PNG 解码失败：{error}"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    use std::net::{Shutdown, TcpListener};
    use std::sync::{Arc, Mutex};

    #[test]
    fn auth_headers_only_attach_for_managed_session() {
        let external = Session {
            port: 8080,
            token: None,
        };
        assert!(auth_headers(&external, "POST").is_empty());

        let managed = Session {
            port: 51234,
            token: Some("a".repeat(64)),
        };
        let get = auth_headers(&managed, "GET");
        assert_eq!(get.len(), 1);
        assert_eq!(get[0].0, "Cookie");
        assert!(get[0].1.starts_with("pygmalion_51234="));

        let post = auth_headers(&managed, "POST");
        assert_eq!(post.len(), 2);
        assert_eq!(post[1], ("Origin", "http://127.0.0.1:51234".to_string()));
    }

    #[test]
    fn png_data_url_roundtrips_pixels() {
        let image = image::RgbaImage::from_pixel(3, 2, image::Rgba([12, 34, 56, 78]));
        let encoded = png_data_url(&image).unwrap();
        assert!(encoded.starts_with("data:image/png;base64,"));
        let decoded = decode_png_data_url(&encoded).unwrap();
        assert_eq!(decoded.dimensions(), (3, 2));
        assert_eq!(decoded.get_pixel(1, 1), &image::Rgba([12, 34, 56, 78]));
        assert!(decode_png_data_url("not-a-png").is_err());
    }

    #[test]
    fn middleware_injects_cookie_and_origin_for_matching_origin_only() {
        let listener = TcpListener::bind(("127.0.0.1", 0)).unwrap();
        let port = listener.local_addr().unwrap().port();
        let seen = Arc::new(Mutex::new(Vec::<String>::new()));
        let seen_thread = seen.clone();
        let server = std::thread::spawn(move || {
            for _ in 0..2 {
                let (mut stream, _) = listener.accept().unwrap();
                stream.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
                let mut bytes = Vec::new();
                loop {
                    let mut buffer = [0u8; 4096];
                    let count = stream.read(&mut buffer).unwrap();
                    assert!(count > 0, "request ended before its declared body");
                    bytes.extend_from_slice(&buffer[..count]);
                    assert!(bytes.len() < 65536);
                    if let Some(header_end) = bytes.windows(4).position(|s| s == b"\r\n\r\n") {
                        let headers = String::from_utf8_lossy(&bytes[..header_end]);
                        let length = headers.lines().filter_map(|line| line.split_once(':'))
                            .find(|(name,_)| name.eq_ignore_ascii_case("content-length"))
                            .map_or(0, |(_,v)| v.trim().parse::<usize>().unwrap());
                        if bytes.len() >= header_end + 4 + length { break; }
                    }
                }
                let request = String::from_utf8(bytes).unwrap();
                seen_thread.lock().unwrap().push(request);
                let body = "{\"success\":true}";
                let response = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
                    body.len()
                );
                stream.write_all(response.as_bytes()).unwrap();
                stream.flush().unwrap();
                stream.shutdown(Shutdown::Write).unwrap();
            }
        });
        let session = Session {
            port,
            token: Some("b".repeat(64)),
        };
        configure(Some(session));
        let client = agent(Duration::from_secs(5));
        let _ = client
            .get(format!("http://127.0.0.1:{port}/api/health"))
            .call()
            .unwrap();
        let _ = client
            .post(format!("http://127.0.0.1:{port}/api/probe"))
            .header("Content-Type", "application/json")
            .send("{}")
            .unwrap();
        server.join().unwrap();
        configure(None);

        let captured = seen.lock().unwrap();
        let get = captured[0].to_ascii_lowercase();
        assert!(get.starts_with("get /api/health"));
        assert!(get.contains(&format!("cookie: pygmalion_{port}={}", "b".repeat(64))));
        assert!(!get.contains("origin:"));

        let post = captured[1].to_ascii_lowercase();
        assert!(post.ends_with("{}"));
        assert!(post.starts_with("post /api/probe"));
        assert!(post.contains(&format!("cookie: pygmalion_{port}={}", "b".repeat(64))));
        assert!(post.contains(&format!("origin: http://127.0.0.1:{port}")));
    }
}
