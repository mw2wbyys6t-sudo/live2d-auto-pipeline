#!/usr/bin/env python3
"""Local offline neural TTS provider powered by sherpa-onnx (Apache-2.0, zero PyTorch).

Primary model:
    ``kokoro-multi-lang-v1_1`` (FP32 ONNX, Apache-2.0, 103 Chinese + English voices, 24 kHz).
Fallback model:
    ``vits-piper-zh_CN-xiao_ya-medium`` (VITS/Piper ONNX, MIT, Mandarin Chinese).

Built-in curated catalog:
    **50 distinct, acoustically-profiled voices** grouped into 7 creator categories
    (萝莉与萌系 / 少女与偶像 / 御姐与熟女 / 少年与正太 / 青年与大叔 / 播音与特色 / 英文与双语).
    All 46 Chinese presets use 46 unique empirically measured Kokoro neural speaker IDs
    (spanning 99.8 Hz deep bass to 313.7 Hz high loli), optionally enhanced with clean
    phase-vocoder pitch/formant shaping and studio character FX.
"""
from __future__ import annotations

import asyncio
import io
import threading
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np

from core.logger import get_logger
from llm_bridge.tts.base import TTSProvider
from llm_bridge.tts.lip_sync import extract_audio_metrics, save_wav_pcm16
from llm_bridge.tts.voice_fx import shape_voice_waveform

log = get_logger("tts.local_neural")


@dataclass(frozen=True)
class VoicePreset:
    voice_id: str
    display_name: str
    category: str
    category_label: str
    language: str
    gender: str
    speaker_id: int
    approx_f0_hz: float
    pitch_semitones: float = 0.0
    default_speed: float = 1.0
    fx: str = "none"
    tags: Tuple[str, ...] = ()
    description: str = ""


VOICE_CATEGORIES: Tuple[Tuple[str, str], ...] = (
    ("loli", "萝莉萌系"),
    ("girl", "少女偶像"),
    ("yujie", "御姐熟女"),
    ("boy", "少年正太"),
    ("male", "青年大叔"),
    ("special", "播音特色"),
    ("en", "英文双语"),
)

