//! Local, advisory checks for the currently visible drawing. No upload and no implicit retry.
use super::*;
use std::path::{Path, PathBuf};

#[derive(Deserialize)]
pub(super) struct Finding {
    kind: String,
    text: String,
    rect: Option<[f32; 4]>,
}

#[derive(Deserialize, Default)]
pub(super) struct Review {
    version: u8,
    face: String,
    issues: Vec<Finding>,
}

#[derive(Default)]
pub(super) struct Checker {
    running: Option<mpsc::Receiver<(PathBuf, Review)>>,
}
impl Checker {
    pub fn update(
        &mut self,
        ctx: &egui::Context,
        tools: &crate::runtime_tools::Tools,
        c: &mut Compose,
        busy: bool,
    ) {
        if let Some(rx) = &self.running {
            match rx.try_recv() {
                Ok((path, review)) => {
                    // New batches can push old candidates off the stack while the check runs.
                    if let Some(item) = c
                        .history
                        .iter_mut()
                        .find(|item| item.product.image.path() == path)
                    {
                        item.review = Some(review);
                    }
                }
                Err(mpsc::TryRecvError::Empty) => return,
                Err(mpsc::TryRecvError::Disconnected) => {}
            }
            self.running = None;
        }
        let Some(item) = c.history.get(c.selected) else {
            return;
        };
        if busy || item.review.is_some() {
            return;
        }
        let image = item.product.image.path().to_owned();
        let python = tools.python_executable().to_owned();
        let root = tools.repo_root();
        let (tx, rx) = mpsc::channel();
        self.running = Some(rx);
        let ctx = ctx.clone();
        std::thread::spawn(move || {
            let review = check(&python, &root, &image).unwrap_or_default();
            let _ = tx.send((image, review));
            ctx.request_repaint();
        });
    }
}

fn check(python: &str, root: &Path, image: &Path) -> Option<Review> {
    use std::{
        io::{Read, Seek},
        process::{Command, Stdio},
    };
    let script = root.join("core/image_gen/readiness.py");
    if !script.is_file() {
        return None;
    }
    let mut report = tempfile::tempfile().ok()?;
    let mut command = Command::new(python);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = command
        .args(["-B", "-X", "utf8"])
        .arg(script)
        .arg(image)
        .env_remove("MOSS_API_KEY")
        .env("HF_HUB_OFFLINE", "1")
        .current_dir(root)
        .stdin(Stdio::null())
        .stdout(report.try_clone().ok()?)
        .stderr(Stdio::null())
        .spawn()
        .ok()?;
    let start = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() => break,
            Ok(Some(_)) => return None,
            Ok(None) if start.elapsed() < Duration::from_secs(65) => {
                std::thread::sleep(Duration::from_millis(80))
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
    report.rewind().ok()?;
    serde_json::from_reader(report.take(48 * 1024)).ok()
}

impl Finding {
    fn guidance(&self, chinese: bool) -> &'static str {
        let pair = match self.kind.as_str() {
            "empty" | "crop" => (
                "单人全身从发顶到鞋底完整入画，四周留白",
                "single full-length figure, entire head and boots in frame, margin",
            ),
            "ground" | "marks" => (
                "单色浅背景，轮廓清晰，无文字和标签",
                "plain light background, clear silhouette, no text",
            ),
            "split" => (
                "单一角色，四肢与躯干自然连接",
                "solo figure, continuous limbs",
            ),
            "face" | "detail" => (
                "正面平视，五官清晰无遮挡",
                "front facing, clear unobstructed facial features",
            ),
            "mouth" => (
                "自然闭口，细唇线连续清晰",
                "relaxed mouth, continuous fine lip line",
            ),
            "eyes" => (
                "双眼轮廓清楚，保留原虹膜颜色，刘海不挡眼睛",
                "clear eyelids and irises, bangs above eyes",
            ),
            "hair" => (
                "保持发型，前发、鬓发和后发分束，发梢与服装边界清晰",
                "distinct fringe, side and back locks, separate hair from clothes",
            ),
            "hand" => (
                "保留原姿态，手腕与袖口分开，双手完整，指节自然",
                "visible hands, natural fingers, clear wrists and cuffs",
            ),
            "collar" => (
                "颈部、领口和领饰层次清楚",
                "distinct neck, neckline and collar ornament",
            ),
            "leg" => (
                "保持原服装长度，裙边、露出的小腿和鞋靴轮廓清楚",
                "clear garment hem, visible lower legs and boots",
            ),
            _ => ("保留细节，线稿清晰", "crisp line work, preserve details"),
        };
        if chinese { pair.0 } else { pair.1 }
    }
    fn region(&self) -> Option<[f32; 4]> {
        self.rect
            .filter(|r| r.iter().all(|x| (0.0..=1.0).contains(x)) && r[2] > r[0] && r[3] > r[1])
    }
}

#[derive(Clone)]
pub(super) struct Fix {
    hint: &'static str,
    pub area: Option<[f32; 4]>,
}

fn issue_rows(
    ui: &mut egui::Ui,
    issues: &[Finding],
    source: Source,
    candidate: bool,
) -> Option<Fix> {
    let mut chosen = None;
    for f in issues {
        ui.horizontal_wrapped(|ui| {
            ui.label(&f.text);
            let hint = f.guidance(source == Source::Moss);
            if f.kind != "resolution" && ui.small_button("补充描述").on_hover_text(hint).clicked()
            {
                chosen = Some(Fix { hint, area: None });
            }
            if candidate
                && matches!(source, Source::Builtin | Source::Local)
                && let Some(area) = f.region()
                && ui
                    .small_button("圈选修改")
                    .on_hover_text("打开选区，确认后再生成")
                    .clicked()
            {
                chosen = Some(Fix {
                    hint,
                    area: Some(area),
                });
            }
        });
    }
    chosen
}

