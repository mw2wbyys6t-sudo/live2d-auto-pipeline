//! One dispatch for all accepted portraits. The editor and the unattended
//! builder use the same installed Python pipeline. Explicitly registered local
//! decoders remain available. A fallback can never overwrite a good result.
use crate::{
    inference::{self, Segmentation},
    remote_layers,
};
use std::path::PathBuf;
pub struct Request {
    pub image: PathBuf,
    pub python: String,
    pub root: PathBuf,
    pub engine: Option<(PathBuf, PathBuf)>,
    pub port: u16,
    pub role: Option<String>,
    pub revision: u64,
}
pub struct Outcome {
    pub role: Option<String>,
    pub revision: u64,
    pub layers: Segmentation,
    pub evidence: Option<serde_json::Value>,
    pub notes: Vec<String>,
}
fn validate(doc: &Segmentation) -> Result<(), String> {
    if doc.layers.len() < 2 {
        return Err("没有找到足够的独立部件".into());
    }
    if doc.layers.len() > 1024 {
        return Err("部件数量超过可编辑范围".into());
    }
    if !doc.composite().pixels().any(|p| p[3] > 8) {
        return Err("部件没有可见内容".into());
    }
    Ok(())
}
impl Request {
    pub fn run(self) -> Result<Outcome, String> {
        let mut notes = vec![];
        let finish = |layers, evidence, notes| Outcome {
            role: self.role.clone(),
            revision: self.revision,
            layers,
            evidence,
            notes,
        };
        let mut guide = None;
        if let Some((manifest, runtime)) = &self.engine {
            match inference::segment(&self.image, manifest, runtime)
                .map_err(|e| e.to_string())
                .and_then(|s| validate(&s).map(|_| s))
            {
                Ok(doc) => guide = Some(doc),
                Err(e) => notes.push(format!("已配置的本机工具无法拆分 · {e}")),
            }
        }
        match Segmentation::segment_52_python(&self.image, &self.python, &self.root, guide.as_ref())
            .map_err(|e| e.to_string())
            .and_then(|(s, d)| validate(&s).map(|_| (s, d)))
        {
            Ok((s, d)) => return Ok(finish(s, Some(d), notes)),
            Err(e) => notes.push(format!("本机拆分失败 · {e}")),
        }
        if let Some(doc) = guide {
            notes.push("已保留已配置模型的独立拆分结果，尚未完成轮廓融合".into());
            return Ok(finish(doc, None, notes));
        }
        // This is the existing loopback service. It never selects an online
        // provider or sends an image to a third-party image generation API.
        if self.port > 0 && !inference::vector::is_svg(&self.image) {
            match remote_layers::segment_via_go(self.port, &self.image, "semantic_auto")
                .and_then(|(s, d)| validate(&s).map(|_| (s, d)))
            {
                Ok((s, d)) => return Ok(finish(s, d, notes)),
                Err(e) => notes.push(format!("备用服务不可用 · {e}")),
            }
        }
        Err(format!(
            "暂时无法拆分，原画和现有部件已保留。请检查本机组件。{}",
            notes.join(" / ")
        ))
    }
}
impl Outcome {
    pub fn current(&self, role: Option<&str>, revision: u64) -> bool {
        self.role.as_deref() == role && self.revision == revision
    }
}