# 50 curated voices empirically profiled from assets/models/tts/kokoro-multi-lang-v1_1 (103 neural speakers).
# All 10 original v7 voice IDs are preserved for full backward compatibility.
KOKORO_V11_PRESETS: Tuple[VoicePreset, ...] = (
    # ── 1. 萝莉与萌系 (8) ──
    VoicePreset(
        voice_id="loli_soft",
        display_name="软萌萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=41,
        approx_f0_hz=336.0,
        pitch_semitones=1.2,
        default_speed=1.02,
        tags=("萝莉", "软萌", "奶音", "可爱"),
        description="高甜软糯的小奶音萝莉，适合萌系桌宠日常撒娇",
    ),
    VoicePreset(
        voice_id="loli_tsundere",
        display_name="傲娇萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=23,
        approx_f0_hz=322.0,
        pitch_semitones=0.8,
        default_speed=1.08,
        tags=("萝莉", "傲娇", "清脆", "娇俏"),
        description="高频清脆、语速轻快的傲娇小萝莉声线",
    ),
    VoicePreset(
        voice_id="loli_sweet",
        display_name="奶声甜萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=11,
        approx_f0_hz=326.0,
        pitch_semitones=1.0,
        default_speed=1.00,
        tags=("萝莉", "甜妹", "治愈", "幼态"),
        description="甜美圆润的童真萝莉音，吐字柔和自然",
    ),
    VoicePreset(
        voice_id="loli_sleepy",
        display_name="慵懒猫系萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=40,
        approx_f0_hz=313.0,
        pitch_semitones=0.5,
        default_speed=0.92,
        tags=("萝莉", "猫系", "慵懒", "软糯"),
        description="语速舒缓、迷糊软糯的猫系小萝莉",
    ),
    VoicePreset(
        voice_id="loli_energetic",
        display_name="元气小萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=39,
        approx_f0_hz=310.0,
        pitch_semitones=0.8,
        default_speed=1.08,
        tags=("萝莉", "元气", "活泼", "开朗"),
        description="活力满满、明亮跳脱的元气小女孩音色",
    ),
    VoicePreset(
        voice_id="loli_imp",
        display_name="小恶魔萝莉",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=54,
        approx_f0_hz=312.0,
        pitch_semitones=1.2,
        default_speed=1.06,
        tags=("萝莉", "小恶魔", "毒舌", "俏皮"),
        description="古灵精怪、俏皮捉弄感的小恶魔萝莉声线",
    ),
    VoicePreset(
        voice_id="loli_elf",
        display_name="精灵萌宠",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=43,
        approx_f0_hz=324.0,
        pitch_semitones=2.4,
        default_speed=1.04,
        fx="ethereal",
        tags=("萝莉", "精灵", "萌宠", "空灵"),
        description="超高频轻灵带微混响的奇幻小精灵/宠物精灵音",
    ),
    VoicePreset(
        voice_id="loli_chibi",
        display_name="Q版团子",
        category="loli",
        category_label="萝莉萌系",
        language="zh",
        gender="female",
        speaker_id=44,
        approx_f0_hz=313.0,
        pitch_semitones=2.0,
        default_speed=1.06,
        tags=("萝莉", "Q版", "团子", "萌宠"),
        description="软弹圆润、极高辨识度的 Q 版萌宠团子音",
    ),
    # ── 2. 少女与偶像 (10) ──
    VoicePreset(
        voice_id="zh_female_gentle",
        display_name="温柔女声 · 默认",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=45,
        approx_f0_hz=212.0,
        tags=("少女", "温柔", "默认", "日常"),
        description="自然柔和的中文女声，适合桌宠日常陪伴对话",
    ),
    VoicePreset(
        voice_id="zh_female_clear",
        display_name="清亮女声",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=47,
        approx_f0_hz=241.0,
        tags=("少女", "清亮", "清晰", "助手"),
        description="音色清亮、吐字干净利落的中文少女声线",
    ),
    VoicePreset(
        voice_id="zh_female_bright",
        display_name="元气少女",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=52,
        approx_f0_hz=250.0,
        default_speed=1.04,
        tags=("少女", "元气", "二次元", "活泼"),
        description="活泼明快、富有感染力的二次元元气少女音",
    ),
    VoicePreset(
        voice_id="girl_sweet_idol",
        display_name="甜美偶像",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=48,
        approx_f0_hz=279.0,
        default_speed=1.04,
        tags=("少女", "偶像", "甜美", "舞台"),
        description="清甜明亮的虚拟偶像女声，适合直播打招呼与互动",
    ),
    VoicePreset(
        voice_id="girl_campus",
        display_name="校园学妹",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=49,
        approx_f0_hz=274.0,
        default_speed=1.02,
        tags=("少女", "学妹", "校园", "青春"),
        description="青春洋溢、亲切自然的校园学妹声线",
    ),
    VoicePreset(
        voice_id="girl_catgirl",
        display_name="猫耳萌娘",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=36,
        approx_f0_hz=258.0,
        default_speed=1.05,
        tags=("少女", "猫娘", "兽耳", "灵动"),
        description="高频明澈灵动的猫耳娘二次元角色声线",
    ),
    VoicePreset(
        voice_id="girl_tsundere",
        display_name="傲娇大小姐",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=42,
        approx_f0_hz=253.0,
        default_speed=1.06,
        tags=("少女", "傲娇", "大小姐", "清脆"),
        description="语速干脆、清亮带微俏气场的傲娇大小姐",
    ),
    VoicePreset(
        voice_id="girl_healer",
        display_name="治愈系少女",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=37,
        approx_f0_hz=250.0,
        default_speed=0.94,
        tags=("少女", "治愈", "舒缓", "睡前"),
        description="语速柔缓温暖、令人放松的治愈系女声",
    ),
    VoicePreset(
        voice_id="girl_kuudere",
        display_name="三无冷淡少女",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=12,
        approx_f0_hz=238.0,
        default_speed=0.95,
        tags=("少女", "三无", "高冷", "机娘"),
        description="冷静克制、起伏极小的三无冷淡少女声线",
    ),
    VoicePreset(
        voice_id="girl_shy",
        display_name="害羞内向少女",
        category="girl",
        category_label="少女偶像",
        language="zh",
        gender="female",
        speaker_id=31,
        approx_f0_hz=235.0,
        default_speed=0.92,
        fx="whisper",
        tags=("少女", "害羞", "轻声", "内向"),
        description="带轻微气声与慢节奏的害羞内向少女音",
    ),
    # ── 3. 御姐与熟女 (8) ──
    VoicePreset(
        voice_id="zh_neutral_alto",
        display_name="知性中音",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=13,
        approx_f0_hz=183.0,
        default_speed=0.98,
        tags=("御姐", "知性", "中音", "沉稳"),
        description="沉稳从容的中低频知性女声，适合讲解与播报",
    ),
    VoicePreset(
        voice_id="yujie_queen",
        display_name="冷艳女王",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=57,
        approx_f0_hz=190.0,
        default_speed=0.94,
        tags=("御姐", "女王", "高冷", "霸气"),
        description="低沉冷艳、极具压场气势的女王御姐音",
    ),
    VoicePreset(
        voice_id="yujie_bigsis",
        display_name="温柔大姐姐",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=8,
        approx_f0_hz=200.0,
        default_speed=0.96,
        tags=("御姐", "大姐姐", "温柔", "醇厚"),
        description="温暖包容、音色厚实的知心大姐姐声线",
    ),
    VoicePreset(
        voice_id="yujie_lazy",
        display_name="慵懒御姐",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=25,
        approx_f0_hz=202.0,
        default_speed=0.90,
        tags=("御姐", "慵懒", "磁性", "慢拍"),
        description="慢拍随性、极具松弛感的磁性慵懒御姐",
    ),
    VoicePreset(
        voice_id="yujie_boss",
        display_name="职场女总裁",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=56,
        approx_f0_hz=203.0,
        default_speed=1.02,
        tags=("御姐", "女强人", "干练", "职场"),
        description="利落果断、中低音浑厚的精英女总裁声线",
    ),
    VoicePreset(
        voice_id="yujie_villainess",
        display_name="恶役千金",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=15,
        approx_f0_hz=209.0,
        default_speed=1.00,
        tags=("御姐", "千金", "反派", "华丽"),
        description="锋芒清晰、高贵傲慢的恶役大小姐/贵族女声",
    ),
    VoicePreset(
        voice_id="yujie_ancient",
        display_name="古风仙子",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=9,
        approx_f0_hz=210.0,
        default_speed=0.93,
        tags=("御姐", "古风", "仙子", "典雅"),
        description="温婉悠远、适合仙侠古风角色的典雅女声",
    ),
    VoicePreset(
        voice_id="yujie_yandere",
        display_name="病娇御姐",
        category="yujie",
        category_label="御姐熟女",
        language="zh",
        gender="female",
        speaker_id=33,
        approx_f0_hz=213.0,
        default_speed=0.91,
        fx="whisper",
        tags=("御姐", "病娇", "耳语", "暗黑"),
        description="轻柔贴耳、微带危险气息的病娇御姐声线",
    ),
    # ── 4. 少年与正太 (6) ──
    VoicePreset(
        voice_id="boy_shota",
        display_name="软萌正太",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=98,
        approx_f0_hz=186.0,
        pitch_semitones=2.2,
        default_speed=1.04,
        tags=("正太", "少年", "可爱", "童声"),
        description="清亮活泼的小男孩正太音，适合 Q 版男宠与小少年",
    ),
    VoicePreset(
        voice_id="boy_energetic",
        display_name="热血少年",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=76,
        approx_f0_hz=165.0,
        pitch_semitones=0.6,
        default_speed=1.06,
        tags=("少年", "热血", "阳光", "主角"),
        description="朝气十足、清朗有力的王道动漫热血少年音",
    ),
    VoicePreset(
        voice_id="boy_campus",
        display_name="清爽校草",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=99,
        approx_f0_hz=163.0,
        default_speed=1.00,
        tags=("少年", "清爽", "校园", "青春"),
        description="干净纯粹的青春校园男同学声线",
    ),
    VoicePreset(
        voice_id="boy_prince",
        display_name="温柔小王子",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=87,
        approx_f0_hz=157.0,
        default_speed=0.98,
        tags=("少年", "温柔", "王子", "优雅"),
        description="礼貌温润、细腻柔和的贵公子少年音",
    ),
    VoicePreset(
        voice_id="boy_cool",
        display_name="高冷学长",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=89,
        approx_f0_hz=155.0,
        default_speed=0.95,
        tags=("少年", "高冷", "学长", "冷静"),
        description="清冷克制、语调平稳的高冷系少年学长",
    ),
    VoicePreset(
        voice_id="boy_swordsman",
        display_name="古风少侠",
        category="boy",
        category_label="少年正太",
        language="zh",
        gender="male",
        speaker_id=85,
        approx_f0_hz=151.0,
        default_speed=1.04,
        tags=("少年", "古风", "少侠", "江湖"),
        description="意气风发、干脆爽朗的古风江湖少侠音",
    ),
    # ── 5. 青年与大叔 (8) ──
    VoicePreset(
        voice_id="zh_male_warm",
        display_name="温和男声",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=90,
        approx_f0_hz=140.0,
        tags=("男声", "温和", "暖男", "青年"),
        description="自然温和的中文青年暖男声线",
    ),
    VoicePreset(
        voice_id="zh_male_clear",
        display_name="清朗男声",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=95,
        approx_f0_hz=134.0,
        default_speed=1.02,
        tags=("男声", "清朗", "明快", "青年"),
        description="吐字清晰明快的青年男声",
    ),
    VoicePreset(
        voice_id="zh_male_deep",
        display_name="低沉男声",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=100,
        approx_f0_hz=119.0,
        default_speed=0.98,
        tags=("男声", "低沉", "低音炮", "克隆基底"),
        description="浑厚低沉的中文男声，亦适合低音克隆基底",
    ),
    VoicePreset(
        voice_id="male_scholar",
        display_name="温雅公子",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=78,
        approx_f0_hz=151.0,
        default_speed=0.96,
        tags=("男声", "古风", "公子", "儒雅"),
        description="书卷气浓郁、温润谦和的古风青年公子音",
    ),
    VoicePreset(
        voice_id="male_knight",
        display_name="忠犬骑士",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=61,
        approx_f0_hz=138.0,
        default_speed=1.00,
        tags=("男声", "骑士", "诚恳", "可靠"),
        description="稳重诚恳、让人安心的守护系男声",
    ),
    VoicePreset(
        voice_id="male_ceo",
        display_name="磁性霸总",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=62,
        approx_f0_hz=116.0,
        default_speed=0.94,
        tags=("男声", "霸总", "磁性", "低音炮"),
        description="胸腔共鸣饱满、磁性深沉的霸道总裁低音炮",
    ),
    VoicePreset(
        voice_id="male_uncle",
        display_name="沉稳大叔",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=71,
        approx_f0_hz=113.0,
        default_speed=0.93,
        tags=("男声", "大叔", "成熟", "醇厚"),
        description="厚重醇和、成熟稳重的大叔声线",
    ),
    VoicePreset(
        voice_id="male_villain",
        display_name="低沉魔王",
        category="male",
        category_label="青年大叔",
        language="zh",
        gender="male",
        speaker_id=101,
        approx_f0_hz=92.0,
        pitch_semitones=-1.4,
        default_speed=0.90,
        tags=("男声", "魔王", "反派", "极低音"),
        description="极低沉浑厚、带史诗压迫感的魔王/BOSS 声线",
    ),
    # ── 6. 播音与特色角色 (6) ──
    VoicePreset(
        voice_id="spec_anchor_f",
        display_name="新闻女主播",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="female",
        speaker_id=10,
        approx_f0_hz=216.0,
        default_speed=1.02,
        tags=("播音", "主播", "专业", "标准"),
        description="字正腔圆、端庄大方的专业新闻播音女声",
    ),
    VoicePreset(
        voice_id="spec_anchor_m",
        display_name="播音男主播",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="male",
        speaker_id=63,
        approx_f0_hz=110.0,
        default_speed=0.98,
        tags=("播音", "主播", "浑厚", "官方"),
        description="声音宽厚稳重、适合正式播报的男主播声线",
    ),
    VoicePreset(
        voice_id="spec_narrator",
        display_name="有声书旁白",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="male",
        speaker_id=70,
        approx_f0_hz=124.0,
        default_speed=0.92,
        tags=("旁白", "故事", "有声书", "纪录片"),
        description="娓娓道来、极具叙事沉浸感的有声书旁白",
    ),
    VoicePreset(
        voice_id="spec_cyber_ai",
        display_name="赛博 AI 助手",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="female",
        speaker_id=18,
        approx_f0_hz=232.0,
        default_speed=1.02,
        fx="cyber",
        tags=("AI", "赛博", "机械", "科幻"),
        description="清晰冷静带微科技谐波的赛博朋克/智械 AI 语音",
    ),
    VoicePreset(
        voice_id="spec_radio_retro",
        display_name="复古电台",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="male",
        speaker_id=74,
        approx_f0_hz=128.0,
        default_speed=0.96,
        fx="radio",
        tags=("电台", "复古", "广播", "磁带"),
        description="带模拟广播频响与温暖饱和度的复古深夜电台音",
    ),
    VoicePreset(
        voice_id="spec_ethereal_spirit",
        display_name="空灵星神",
        category="special",
        category_label="播音特色",
        language="zh",
        gender="female",
        speaker_id=26,
        approx_f0_hz=247.0,
        default_speed=0.90,
        fx="ethereal",
        tags=("空灵", "神女", "奇幻", "混响"),
        description="轻盈缥缈带柔和空间混响的神明/星灵声线",
    ),
    # ── 7. 英文与双语 (4) ──
    VoicePreset(
        voice_id="en_female_maple",
        display_name="English · Maple",
        category="en",
        category_label="英文双语",
        language="en",
        gender="female",
        speaker_id=0,
        approx_f0_hz=253.0,
        tags=("English", "US", "Female", "Clear"),
        description="Clear US English female voice (Kokoro af_maple)",
    ),
    VoicePreset(
        voice_id="en_female_sol",
        display_name="English · Sol",
        category="en",
        category_label="英文双语",
        language="en",
        gender="female",
        speaker_id=1,
        approx_f0_hz=219.0,
        tags=("English", "US", "Warm", "Female"),
        description="Warm conversational US English female voice (Kokoro af_sol)",
    ),
    VoicePreset(
        voice_id="en_female_vale",
        display_name="English · Vale",
        category="en",
        category_label="英文双语",
        language="en",
        gender="female",
        speaker_id=2,
        approx_f0_hz=179.0,
        default_speed=0.96,
        tags=("English", "UK", "Calm", "Alto"),
        description="Calm British English alto voice (Kokoro bf_vale)",
    ),
    VoicePreset(
        voice_id="en_cute_anime",
        display_name="English · Anime Cute",
        category="en",
        category_label="英文双语",
        language="en",
        gender="female",
        speaker_id=0,
        approx_f0_hz=284.0,
        pitch_semitones=2.0,
        default_speed=1.05,
        tags=("English", "Anime", "Cute", "Loli"),
        description="Bright high-pitched anime VTuber English voice",
    ),
)

