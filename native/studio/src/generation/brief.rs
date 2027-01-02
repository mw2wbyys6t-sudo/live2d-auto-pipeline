//! Editable character brief. These are application-level constraints, not a trained model.
use super::*;

#[derive(Default, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub(super) enum Purpose {
    #[default]
    Free,
    Anime,
    Model,
    Detail,
}

impl Purpose {
    fn name(self) -> &'static str {
        match self {
            Self::Free => "自由创作",
            Self::Anime => "二次元原画",
            Self::Model => "Live2D 立绘",
            Self::Detail => "部件参考",
        }
    }
}

#[derive(Default, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(default)]
pub(super) struct Brief {
    fields: [String; 7],
}
const SLOTS: [(&str, &[&str]); 7] = [
    ("人物与比例", &["成年", "岁", "少女", "女性", "男性", "体型", "身高", "比例", "adult", "build"]),
    ("面部与眼睛", &["眼", "瞳", "眉", "嘴", "脸", "肤色", "雀斑", "eyes", "skin", "face"]),
    ("头发与发饰", &["头发", "发色", "卷发", "直发", "发型", "发饰", "发卡", "马尾", "发夹", "短发", "长发", "刘海", "hair", "braid"]),
    ("服装与领口", &["上衣", "衬衫", "外套", "披风", "裙", "裤", "袖", "领", "鞋", "靴", "jacket", "shirt", "coat", "boots", "dress"]),
    ("饰品与道具", &["手镯", "项链", "耳", "戒指", "蝴蝶结", "腰带", "道具", "挂件", "帽", "bow", "necklace"]),
    ("构图与动作", &["手", "角度", "姿势", "运动", "转头", "物理", "飘", "舞", "正面", "侧面", "半身", "全身", "视角", "body", "pose", "view"]),
    ("画风与背景", &["画风", "原画", "背景", "水彩", "线稿", "动漫", "色调", "漫画", "风格", "background", "anime", "line art"]),
];
impl Brief {
    pub fn empty(&self) -> bool { self.fields.iter().all(|s| s.trim().is_empty()) }
    pub fn limit(&mut self) {
        for field in &mut self.fields {
            *field = field.chars().take(240).collect();
        }
    }
    fn extract(&mut self, text: &mut String) {
        let mut rest = vec![];
        for phrase in text.split(['，', ',', '。', ';', '；', '\n']).map(str::trim).filter(|v| !v.is_empty()) {
            let lower = phrase.to_lowercase();
            if let Some(i) = SLOTS.iter().position(|(_, cues)| cues.iter().any(|k| lower.contains(k))) {
                let field = &mut self.fields[i];
                if field.chars().count() + phrase.chars().count() + 1 <= 240 {
                    if !field.is_empty() { field.push('，'); }
                    field.push_str(phrase);
                    continue;
                }
            }
            rest.push(phrase);
        }
        *text = rest.join("，");
    }
}

impl Compose {
    pub(super) fn guide_figure(&self, prompt: &str) -> bool {
        if self.source != Source::Builtin || self.purpose != Purpose::Model { return false; }
        let text = prompt.to_lowercase();
        let has = |choices: &[&str]| choices.iter().any(|word| text.contains(word));
        has(&["full body", "full length", "全身"])
            && has(&["plain white background", "white background", "纯白背景", "白底"])
            && !has(&["半身", "特写", "胸像", "头像", "坐姿", "侧身", "背面", "展开", "张开", "巨翼",
                      "portrait", "close-up", "closeup", "bust", "waist up", "sitting", "wings", "arms spread", "back view"])
    }