impl Candidate {
    pub(super) fn summary(&self) -> String {
        match self.review.as_ref() {
            None => "正在本机检查构图和五官…".into(),
            Some(r) if r.version != 1 => "精细检查不可用，需手动核对素材".into(),
            Some(r) if r.issues.is_empty() => "未发现明显构图风险，仍需人工复核".into(),
            Some(r) => format!("{} 项需留意 · {}", r.issues.len(), r.issues[0].text),
        }
    }
    pub(super) fn details(&self, ui: &mut egui::Ui, source: Source) -> Option<Fix> {
        let mut chosen = None;
        ui.label(self.summary());
        ui.collapsing("分层前检查",|ui|{
            if let Some(r)=&self.review && r.version==1 {
                ui.weak(match r.face.as_str() {
                    "yunet"=>"已定位面部关键点",
                    "anime_pair"=>"双尺度头部解析已确认双眼位置",
                    _=>"五官位置未确认",
                });
                chosen=issue_rows(ui,&r.issues,source,true);
            }
            ui.weak(&self.quality);
            ui.weak("请放大检查指节、饰品、衣领、发丝与文字。自动检查不能判断画风、手指数或角色一致性。");
        });
        chosen
    }
}

fn feedback(names: &[&str]) -> Vec<Finding> {
    let any = |prefix: &str| names.iter().any(|n| n.starts_with(prefix));
    let mut notes = vec![];
    let mut add = |kind: &str, text: &str| {
        notes.push(Finding {
            kind: kind.into(),
            text: text.into(),
            rect: None,
        })
    };
    if any("face") {
        if !any("mouth") && !any("lip_") {
            add("mouth", "脸层中未分出独立嘴线。");
        }
        if !(any("irides_left") && any("irides_right")) && !(any("eyes_left") && any("eyes_right"))
        {
            add("eyes", "未发现成对的眼部图层。");
        }
    }
    if any("hair") && (!any("hair_back") || !any("hair_front")) {
        add("hair", "前后发未分别提取。");
    }
    if any("clothes_top") && !any("collar") && any("neck") {
        add("collar", "颈部与上衣之间没有独立领口。");
    }
    if any("arm_") && (!any("hand_L") || !any("hand_R")) {
        add("hand", "只识别到部分手臂或手掌，检查手与袖口能否分开。");
    }
    if any("boot_") && !(any("calf_L") && any("calf_R")) {
        add("leg", "鞋靴上方没有两条独立小腿，需核对裙摆遮挡。");
    }
    notes
}

impl Panel {
    pub(super) fn apply_fix(&mut self, fix: Fix) {
        let q = &mut self.request.prompt;
        if !q.contains(fix.hint) {
            if !q.trim().is_empty() {
                q.push_str(", ");
            }
            q.push_str(fix.hint);
        }
        self.compose.send_prompt = false;
        self.compose.moss.confirmed = None;
        self.art.send_image = false;
        self.status = "建议已加入输入框。请核对后再生成。".into();
    }
    pub(super) fn layer_feedback(&mut self, ui: &mut egui::Ui) {
        let Some(doc) = self.art.context.doc.as_ref().and_then(|d| d.upgrade()) else {
            return;
        };
        let names = doc
            .layers
            .iter()
            .map(|l| l.name.as_str())
            .collect::<Vec<_>>();
        let tips = feedback(&names);
        if tips.is_empty() {
            return;
        }
        ui.collapsing(format!("画布分层反馈 · {} 项", tips.len()), |ui| {
            ui.weak(
                "按当前项目的标准图层名称检查。遮挡、造型或自定义命名也会造成缺项，可按需忽略。",
            );
            if let Some(fix) = issue_rows(ui, &tips, self.compose.source, false) {
                self.apply_fix(fix);
            }
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn project_findings_only_when_related_parts_present() {
        assert!(feedback(&["ear", "bow"]).is_empty());
        let notes = feedback(&[
            "arm_upper_L",
            "arm_lower_R",
            "boot_L",
            "calf_L",
            "hand_L",
            "face",
            "eyes_left",
            "eyes_right",
            "lip_lower",
        ]);
        assert_eq!(
            notes.iter().map(|t| t.kind.as_str()).collect::<Vec<_>>(),
            ["hand", "leg"]
        );
        assert!(
            feedback(&[
                "arm_lower_L",
                "hand_L",
                "hand_R",
                "boot_L",
                "calf_L",
                "calf_R"
            ])
            .is_empty()
        );
    }
    #[test]
    fn edit_advice_is_non_destructive_and_never_submits() {
        let mut panel = Panel::default();
        panel.request.prompt = "保留蓝色头发".into();
        panel.compose.send_prompt = true;
        panel.art.send_image = true;
        let fix = Fix {
            hint: "双手清楚",
            area: None,
        };
        panel.apply_fix(fix.clone());
        panel.apply_fix(fix);
        assert_eq!(panel.request.prompt, "保留蓝色头发, 双手清楚");
        assert!(!panel.compose.send_prompt && !panel.art.send_image && !panel.working());
        let issue = Finding {
            kind: "eyes".into(),
            text: "".into(),
            rect: Some([0., 0., 1.1, 1.]),
        };
        assert_eq!(issue.region(), None);
    }
}