_PRESET_BY_ID: Dict[str, VoicePreset] = {p.voice_id: p for p in KOKORO_V11_PRESETS}


def default_tts_models_root() -> Path:
    return Path(__file__).resolve().parents[2] / "assets" / "models" / "tts"


def list_voice_categories() -> List[Dict[str, Any]]:
    counts: Dict[str, int] = {}
    for p in KOKORO_V11_PRESETS:
        counts[p.category] = counts.get(p.category, 0) + 1
    return [
        {"id": cid, "label": label, "count": counts.get(cid, 0)}
        for cid, label in VOICE_CATEGORIES
    ]


def list_builtin_presets(category: Optional[str] = None) -> List[Dict[str, Any]]:
    cat = (category or "").strip().lower()
    items = (
        [p for p in KOKORO_V11_PRESETS if p.category == cat]
        if cat and cat != "all"
        else list(KOKORO_V11_PRESETS)
    )
    out: List[Dict[str, Any]] = []
    for p in items:
        d = asdict(p)
        d["tags"] = list(p.tags)
        out.append(d)
    return out


def get_voice_preset(voice: Optional[str]) -> Optional[VoicePreset]:
    raw = (voice or "").strip()
    if not raw or raw.lower() == "default":
        return _PRESET_BY_ID["zh_female_gentle"]
    return _PRESET_BY_ID.get(raw)