    pub(super) fn describe(&self, description: &str) -> String {
        let mut tags = vec![LOOKS[self.preset].1, description.trim()];
        tags.extend(self.brief.fields.iter().map(|s| s.trim()));
        tags.push(STYLES[self.style].1);
        let raw = tags.iter().filter(|s| !s.is_empty()).copied().collect::<Vec<_>>().join(", ");
        if raw.is_empty() { return raw; }
        let has = |choices: &[&str]| {
            let lower = raw.to_lowercase();
            choices.iter().any(|s| lower.contains(s))
        };
        let local = self.source != Source::Moss;
        let mut recipe = vec![raw.as_str()];
        match self.purpose {
            Purpose::Free => {}
            Purpose::Anime => recipe.push(if local {
                "solo, expressive anime character design, precise linework, balanced cel shading, detailed eyes"
            } else {
                "单人二次元角色原画，五官神态鲜明，线条有轻重变化，眼睛细节清晰，服装材质和色彩协调"
            }),
            Purpose::Model => {
                if !has(&["半身", "胸像", "头像", "全身", "特写", "portrait", "bust", "full body", "waist up"]) {
                    recipe.push(if local {"full body, feet in frame"} else {"完整全身站姿，从发顶到鞋底都在画面内"});
                }
                if !has(&["侧面", "侧身", "侧脸", "背面", "朝左", "朝右", "正面", "profile", "view", "角度"]) {
                    recipe.push(if local {"front view"} else {"正面平视，头部居中"});
                }
                if !has(&["背景", "底色", "纯色底", "白底", "background"]) {
                    recipe.push(if local {"plain white background"} else {"均匀浅色纯背景，人物轮廓与背景对比清楚"});
                }
                recipe.push(if local {
                    "solo, clean anime lineart, distinct irises and lips, separate hair locks, visible collar and cuffs, clear silhouette, margin"
                } else {
                    "单人二次元立绘，画面四周留白。清晰的眼睑、虹膜与唇线，前发、鬓发和后发分束，发丝不遮五官。领口与颈部、衣袖与躯干轮廓分明，配饰有明确连接点。保留原角色的材质、装饰和个性。只画一个完整角色，无拆件排版、网格、标签或标题"
                });
                if !has(&["半身", "特写", "胸像", "头像", "手", "持", "抱", "插兜", "挥", "portrait", "hands", "holding"]) {
                    recipe.push(if local {"arms slightly apart, relaxed hands"} else {"双臂自然垂下，与躯干略分开，双手完整可见，指节清楚"});
                }
            }
            Purpose::Detail => recipe.push(if local {"isolated accessory study, clean contours, plain background"} else {"单独展示所指定部件，保留连接与遮挡处结构，轮廓清晰，纯色底，不画拆解图或文字标注"}),
        }
        recipe.join(", ")
    }
}

impl Panel {
    pub(super) fn brief_editor(&mut self, ui: &mut egui::Ui) {
        let c = &mut self.compose;
        ui.horizontal_wrapped(|ui| {
            egui::ComboBox::from_id_salt("art-purpose")
                .width(109.).selected_text(c.purpose.name()).show_ui(ui, |ui| {
                    for p in [Purpose::Free, Purpose::Anime, Purpose::Model, Purpose::Detail] {
                        ui.selectable_value(&mut c.purpose, p, p.name());
                    }
                });
            ui.collapsing("角色设定", |ui| {
                if ui.small_button("按短句整理描述").on_hover_text("将能识别的短句移入可编辑设定，其余留在输入框中").clicked() {
                    c.brief.extract(&mut self.request.prompt);
                }
                for (i,(title,_)) in SLOTS.iter().enumerate() {
                    ui.add(egui::TextEdit::singleline(&mut c.brief.fields[i])
                        .desired_width(ui.available_width().min(270.)).hint_text(*title).char_limit(240));
                }
                if !c.brief.empty() && ui.small_button("合回描述").clicked() {
                    let mut entries = vec![self.request.prompt.clone()];
                    entries.extend(c.brief.fields.iter().filter(|v| !v.is_empty()).cloned());
                    let text = entries.into_iter().filter(|s| !s.is_empty()).collect::<Vec<_>>().join("，");
                    if text.chars().count() <= 3600 {
                        self.request.prompt = text;
                        c.brief = Default::default();
                    } else {
                        self.status = "内容较长，保留当前设定。".into();
                    }
                }
            });
        });
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn editable_fields_keep_user_overrides() {
        let mut c = Compose::default();
        let mut text = "成年旅行者，半身，侧面，淡蓝背景，长发，绿色披风，手持小灯，温和".to_string();
        c.brief.extract(&mut text);
        assert_eq!(text, "温和");
        c.purpose = Purpose::Model;
        c.source = Source::Moss;
        let prompt = c.describe(&text);
        for included in ["成年旅行者", "长发", "手持小灯", "侧面", "淡蓝背景", "半身", "绿色披风", "温和"] {
            assert_eq!(prompt.matches(included).count(), 1);
        }
        for excluded in ["双臂自然垂下", "完整全身站姿", "均匀浅色纯背景", "正面平视"] {
            assert!(!prompt.contains(excluded));
        }
    }
}
