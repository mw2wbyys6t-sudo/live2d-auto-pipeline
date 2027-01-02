//! Bounded local history. Credentials, endpoints and private reference paths are never serialized.
use super::*;
use std::{
    fs,
    io::Write,
    path::{Path, PathBuf},
};

#[derive(Clone, Default, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Draft {
    pub purpose: brief::Purpose,
    pub brief: brief::Brief,
    pub prompt: String,
    pub negative: String,
    pub mode: Mode,
    pub preset: usize,
    pub style: usize,
    pub size: usize,
    pub width: u32,
    pub height: u32,
    pub seed: i64,
    pub count: u32,
    pub steps: u32,
    pub guidance: f32,
    pub strength: f32,
    #[serde(default = "preview_enabled")]
    pub preview: bool,
}
fn preview_enabled() -> bool {
    true
}

#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Record {
    pub draft: Draft,
    pub source: String,
    pub state: String,
    pub with_image: bool,
    pub tag: String,
}
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct Asset {
    pub id: String,
    pub prompt: String,
    pub detail: String,
}

/// Only created by an explicit save action. Never serialize Reference or Compose:
/// they contain private filenames, API settings and transient session credentials.
#[derive(Clone, Serialize, Deserialize)]
pub(super) struct SavedEdit {
    pub id: String,
    pub title: String,
    pub draft: Draft,
    pub engine: String,
    pub rect: Option<[f32; 4]>,
    pub masked: bool,
}

impl SavedEdit {
    pub fn region(&self) -> &'static str {
        if self.rect.is_some() {
            "框选"
        } else if self.masked {
            "图层遮罩"
        } else {
            "整图"
        }
    }
    fn image_path(&self, base: &Path, mask: bool) -> Result<PathBuf, String> {
        if self.id.len() != 32 || !self.id.bytes().all(|v| v.is_ascii_hexdigit()) {
            return Err("方案编号损坏，未读取附件。".into());
        }
        let kind = if mask { "mask" } else { "reference" };
        let path = base.join(format!("{}.{kind}.png", self.id));
        // A linked file is not one of our private, normalized PNG copies.
        if fs::symlink_metadata(&path).is_ok_and(|m| !m.is_file()) {
            return Err("方案附件类型异常，请重新添加原图。".into());
        }
        Ok(path)
    }
    fn restore(&self, ctx: &egui::Context, base: &Path) -> Result<Reference, String> {
        let image = reference::read(&self.image_path(base, false)?)?;
        if let Some([x0, y0, x1, y1]) = self.rect {
            let valid_axis = |a: f32, b: f32, n: u32| {
                a >= 0. && b <= 1. && (b * n as f32).round() - (a * n as f32).round() >= 2.
            };
            if !valid_axis(x0, x1, image.width()) || !valid_axis(y0, y1, image.height()) {
                return Err("原框选范围无效，未更改当前输入。".into());
            }
        }
        let mut layer = None;
        if self.masked {
            let mut pixels = reference::read(&self.image_path(base, true)?)
                .map_err(|_| "缺少图层遮罩或图片损坏，未更改当前输入。")?;
            if pixels.dimensions() != image.dimensions() {
                return Err("图层遮罩尺寸与原图不一致，无法恢复。".into());
            }
            for (pixel, source) in pixels.pixels_mut().zip(image.pixels()) {
                if pixel[0] != pixel[1] || pixel[0] != pixel[2] || pixel[3] != 255 {
                    return Err("图层遮罩已损坏，无法恢复。".into());
                }
                *pixel = image::Rgba([source[0], source[1], source[2], pixel[0]]);
            }
            layer = Some(pixels);
        }
        let mut r = Reference::new(ctx, self.title.clone(), &image, layer.as_ref())?;
        r.rect = self.rect;
        Ok(r)
    }
}

#[derive(Default, Serialize, Deserialize)]
pub(super) struct Memory {
    pub draft: Option<Draft>,
    pub records: Vec<Record>,
    pub assets: Vec<Asset>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub edits: Vec<SavedEdit>,
    #[serde(skip)]
    pub base: Option<PathBuf>,
    #[serde(skip)]
    pub dirty: Option<Instant>,
}