def resolve_kokoro_speaker_id(voice: Optional[str], num_speakers: int = 103) -> Tuple[int, str]:
    """Resolve preset ID or ``sid:<N>`` into ``(speaker_id, canonical_voice_id)``."""
    raw = (voice or "").strip()
    if not raw or raw.lower() == "default":
        p = _PRESET_BY_ID["zh_female_gentle"]
        return p.speaker_id, p.voice_id
    if raw in _PRESET_BY_ID:
        p = _PRESET_BY_ID[raw]
        return min(p.speaker_id, max(0, num_speakers - 1)), p.voice_id
    low = raw.lower()
    if low.startswith("sid:"):
        sid_str = low[4:].strip()
        if sid_str.isdigit():
            sid = max(0, min(int(sid_str), max(0, num_speakers - 1)))
            return sid, f"sid:{sid}"
    if raw.isdigit():
        sid = max(0, min(int(raw), max(0, num_speakers - 1)))
        return sid, f"sid:{sid}"
    p = _PRESET_BY_ID["zh_female_gentle"]
    return p.speaker_id, p.voice_id


def suggest_base_voice_for_f0(median_f0_hz: float) -> str:
    """Pick the closest pure-neural Kokoro register to a reference speaker's median F0 pitch."""
    if median_f0_hz <= 0.0:
        return "zh_female_gentle"
    if median_f0_hz < 126.0:
        return "zh_male_deep"
    if median_f0_hz < 152.0:
        return "zh_male_warm"
    if median_f0_hz < 176.0:
        return "boy_campus"
    if median_f0_hz < 200.0:
        return "zh_neutral_alto"
    if median_f0_hz < 238.0:
        return "zh_female_gentle"
    if median_f0_hz < 275.0:
        return "zh_female_bright"
    return "girl_sweet_idol"


