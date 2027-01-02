use super::*;

#[derive(Clone, Copy, Default, Debug, Deserialize, Serialize, PartialEq, Eq)]
pub(super) enum Mode {
    #[default]
    Auto,
    New,
    Guide,
    Patch,
    Outfit,
    Hair,
    Expression,
    LeftPin,
    RightPin,
    Front,
    Left,
    Right,
    Back,
    Views,
    Expressions,
}

impl Mode {
    pub const CHOICES: [Self; 15] = [
        Self::Auto,
        Self::New,
        Self::Guide,
        Self::Patch,
        Self::Outfit,
        Self::Hair,
        Self::Expression,
        Self::LeftPin,
        Self::RightPin,
        Self::Front,
        Self::Left,
        Self::Right,
        Self::Back,
        Self::Views,
        Self::Expressions,
    ];

    pub fn name(self) -> &'static str {
        match self {
            Self::Auto => "自动理解",
            Self::New => "文字生成",
            Self::Guide => "整图参考",
            Self::Patch => "局部重绘",
            Self::Outfit => "保留面部换装",
            Self::Hair => "重绘头发",
            Self::Expression => "调整表情",
            Self::LeftPin => "画面左发饰",
            Self::RightPin => "画面右发饰",
            Self::Front => "正面立绘",
            Self::Left => "朝左转身",
            Self::Right => "朝右转身",
            Self::Back => "背面参考",
            Self::Views => "辅助三视图",
            Self::Expressions => "三种表情",
        }
    }
    pub fn uses_image(self) -> bool {
        !matches!(self, Self::Auto | Self::New)
    }
    pub fn localized(self) -> bool {
        matches!(
            self,
            Self::Patch
                | Self::Expression
                | Self::Expressions
                | Self::Outfit
                | Self::Hair
                | Self::LeftPin
                | Self::RightPin
        )
    }
    pub fn recipe(self, index: u32) -> (&'static str, &'static str) {
        match self {
            Self::Auto | Self::New => ("new", ""),
            Self::Guide => ("reference", "same character illustration"),
            Self::Patch => ("patch", "continuous matching details"),
            Self::Outfit => ("outfit", "new outfit, same character"),
            Self::Hair => ("hair", "new hairstyle, same character"),
            Self::Expression => ("expression", "expressive eyes, same character"),
            Self::LeftPin => ("left_pin", "hair ornament"),
            Self::RightPin => ("right_pin", "hair ornament"),
            Self::Front => (
                "front",
                "full length, front view, arms apart, white background",
            ),
            Self::Left => ("left", "three-quarter view facing left"),
            Self::Right => ("right", "three-quarter view facing right"),
            Self::Back => ("back", "back view"),
            Self::Views => [Self::Left, Self::Front, Self::Right][index.min(2) as usize].recipe(0),
            Self::Expressions => (
                "expression",
                [
                    "bright smile",
                    "surprised expression, open mouth",
                    "sad expression, tears",
                ][index.min(2) as usize],
            ),
        }
    }
    pub fn series(self) -> bool {
        matches!(self, Self::Views | Self::Expressions)
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum Plan {
    Draw(Mode),
    Send(Target),
    Uncertain,
}

impl Plan {
    pub fn parse(choice: Mode, text: &str, attached: bool, patch: bool, recent: bool) -> Self {
        use Mode::*;
        let q = text.trim().to_lowercase();
        let any = |terms: &[&str]| terms.iter().any(|v| q.contains(v));
        if choice != Auto {
            return Self::Draw(choice);
        }
        let send = any(&[
            "送入",
            "送到",
            "开始",
            "直接",
            "转入",
            "去分层",
            "自动分层",
            "一键",
            "建模",
            "把这",
            "智能分层",
            "导入",
            "放到",
            "分层吧",
            "segment this",
            "build model",
        ]) || matches!(q.as_str(), "分层" | "上画布");
        if send && any(&["分层", "建模", "画布", "segment this", "build model"]) {
            if any(&[
                "不要",
                "别",
                "暂不",
                "先不",
                "不想",
                "不需要",
                "取消",
                "不用",
                "不要",
                "去掉",
                "don't",
                "not ",
            ]) {
                return Self::Uncertain;
            }
            if !any(&[
                "适合",
                "利于",
                "方便",
                "重新生成",
                "生成一个",
                "辅助素材",
                "再送",
                "生成后",
            ]) {
                if any(&["建模", "build model"]) {
                    return Self::Send(Target::Build);
                }
                if any(&["分层", "segment this"]) {
                    return Self::Send(Target::Segment);
                }
                if any(&["画布"]) {
                    return Self::Send(Target::Canvas);
                }
            }
        }
        if patch {
            return Self::Draw(Patch);
        }
        let edits = attached
            || any(&[
                "当前",
                "上一张",
                "这个角色",
                "这一张",
                "保留",
                "重新",
                "参考",
                "改为",
                "改成",
                "换装",
                "换衣",
                "修改",
                "重绘",
                "补图",
                "补画",
                "单独",
                "差分",
                "继续",
                "辅助素材",
                "三视图",
                "多角度",
            ])
            || recent && any(&["再", "换", "调整", "笑", "发型", "发饰", "变成", "换成"]);
        if edits
            && any(&[
                "不要修改",
                "不要重新",
                "不要换",
                "不要改",
                "别改",
                "保持不变",
            ])
            && !any(&["只改", "只换", "仅改", "修改服装"])
        {
            return Self::Uncertain;
        }
        let m = if any(&["三视图", "辅助素材", "多角度", "多个角度", "turnaround"]) {
            Views
        } else if any(&["表情差分", "三种表情", "多种表情", "expressions"]) {
            Expressions
        } else if !edits {
            New
        } else if any(&["发饰", "发夹", "发卡", "hair pin", "hairpin"]) {
            if any(&["右", "right"]) {
                RightPin
            } else if any(&["左", "left"]) {
                LeftPin
            } else {
                Patch
            }
        } else if any(&[
            "换装", "服装", "换衣", "衣服", "穿上", "外套", "裙子", "outfit", "costume",
        ]) {
            Outfit
        } else if any(&["发型", "头发", "发色", "hairstyle"]) {
            Hair
        } else if any(&["表情", "微笑", "笑容", "惊讶", "眨眼", "smile"]) {
            Expression
        } else if any(&["局部", "补图", "补画", "部件", "圈选", "inpaint"]) {
            Patch
        } else if any(&["正面", "适合分层", "front view"]) {
            Front
        } else if any(&["左转", "向左"]) {
            Left
        } else if any(&["右转", "向右"]) {
            Right
        } else if any(&["背面", "背影"]) {
            Back
        } else {
            Guide
        };
        Self::Draw(m)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn document_intents_are_executable() {
        let parse = |s| Plan::parse(Mode::Auto, s, false, false, true);
        use Mode::*;
        for (text, m) in [
            ("帮我生成一个适合制作 Live2D 的二次元少女角色", New),
            ("保留这个角色的脸部特征，修改服装", Outfit),
            ("参考上一张图片重新生成发型", Hair),
            ("将当前角色改为更加适合分层的正面形象", Front),
            ("单独重新生成右侧发饰", RightPin),
            ("对这个部件进行局部补图", Patch),
            ("根据当前角色生成适合模型制作的辅助素材", Views),
            ("帮我做表情差分", Expressions),
        ] {
            assert_eq!(parse(text), Plan::Draw(m));
        }
        assert_eq!(
            parse("直接将当前素材送入智能分层工作区"),
            Plan::Send(Target::Segment)
        );
        assert_eq!(parse("直接建模"), Plan::Send(Target::Build));
        assert_eq!(parse("先不要建模"), Plan::Uncertain);
        assert_ne!(parse("生成一个适合分层的角色"), Plan::Send(Target::Segment));
        assert_eq!(
            Plan::parse(Mode::Patch, "直接建模", true, true, true),
            Plan::Draw(Patch)
        );
    }
}