impl Memory {
    pub fn load() -> Self {
        let base = crate::recent::settings_dir().map(|v| v.join("Art"));
        Self::load_at(base)
    }
    pub fn load_at(base: Option<PathBuf>) -> Self {
        let mut state: Self = base
            .as_deref()
            .and_then(|root| {
                let p = root.join("history.json");
                if fs::metadata(&p).ok()?.len() > 4 * 1024 * 1024 {
                    return None;
                }
                serde_json::from_slice(&fs::read(p).ok()?).ok()
            })
            .unwrap_or_default();
        state.base = base;
        state.records.truncate(32);
        for record in &mut state.records {
            if record.state == "运行中" {
                record.state = "上次未完成".into();
            }
        }
        state.reconcile_moss();
        state
    }
    pub fn changed(&mut self) {
        self.dirty = Some(Instant::now())
    }
    pub fn save(&mut self) -> Result<(), String> {
        let root = self.base.as_deref().ok_or("本地草稿目录不可用")?;
        fs::create_dir_all(root).map_err(|_| "无法创建本地素材目录")?;
        let mut temp = tempfile::NamedTempFile::new_in(root).map_err(|_| "无法建立草稿")?;
        serde_json::to_writer(&mut temp, self).map_err(|_| "草稿保存失败")?;
        temp.flush().map_err(|_| "草稿写入失败")?;
        if temp.as_file().metadata().map_err(|_| "无法校验记录")?.len() > 4 * 1024 * 1024 {
            return Err("本机记录已满，请整理历史或缩短描述。".into());
        }
        temp.persist(root.join("history.json"))
            .map_err(|_| "无法写入本地创作记录")?;
        self.dirty = None;
        Ok(())
    }
    pub fn store(&mut self, path: &Path, prompt: String, detail: String) -> Result<(), String> {
        let root = self.base.as_deref().ok_or("本地素材库目录不可用")?;
        fs::create_dir_all(root).map_err(|_| "无法创建本地素材目录")?;
        let id = uuid::Uuid::new_v4().simple().to_string();
        let mut temp = tempfile::NamedTempFile::new_in(root).map_err(|_| "无法建立素材文件")?;
        let mut original = fs::File::open(path).map_err(|_| "无法读取候选图")?;
        std::io::copy(&mut original, &mut temp).map_err(|_| "复制素材失败")?;
        let target = root.join(format!("{id}.png"));
        temp.persist_noclobber(&target)
            .map_err(|_| "无法保存素材")?;
        let mut guard =
            tempfile::TempPath::try_from_path(target).map_err(|_| "无法保存素材索引")?;
        self.assets.insert(0, Asset { id, prompt, detail });
        if let Err(e) = self.save() {
            self.assets.remove(0);
            return Err(e);
        }
        guard.disable_cleanup(true);
        Ok(())
    }
    pub fn path(&self, id: &str) -> Option<PathBuf> {
        if id.len() != 32 || !id.bytes().all(|v| v.is_ascii_hexdigit()) {
            return None;
        }
        let base = self.base.as_ref()?.canonicalize().ok()?;
        let path = base.join(format!("{id}.png")).canonicalize().ok()?;
        (path.starts_with(&base) && path.is_file()).then_some(path)
    }
    pub fn save_edit(
        &mut self,
        draft: Draft,
        source: Source,
        title: &str,
        r: &Reference,
    ) -> Result<(), String> {
        let base = self.base.as_deref().ok_or("本地素材目录不可用")?;
        fs::create_dir_all(base).map_err(|_| "无法创建本地素材目录")?;
        let item = SavedEdit {
            id: uuid::Uuid::new_v4().simple().to_string(),
            title: title.trim().chars().take(64).collect(),
            draft,
            engine: source.name().to_owned(),
            rect: r.rect,
            masked: r.layer.is_some(),
        };
        if item.title.is_empty() {
            return Err("请填写方案名称。".into());
        }
        // Keep the two files as temporary guards until the index has been saved.
        // Any early return removes only this attempt's newly created copies.
        let stash = |source: &Path, mask| -> Result<tempfile::TempPath, String> {
            let mut temp = tempfile::NamedTempFile::new_in(base).map_err(|_| "无法创建方案附件")?;
            let mut input = fs::File::open(source).map_err(|_| "无法读取参考图或遮罩")?;
            std::io::copy(&mut input, &mut temp).map_err(|_| "保存附件失败，请检查磁盘空间")?;
            temp.flush().map_err(|_| "方案附件写入失败")?;
            let target = item.image_path(base, mask)?;
            temp.persist_noclobber(&target)
                .map_err(|_| "无法写入方案附件")?;
            tempfile::TempPath::try_from_path(target).map_err(|_| "无法记录方案附件".to_string())
        };
        let mut image = stash(r.image.path(), false)?;
        let layer = r
            .layer
            .as_ref()
            .map(|m| stash(m.path(), true))
            .transpose()?;
        self.edits.insert(0, item);
        if let Err(err) = self.save() {
            self.edits.remove(0);
            return Err(err);
        }
        image.disable_cleanup(true);
        if let Some(mut layer) = layer {
            layer.disable_cleanup(true);
        }
        Ok(())
    }
    pub fn remove_edit(&mut self, index: usize) -> Result<(), String> {
        let item = self.edits.get(index).ok_or("未找到该方案")?;
        let base = self.base.as_deref().ok_or("本地素材目录不可用")?;
        let image = item.image_path(base, false)?;
        let layer = item
            .masked
            .then(|| item.image_path(base, true))
            .transpose()?;
        let saved = self.edits.remove(index);
        if let Err(err) = self.save() {
            self.edits.insert(index, saved);
            return Err(err);
        }
        // Delete only the generated copies belonging to this explicitly removed plan.
        let mut failed = false;
        for path in std::iter::once(image).chain(layer) {
            if let Err(err) = fs::remove_file(path) {
                failed |= err.kind() != std::io::ErrorKind::NotFound;
            }
        }
        if failed {
            return Err("已移除方案，部分本机副本正被占用，请检查素材目录。".into());
        }
        Ok(())
    }
}
impl Drop for Memory {
    fn drop(&mut self) {
        if self.dirty.is_some() {
            let _ = self.save();
        }
    }
}

