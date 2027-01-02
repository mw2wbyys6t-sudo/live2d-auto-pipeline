#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, serde::Deserialize, serde::Serialize)]
pub enum Lang {
    #[default]
    Zh,
    En,
    Ja,
}

impl Lang {
    pub const ALL: [Self; 3] = [Self::Zh, Self::En, Self::Ja];

    pub fn toggle(&mut self) {
        *self = match self {
            Self::Zh => Self::En,
            Self::En => Self::Ja,
            Self::Ja => Self::Zh,
        };
    }

    pub fn code(self) -> &'static str {
        match self {
            Self::Zh => "中",
            Self::En => "EN",
            Self::Ja => "日",
        }
    }

    pub fn label(self) -> &'static str {
        match self {
            Self::Zh => "中文",
            Self::En => "English",
            Self::Ja => "日本語",
        }
    }

    pub fn pick<'a>(self, zh: &'a str, en: &'a str) -> &'a str {
        match self {
            Self::Zh => zh,
            Self::En | Self::Ja => en,
        }
    }

    pub fn pick3<'a>(self, zh: &'a str, en: &'a str, ja: &'a str) -> &'a str {
        match self {
            Self::Zh => zh,
            Self::En => en,
            Self::Ja => ja,
        }
    }

    #[allow(dead_code)]
    pub fn from_system_locale() -> Self {
        for var in ["LC_ALL", "LC_MESSAGES", "LANG"] {
            if let Ok(val) = std::env::var(var) {
                let lower = val.to_lowercase();
                if lower.starts_with("ja") {
                    return Self::Ja;
                }
                if lower.starts_with("en") {
                    return Self::En;
                }
                if lower.starts_with("zh") {
                    return Self::Zh;
                }
            }
        }
        Self::Zh
    }
}

#[cfg(test)]
mod tests {
    use super::Lang;

    #[test]
    fn cycles_all_three_languages() {
        let mut l = Lang::Zh;
        assert_eq!(l.pick3("新建", "New", "新規"), "新建");
        l.toggle();
        assert_eq!(l, Lang::En);
        assert_eq!(l.pick3("新建", "New", "新規"), "New");
        l.toggle();
        assert_eq!(l, Lang::Ja);
        assert_eq!(l.pick3("新建", "New", "新規"), "新規");
        l.toggle();
        assert_eq!(l, Lang::Zh);
        assert_eq!(Lang::ALL.len(), 3);
        for lang in Lang::ALL {
            assert!(!lang.code().is_empty());
            assert!(!lang.label().is_empty());
        }
    }
}
