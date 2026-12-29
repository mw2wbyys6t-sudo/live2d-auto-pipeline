//! Built-in 50-voice offline neural preset catalog (mirrored 1:1 with `llm_bridge/tts/local_tts.py`).
//!
//! All 50 voices run strictly locally via Kokoro-82M v1.1 FP32 (Apache-2.0) + sherpa-onnx (Apache-2.0),
//! grouped into 7 creator categories with panic-free filtering.

#[derive(Clone, Copy, Debug)]
pub struct BuiltinVoicePreset {
    pub id: &'static str,
    pub name: &'static str,
    pub category: &'static str,
    pub category_label: &'static str,
    pub approx_f0_hz: u16,
    pub tag: &'static str,
    pub desc: &'static str,
}

pub const VOICE_CATEGORIES: [(&str, &str); 8] = [
    ("all", "全部 50"),
    ("loli", "萝莉萌系"),
    ("girl", "少女偶像"),
    ("yujie", "御姐熟女"),
    ("boy", "少年正太"),
    ("male", "青年大叔"),
    ("special", "播音特色"),
    ("en", "英文双语"),
];

pub const BUILTIN_VOICE_PRESETS: [BuiltinVoicePreset; 50] = [
    // ── 1. 萝莉与萌系 (8) ──
    BuiltinVoicePreset { id: "loli_soft", name: "软萌萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 336, tag: "奶音/高甜", desc: "高甜软糯的小奶音萝莉，适合萌系桌宠日常撒娇" },
    BuiltinVoicePreset { id: "loli_tsundere", name: "傲娇萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 322, tag: "清脆/娇俏", desc: "高频清脆、语速轻快的傲娇小萝莉声线" },
    BuiltinVoicePreset { id: "loli_sweet", name: "奶声甜萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 326, tag: "甜妹/幼态", desc: "甜美圆润的童真萝莉音，吐字柔和自然" },
    BuiltinVoicePreset { id: "loli_sleepy", name: "慵懒猫系萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 313, tag: "猫系/慢拍", desc: "语速舒缓、迷糊软糯的猫系小萝莉" },
    BuiltinVoicePreset { id: "loli_energetic", name: "元气小萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 310, tag: "元气/活泼", desc: "活力满满、明亮跳脱的元气小女孩音色" },
    BuiltinVoicePreset { id: "loli_imp", name: "小恶魔萝莉", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 312, tag: "俏皮/毒舌", desc: "古灵精怪、俏皮捉弄感的小恶魔萝莉声线" },
    BuiltinVoicePreset { id: "loli_elf", name: "精灵萌宠", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 324, tag: "精灵/空灵", desc: "超高频轻灵带微混响的奇幻小精灵/宠物精灵音" },
    BuiltinVoicePreset { id: "loli_chibi", name: "Q版团子", category: "loli", category_label: "萝莉萌系", approx_f0_hz: 313, tag: "Q版/萌宠", desc: "软弹圆润、极高辨识度的 Q 版萌宠团子音" },
    // ── 2. 少女与偶像 (10) ──
    BuiltinVoicePreset { id: "zh_female_gentle", name: "温柔女声 · 默认", category: "girl", category_label: "少女偶像", approx_f0_hz: 212, tag: "默认/柔和", desc: "自然柔和的中文女声，适合桌宠日常陪伴对话" },
    BuiltinVoicePreset { id: "zh_female_clear", name: "清亮女声", category: "girl", category_label: "少女偶像", approx_f0_hz: 241, tag: "清亮/清晰", desc: "音色清亮、吐字干净利落的中文少女声线" },
    BuiltinVoicePreset { id: "zh_female_bright", name: "元气少女", category: "girl", category_label: "少女偶像", approx_f0_hz: 250, tag: "元气/二次元", desc: "活泼明快、富有感染力的二次元元气少女音" },
    BuiltinVoicePreset { id: "girl_sweet_idol", name: "甜美偶像", category: "girl", category_label: "少女偶像", approx_f0_hz: 279, tag: "偶像/甜美", desc: "清甜明亮的虚拟偶像女声，适合直播互动" },
    BuiltinVoicePreset { id: "girl_campus", name: "校园学妹", category: "girl", category_label: "少女偶像", approx_f0_hz: 274, tag: "学妹/青春", desc: "青春洋溢、亲切自然的校园学妹声线" },
    BuiltinVoicePreset { id: "girl_catgirl", name: "猫耳萌娘", category: "girl", category_label: "少女偶像", approx_f0_hz: 258, tag: "猫娘/兽耳", desc: "高频明澈灵动的猫耳娘二次元角色声线" },
    BuiltinVoicePreset { id: "girl_tsundere", name: "傲娇大小姐", category: "girl", category_label: "少女偶像", approx_f0_hz: 253, tag: "傲娇/千金", desc: "语速干脆、清亮带微俏气场的傲娇大小姐" },
    BuiltinVoicePreset { id: "girl_healer", name: "治愈系少女", category: "girl", category_label: "少女偶像", approx_f0_hz: 250, tag: "治愈/舒缓", desc: "语速柔缓温暖、令人放松的治愈系女声" },
    BuiltinVoicePreset { id: "girl_kuudere", name: "三无冷淡少女", category: "girl", category_label: "少女偶像", approx_f0_hz: 238, tag: "三无/高冷", desc: "冷静克制、起伏极小的三无冷淡少女声线" },
    BuiltinVoicePreset { id: "girl_shy", name: "害羞内向少女", category: "girl", category_label: "少女偶像", approx_f0_hz: 235, tag: "害羞/轻声", desc: "带轻微气声与慢节奏的害羞内向少女音" },
    // ── 3. 御姐与熟女 (8) ──
    BuiltinVoicePreset { id: "zh_neutral_alto", name: "知性中音", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 183, tag: "知性/沉稳", desc: "沉稳从容的中低频知性女声，适合讲解与播报" },
    BuiltinVoicePreset { id: "yujie_queen", name: "冷艳女王", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 190, tag: "女王/霸气", desc: "低沉冷艳、极具压场气势的女王御姐音" },
    BuiltinVoicePreset { id: "yujie_bigsis", name: "温柔大姐姐", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 200, tag: "大姐姐/醇厚", desc: "温暖包容、音色厚实的知心大姐姐声线" },
    BuiltinVoicePreset { id: "yujie_lazy", name: "慵懒御姐", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 202, tag: "慵懒/磁性", desc: "慢拍随性、极具松弛感的磁性慵懒御姐" },
    BuiltinVoicePreset { id: "yujie_boss", name: "职场女总裁", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 203, tag: "干练/女强人", desc: "利落果断、中低音浑厚的精英女总裁声线" },
    BuiltinVoicePreset { id: "yujie_villainess", name: "恶役千金", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 209, tag: "千金/华丽", desc: "锋芒清晰、高贵傲慢的恶役大小姐/贵族女声" },
    BuiltinVoicePreset { id: "yujie_ancient", name: "古风仙子", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 210, tag: "古风/仙子", desc: "温婉悠远、适合仙侠古风角色的典雅女声" },
    BuiltinVoicePreset { id: "yujie_yandere", name: "病娇御姐", category: "yujie", category_label: "御姐熟女", approx_f0_hz: 213, tag: "病娇/耳语", desc: "轻柔贴耳、微带危险气息的病娇御姐声线" },
    // ── 4. 少年与正太 (6) ──
    BuiltinVoicePreset { id: "boy_shota", name: "软萌正太", category: "boy", category_label: "少年正太", approx_f0_hz: 186, tag: "正太/童声", desc: "清亮活泼的小男孩正太音，适合 Q 版男宠与小少年" },
    BuiltinVoicePreset { id: "boy_energetic", name: "热血少年", category: "boy", category_label: "少年正太", approx_f0_hz: 165, tag: "热血/阳光", desc: "朝气十足、清朗有力的王道动漫热血少年音" },
    BuiltinVoicePreset { id: "boy_campus", name: "清爽校草", category: "boy", category_label: "少年正太", approx_f0_hz: 163, tag: "校草/清爽", desc: "干净纯粹的青春校园男同学声线" },
    BuiltinVoicePreset { id: "boy_prince", name: "温柔小王子", category: "boy", category_label: "少年正太", approx_f0_hz: 157, tag: "王子/优雅", desc: "礼貌温润、细腻柔和的贵公子少年音" },
    BuiltinVoicePreset { id: "boy_cool", name: "高冷学长", category: "boy", category_label: "少年正太", approx_f0_hz: 155, tag: "高冷/学长", desc: "清冷克制、语调平稳的高冷系少年学长" },
    BuiltinVoicePreset { id: "boy_swordsman", name: "古风少侠", category: "boy", category_label: "少年正太", approx_f0_hz: 151, tag: "古风/少侠", desc: "意气风发、干脆爽朗的古风江湖少侠音" },
    // ── 5. 青年与大叔 (8) ──
    BuiltinVoicePreset { id: "zh_male_warm", name: "温和男声", category: "male", category_label: "青年大叔", approx_f0_hz: 140, tag: "暖男/青年", desc: "自然温和的中文青年暖男声线" },
    BuiltinVoicePreset { id: "zh_male_clear", name: "清朗男声", category: "male", category_label: "青年大叔", approx_f0_hz: 134, tag: "清朗/明快", desc: "吐字清晰明快的青年男声" },
    BuiltinVoicePreset { id: "zh_male_deep", name: "低沉男声", category: "male", category_label: "青年大叔", approx_f0_hz: 119, tag: "低沉/克隆基底", desc: "浑厚低沉的中文男声，亦适合低音克隆基底" },
    BuiltinVoicePreset { id: "male_scholar", name: "温雅公子", category: "male", category_label: "青年大叔", approx_f0_hz: 151, tag: "古风/儒雅", desc: "书卷气浓郁、温润谦和的古风青年公子音" },
    BuiltinVoicePreset { id: "male_knight", name: "忠犬骑士", category: "male", category_label: "青年大叔", approx_f0_hz: 138, tag: "骑士/可靠", desc: "稳重诚恳、让人安心的守护系男声" },
    BuiltinVoicePreset { id: "male_ceo", name: "磁性霸总", category: "male", category_label: "青年大叔", approx_f0_hz: 116, tag: "霸总/低音炮", desc: "胸腔共鸣饱满、磁性深沉的霸道总裁低音炮" },
    BuiltinVoicePreset { id: "male_uncle", name: "沉稳大叔", category: "male", category_label: "青年大叔", approx_f0_hz: 113, tag: "大叔/醇厚", desc: "厚重醇和、成熟稳重的大叔声线" },
    BuiltinVoicePreset { id: "male_villain", name: "低沉魔王", category: "male", category_label: "青年大叔", approx_f0_hz: 92, tag: "魔王/反派", desc: "极低沉浑厚、带史诗压迫感的魔王/BOSS 声线" },
    // ── 6. 播音与特色角色 (6) ──
    BuiltinVoicePreset { id: "spec_anchor_f", name: "新闻女主播", category: "special", category_label: "播音特色", approx_f0_hz: 216, tag: "播音/标准", desc: "字正腔圆、端庄大方的专业新闻播音女声" },
    BuiltinVoicePreset { id: "spec_anchor_m", name: "播音男主播", category: "special", category_label: "播音特色", approx_f0_hz: 110, tag: "播音/浑厚", desc: "声音宽厚稳重、适合正式播报的男主播声线" },
    BuiltinVoicePreset { id: "spec_narrator", name: "有声书旁白", category: "special", category_label: "播音特色", approx_f0_hz: 124, tag: "旁白/故事", desc: "娓娓道来、极具叙事沉浸感的有声书旁白" },
    BuiltinVoicePreset { id: "spec_cyber_ai", name: "赛博 AI 助手", category: "special", category_label: "播音特色", approx_f0_hz: 232, tag: "AI/科技", desc: "清晰冷静带微科技谐波的赛博朋克/智械 AI 语音" },
    BuiltinVoicePreset { id: "spec_radio_retro", name: "复古电台", category: "special", category_label: "播音特色", approx_f0_hz: 128, tag: "电台/复古", desc: "带模拟广播频响与温暖饱和度的复古深夜电台音" },
    BuiltinVoicePreset { id: "spec_ethereal_spirit", name: "空灵星神", category: "special", category_label: "播音特色", approx_f0_hz: 247, tag: "空灵/混响", desc: "轻盈缥缈带柔和空间混响的神明/星灵声线" },
    // ── 7. 英文与双语 (4) ──
    BuiltinVoicePreset { id: "en_female_maple", name: "English · Maple", category: "en", category_label: "英文双语", approx_f0_hz: 253, tag: "US/Clear", desc: "Clear US English female voice (Kokoro af_maple)" },
    BuiltinVoicePreset { id: "en_female_sol", name: "English · Sol", category: "en", category_label: "英文双语", approx_f0_hz: 219, tag: "US/Warm", desc: "Warm conversational US English female voice" },
    BuiltinVoicePreset { id: "en_female_vale", name: "English · Vale", category: "en", category_label: "英文双语", approx_f0_hz: 179, tag: "UK/Calm", desc: "Calm British English alto voice (Kokoro bf_vale)" },
    BuiltinVoicePreset { id: "en_cute_anime", name: "English · Anime Cute", category: "en", category_label: "英文双语", approx_f0_hz: 284, tag: "Anime/Loli", desc: "Bright high-pitched anime VTuber English voice" },
];

pub fn find_builtin_preset(id: &str) -> Option<&'static BuiltinVoicePreset> {
    BUILTIN_VOICE_PRESETS.iter().find(|p| p.id == id)
}

pub fn matches_voice_filter(p: &BuiltinVoicePreset, category: &str, query: &str) -> bool {
    if category != "all" && p.category != category {
        return false;
    }
    let q = query.trim().to_lowercase();
    if q.is_empty() {
        return true;
    }
    p.id.to_lowercase().contains(&q)
        || p.name.to_lowercase().contains(&q)
        || p.category_label.to_lowercase().contains(&q)
        || p.tag.to_lowercase().contains(&q)
        || p.desc.to_lowercase().contains(&q)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    #[test]
    fn fifty_builtin_presets_are_unique_and_categorized() {
        assert_eq!(BUILTIN_VOICE_PRESETS.len(), 50);
        let ids: HashSet<&str> = BUILTIN_VOICE_PRESETS.iter().map(|p| p.id).collect();
        assert_eq!(ids.len(), 50);
        assert!(find_builtin_preset("loli_soft").is_some());
        assert!(find_builtin_preset("zh_female_gentle").is_some());
        assert!(find_builtin_preset("male_ceo").is_some());
        assert!(find_builtin_preset("spec_cyber_ai").is_some());
        let loli_hits: Vec<_> = BUILTIN_VOICE_PRESETS
            .iter()
            .filter(|p| matches_voice_filter(p, "loli", ""))
            .collect();
        assert_eq!(loli_hits.len(), 8);
        let search_hits: Vec<_> = BUILTIN_VOICE_PRESETS
            .iter()
            .filter(|p| matches_voice_filter(p, "all", "萝莉"))
            .collect();
        assert!(search_hits.len() >= 6);
    }
}