impl Panel {
    pub(super) fn save_current_edit(&mut self, title: &str) -> Result<(), String> {
        let mut draft = self.draft();
        let r = self.art.refs.first().ok_or("请先添加参考图。")?;
        let Plan::Draw(mode) = Plan::parse(draft.mode, &draft.prompt, true, r.restricted(), false)
        else {
            return Err("请选择整图参考或局部重绘，再保存方案。".into());
        };
        if !mode.uses_image() || matches!(self.compose.source, Source::Service | Source::Moss) {
            return Err("请使用支持参考图的引擎与生成方式。".into());
        }
        draft.mode = mode;
        self.art
            .memory
            .save_edit(draft, self.compose.source, title, r)
    }
    pub(super) fn restore_edit(&mut self, ctx: &egui::Context, index: usize) -> Result<(), String> {
        if self.working() {
            return Err("请等待本轮生成完成再恢复。".into());
        }
        let book = &self.art.memory;
        let item = book.edits.get(index).ok_or("未找到该方案")?;
        let source = [
            Source::Builtin,
            Source::Local,
            Source::Custom,
            Source::Service,
        ]
        .into_iter()
        .find(|v| v.name() == item.engine)
        .ok_or("该方案使用的引擎已不可用。")?;
        let r = item.restore(ctx, book.base.as_deref().ok_or("素材目录不可用")?)?;
        let draft = item.draft.clone();
        self.add_reference(Ok(r));
        self.apply_draft(draft);
        self.art.edit_title = None;
        self.compose.source = source;
        self.status = "已恢复方案，请核对选区和设置。外部接口需重新确认发送。".into();
        Ok(())
    }
    pub(super) fn draft(&self) -> Draft {
        let r = &self.request;
        let c = &self.compose;
        let a = &self.art;
        Draft {
            purpose: c.purpose,
            brief: c.brief.clone(),
            prompt: r.prompt.clone(),
            negative: r.negative_prompt.clone(),
            mode: a.mode,
            preset: c.preset,
            style: c.style,
            size: c.size,
            width: r.width,
            height: r.height,
            seed: r.seed,
            count: r.candidates,
            steps: a.steps,
            guidance: a.guidance,
            strength: a.strength,
            preview: a.preview,
        }
    }
    pub(super) fn apply_draft(&mut self, d: Draft) {
        let r = &mut self.request;
        let c = &mut self.compose;
        let a = &mut self.art;
        c.purpose = d.purpose;
        c.brief = d.brief;
        c.brief.limit();
        c.moss.confirmed = None;
        r.prompt = d.prompt.chars().take(3600).collect();
        r.negative_prompt = d.negative.chars().take(1000).collect();
        a.mode = d.mode;
        c.preset = d.preset.min(LOOKS.len() - 1);
        c.style = d.style.min(STYLES.len() - 1);
        c.size = d.size.min(3);
        r.width = d.width.clamp(128, 4096);
        r.height = d.height.clamp(128, 4096);
        r.seed = d.seed.clamp(-1, i32::MAX as i64);
        r.candidates = d.count.clamp(1, 4);
        a.steps = d.steps.clamp(8, 50);
        a.guidance = d.guidance.clamp(1., 15.);
        a.strength = d.strength.clamp(0.15, 0.95);
        a.preview = d.preview;
        c.send_prompt = false;
        a.send_image = false;
    }
    pub(super) fn flush_draft(&mut self, ctx: &egui::Context) {
        let memory = &mut self.art.memory;
        if let Some(when) = memory.dirty {
            if when.elapsed() >= Duration::from_millis(550) {
                if let Err(e) = memory.save() {
                    memory.dirty = None;
                    self.status = e;
                }
            } else {
                ctx.request_repaint_after(Duration::from_millis(550));
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(width: u32, height: u32) -> image::RgbaImage {
        image::RgbaImage::from_fn(width, height, |x, y| {
            image::Rgba([(x % 255) as u8, 110, (y % 255) as u8, 220])
        })
    }
    fn panel(root: &Path) -> Panel {
        let mut p = Panel::default();
        p.art.memory = Memory::load_at(Some(root.to_owned()));
        p
    }

    #[test]
    fn explicit_plan_survives_restart_with_exact_mask_and_no_credentials() {
        let dir = tempfile::Builder::new()
            .prefix("edit-proof-")
            .tempdir()
            .unwrap();
        let ctx = egui::Context::default();
        let input = std::env::var_os("PYGMALION_ART_TEST_PNG");
        let source = input.as_ref().map_or_else(
            || sample(64, 96),
            |p| reference::read(Path::new(p)).unwrap(),
        );
        let mut layer = source.clone();
        let (w, h) = source.dimensions();
        let mut mask = image::GrayImage::new(w, h);
        for (x, y, p) in layer.enumerate_pixels_mut() {
            p[3] = if x * 3 > w * 2 && y * 2 >= h {
                if y % 5 == 0 { 153 } else { 255 }
            } else {
                0
            };
            mask.put_pixel(x, y, image::Luma([p[3]]));
        }
        let bounds = [0.55, 0.45, 0.94, 0.87];
        let mut p = panel(dir.path());
        p.compose.api = "private.example".into();
        p.compose.token = "sensitive".into();
        p.compose.source = Source::Custom;
        p.request.width = w.max(128);
        p.request.height = h.max(128);
        p.compose.size = 3;
        p.request.prompt = "将衣袖换成蓝色，保留原有线条".into();
        p.request.seed = 145;
        p.add_reference(Reference::new(
            &ctx,
            "private-filename.png".into(),
            &source,
            Some(&layer),
        ));
        p.art.refs[0].rect = Some(bounds);
        p.compose.send_prompt = true;
        p.art.send_image = true;
        assert_eq!(fs::read_dir(dir.path()).unwrap().count(), 0);
        p.save_current_edit("衣袖改色").unwrap();
        p.art
            .memory
            .store(
                p.art.refs[0].image.path(),
                "飞行员".into(),
                "参考图 · 编号 145".into(),
            )
            .unwrap();
        drop(p);
        let history = fs::read_to_string(dir.path().join("history.json")).unwrap();
        for omitted in [
            "private.example",
            "sensitive",
            "private-filename",
            "send_image",
            "send_prompt",
        ] {
            assert!(!history.contains(omitted));
        }
        let mut q = panel(dir.path());
        q.compose.send_prompt = true;
        q.art.send_image = true;
        q.restore_edit(&ctx, 0).unwrap();
        assert!(q.compose.source == Source::Custom && q.art.mode == Mode::Patch);
        assert!(!q.compose.send_prompt && !q.art.send_image && !q.working());
        assert_eq!(q.request.seed, 145);
        assert_eq!(q.request.prompt, "将衣袖换成蓝色，保留原有线条");
        let restored = &q.art.refs[0];
        assert_eq!(restored.rect, Some(bounds));
        assert_eq!(source, reference::read(restored.image.path()).unwrap());
        assert_eq!(
            mask,
            image::open(restored.layer.as_ref().unwrap().path())
                .unwrap()
                .to_luma8()
        );
        if input.is_some() {
            println!(
                "Verified {w}x{h} image, mask and rectangle. Local evidence: {}",
                dir.keep().display()
            );
        }
    }

    #[test]
    fn missing_mask_does_not_broaden_edit_or_replace_work_and_removal_preserves_source() {
        let root = tempfile::tempdir().unwrap();
        let ctx = egui::Context::default();
        let mut p = panel(root.path());
        let pixels = sample(56, 80);
        p.add_reference(Reference::new(
            &ctx,
            "original".into(),
            &pixels,
            Some(&pixels),
        ));
        p.save_current_edit("测试").unwrap();
        let memory = &p.art.memory;
        let item = &memory.edits[0];
        let image = item.image_path(root.path(), false).unwrap();
        let mask = item.image_path(root.path(), true).unwrap();
        fs::remove_file(mask).unwrap();
        p.request.prompt = "keep me".into();
        assert!(p.restore_edit(&ctx, 0).is_err());
        assert_eq!(p.request.prompt, "keep me");
        assert_eq!(p.art.refs.len(), 1);
        p.art.memory.remove_edit(0).unwrap();
        assert!(!image.exists());
        assert_eq!(reference::read(p.art.refs[0].image.path()).unwrap(), pixels);
        assert!(panel(root.path()).art.memory.edits.is_empty());
    }

    #[test]
    fn legacy_book_and_invalid_plan_data_are_handled_without_unwanted_writes() {
        let root = tempfile::tempdir().unwrap();
        let ctx = egui::Context::default();
        let file = root.path().join("history.json");
        fs::write(&file,r#"{"draft":null,"records":[],"assets":[{"id":"legacy","prompt":"old","detail":"stored"}]}"#).unwrap();
        let mut p = panel(root.path());
        assert_eq!(p.art.memory.assets[0].prompt, "old");
        p.add_reference(Reference::new(
            &ctx,
            "original".into(),
            &sample(56, 80),
            None,
        ));
        assert!(p.save_current_edit("  ").is_err());
        p.save_current_edit("整图").unwrap();
        p.restore_edit(&ctx, 0).unwrap();
        assert!(p.art.mode == Mode::Guide);
        p.art.memory.edits[0].rect = Some([0., 0., 1., 2.]);
        assert!(p.restore_edit(&ctx, 0).is_err());
        p.art.memory.edits[0].id = "../other".into();
        assert!(p.restore_edit(&ctx, 0).is_err());
        assert!(p.art.memory.remove_edit(0).is_err());
        assert_eq!(panel(root.path()).art.memory.assets[0].prompt, "old");
    }

    #[test]
    fn failing_history_commit_rolls_back_new_attachments() {
        let root = tempfile::tempdir().unwrap();
        let ctx = egui::Context::default();
        let mut p = panel(root.path());
        let pixels = sample(56, 80);
        p.add_reference(Reference::new(
            &ctx,
            "original".into(),
            &pixels,
            Some(&pixels),
        ));
        fs::create_dir(root.path().join("history.json")).unwrap();
        assert!(p.save_current_edit("rollback").is_err());
        assert!(
            p.art
                .memory
                .store(p.art.refs[0].image.path(), "收藏".into(), "示例".into())
                .is_err()
        );
        assert!(p.art.memory.assets.is_empty());
        assert_eq!(fs::read_dir(root.path()).unwrap().count(), 1);
        assert!(p.art.memory.edits.is_empty());
    }
    #[test]
    fn draft_does_not_serialize_credentials_and_asset_paths_cannot_escape() {
        let directory = tempfile::tempdir().unwrap();
        let mut panel = Panel::default();
        panel.compose.token = "sensitive".into();
        panel.compose.api = "server-private".into();
        panel.request.prompt = "可恢复".into();
        let mut book = Memory::load_at(Some(directory.path().into()));
        book.draft = Some(panel.draft());
        let source = directory.path().join("test.png");
        image::RgbaImage::new(12, 12).save(&source).unwrap();
        book.store(&source, "example".into(), "detail".into())
            .unwrap();
        let serial = fs::read_to_string(directory.path().join("history.json")).unwrap();
        assert!(!serial.contains("sensitive") && !serial.contains("server-private"));
        let fresh = Memory::load_at(Some(directory.path().into()));
        assert_eq!(fresh.draft.as_ref().unwrap().prompt, "可恢复");
        assert!(fresh.path("../test").is_none());
        assert_eq!(
            fs::read(fresh.path(&fresh.assets[0].id).unwrap()).unwrap(),
            fs::read(source).unwrap()
        );
    }
}