class LocalNeuralTTSProvider(TTSProvider):
    """Offline neural TTS backed by sherpa-onnx (Kokoro v1.1 FP32 Apache-2.0 / Piper MIT)."""

    _cache_lock = threading.Lock()
    _tts_cache: Dict[str, Any] = {}

    def __init__(
        self,
        *,
        models_root: Optional[Union[str, Path]] = None,
        voice: str = "zh_female_gentle",
        speed: float = 1.0,
        num_threads: int = 4,
        prefer_backend: str = "auto",
    ) -> None:
        self.models_root = Path(models_root) if models_root is not None else default_tts_models_root()
        self.voice = voice
        self.speed = float(np.clip(speed, 0.5, 2.0))
        self.num_threads = max(1, int(num_threads))
        self.prefer_backend = prefer_backend

    def _detect_backend(self) -> Tuple[Optional[str], Optional[Path], str]:
        kokoro_dir = self.models_root / "kokoro-multi-lang-v1_1"
        piper_dir = self.models_root / "vits-piper-zh_CN-xiao_ya-medium"

        kokoro_ok = (
            (kokoro_dir / "model.onnx").is_file()
            and (kokoro_dir / "voices.bin").is_file()
            and (kokoro_dir / "tokens.txt").is_file()
        )
        piper_ok = (
            (piper_dir / "zh_CN-xiao_ya-medium.onnx").is_file()
            and (piper_dir / "tokens.txt").is_file()
        )

        if self.prefer_backend == "piper":
            if piper_ok:
                return "piper_zh", piper_dir, "MIT (Piper VITS zh_CN-xiao_ya)"
            return None, None, "未下载 Piper 中文模型（运行 python scripts/download_models.py --model tts-piper）"

        if kokoro_ok:
            return "kokoro_v1_1", kokoro_dir, "Apache-2.0 (Kokoro-82M v1.1-zh + sherpa-onnx)"
        if piper_ok:
            return "piper_zh", piper_dir, "MIT (Piper VITS zh_CN-xiao_ya + sherpa-onnx)"
        return None, None, "尚未下载本地离线语音模型，请运行: python scripts/download_models.py --model tts"

    def status(self) -> Dict[str, Any]:
        try:
            import sherpa_onnx  # noqa: F401
        except ImportError:
            return {
                "available": False,
                "backend": None,
                "model_dir": str(self.models_root),
                "license": "Apache-2.0 (sherpa-onnx)",
                "reason": "未安装 sherpa-onnx（请运行 pip install sherpa-onnx）",
            }
        backend, model_dir, info = self._detect_backend()
        if backend is None or model_dir is None:
            return {
                "available": False,
                "backend": None,
                "model_dir": str(self.models_root),
                "license": "Apache-2.0",
                "reason": info,
            }
        return {
            "available": True,
            "backend": backend,
            "model_dir": str(model_dir),
            "license": info,
            "num_presets": len(KOKORO_V11_PRESETS) if backend == "kokoro_v1_1" else 1,
            "categories": list_voice_categories(),
            "reason": "",
        }

    def is_available(self) -> bool:
        return bool(self.status()["available"])

    def _get_engine(self) -> Tuple[Any, str, Path, str]:
        try:
            import sherpa_onnx
        except ImportError as exc:
            raise RuntimeError("未安装 sherpa-onnx，无法运行本地神经语音合成") from exc

        backend, model_dir, license_str = self._detect_backend()
        if backend is None or model_dir is None:
            raise RuntimeError(license_str)

        cache_key = f"{backend}:{model_dir.resolve()}:{self.num_threads}"
        with self._cache_lock:
            cached = self._tts_cache.get(cache_key)
            if cached is not None:
                return cached, backend, model_dir, license_str

            if backend == "kokoro_v1_1":
                lexicons = [
                    str(p)
                    for p in (
                        model_dir / "lexicon-us-en.txt",
                        model_dir / "lexicon-zh.txt",
                    )
                    if p.is_file()
                ]
                rule_fsts = [
                    str(p)
                    for p in (
                        model_dir / "phone-zh.fst",
                        model_dir / "date-zh.fst",
                        model_dir / "number-zh.fst",
                    )
                    if p.is_file()
                ]
                kokoro_cfg = sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=str(model_dir / "model.onnx"),
                    voices=str(model_dir / "voices.bin"),
                    tokens=str(model_dir / "tokens.txt"),
                    data_dir=str(model_dir / "espeak-ng-data"),
                    dict_dir=str(model_dir / "dict"),
                    lexicon=",".join(lexicons),
                )
                tts_cfg = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        kokoro=kokoro_cfg,
                        num_threads=self.num_threads,
                        provider="cpu",
                    ),
                    rule_fsts=",".join(rule_fsts),
                    max_num_sentences=1,
                )
            else:
                vits_cfg = sherpa_onnx.OfflineTtsVitsModelConfig(
                    model=str(model_dir / "zh_CN-xiao_ya-medium.onnx"),
                    tokens=str(model_dir / "tokens.txt"),
                    data_dir=str(model_dir / "espeak-ng-data"),
                )
                tts_cfg = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=vits_cfg,
                        num_threads=self.num_threads,
                        provider="cpu",
                    ),
                    max_num_sentences=1,
                )

            if not tts_cfg.validate():
                raise RuntimeError(f"sherpa-onnx TTS 配置校验失败: {model_dir}")
            engine = sherpa_onnx.OfflineTts(tts_cfg)
            self._tts_cache[cache_key] = engine
            log.info(
                f"Initialized local neural TTS backend={backend} sr={engine.sample_rate} "
                f"speakers={engine.num_speakers}"
            )
            return engine, backend, model_dir, license_str

    def synthesize_array(
        self,
        text: str,
        *,
        voice: Optional[str] = None,
        speed: Optional[float] = None,
        apply_preset_shaping: bool = True,
    ) -> Tuple[np.ndarray, int, Dict[str, Any]]:
        """Synthesize text into a float32 mono waveform ``(samples, sample_rate, meta)``."""
        cleaned = str(text or "").strip()
        if not cleaned:
            raise ValueError("请输入要合成的文本内容")

        engine, backend, model_dir, license_str = self._get_engine()
        req_voice = voice or self.voice
        preset = get_voice_preset(req_voice)
        base_speed = float(self.speed if speed is None else speed)
        preset_speed = preset.default_speed if (preset is not None and apply_preset_shaping) else 1.0
        eff_speed = float(np.clip(base_speed * preset_speed, 0.5, 2.0))

        if backend == "kokoro_v1_1":
            sid, canonical_voice = resolve_kokoro_speaker_id(
                req_voice,
                num_speakers=int(engine.num_speakers),
            )
        else:
            sid, canonical_voice = 0, "piper_zh_xiao_ya"

        audio = engine.generate(cleaned, sid=sid, speed=eff_speed)
        samples = np.asarray(audio.samples, dtype=np.float32).reshape(-1)
        sr = int(audio.sample_rate)
        if samples.size == 0 or not np.isfinite(samples).all():
            raise RuntimeError("本地 TTS 合成输出无效（空音频或包含 NaN/Inf）")

        pitch_st = 0.0
        fx_mode = "none"
        if preset is not None and apply_preset_shaping:
            pitch_st = float(preset.pitch_semitones)
            fx_mode = str(preset.fx)
            if abs(pitch_st) >= 0.05 or fx_mode not in ("", "none"):
                samples = shape_voice_waveform(
                    samples,
                    sr,
                    pitch_semitones=pitch_st,
                    fx=fx_mode,
                )

        metrics = extract_audio_metrics(samples, sr)
        meta: Dict[str, Any] = {
            "backend": backend,
            "license": license_str,
            "model_dir": str(model_dir),
            "voice": canonical_voice,
            "display_name": preset.display_name if preset is not None else canonical_voice,
            "category": preset.category if preset is not None else "custom",
            "speaker_id": sid,
            "speed": round(eff_speed, 3),
            "pitch_semitones": round(pitch_st, 2),
            "fx": fx_mode,
            "metrics": metrics,
        }
        return samples, sr, meta

    def synthesize_to_wav(
        self,
        text: str,
        output_path: Union[str, Path],
        *,
        voice: Optional[str] = None,
        speed: Optional[float] = None,
    ) -> Tuple[Path, Dict[str, Any]]:
        samples, sr, meta = self.synthesize_array(text, voice=voice, speed=speed)
        out = save_wav_pcm16(output_path, samples, sr)
        meta["output_path"] = str(out)
        return out, meta

    async def synthesize(
        self,
        text: str,
        output_path: Optional[str] = None,
    ) -> Union[bytes, str]:
        """Async ``TTSProvider`` implementation returning WAV bytes or output path."""
        def _run() -> Union[bytes, str]:
            samples, sr, _meta = self.synthesize_array(text)
            if output_path:
                out = save_wav_pcm16(output_path, samples, sr)
                return str(out)
            peak = float(np.max(np.abs(samples)))
            arr = samples * (0.90 / peak) if peak > 1e-6 else samples
            pcm = np.clip(np.round(arr * 32767.0), -32768, 32767).astype(np.int16)
            buf = io.BytesIO()
            with wave.open(buf, "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(sr)
                wf.writeframes(pcm.tobytes())
            return buf.getvalue()

        return await asyncio.to_thread(_run)
