#!/usr/bin/env python3
"""Unit and real-model integration tests for local neural TTS, OpenVoice V2 cloning, and lip-sync."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from llm_bridge.tts.lip_sync import (
    estimate_median_f0_hz,
    extract_audio_metrics,
    extract_lip_sync_timeline,
    load_wav_mono,
    save_wav_pcm16,
    trim_silence,
)
from llm_bridge.tts.local_tts import (
    KOKORO_V11_PRESETS,
    LocalNeuralTTSProvider,
    resolve_kokoro_speaker_id,
    suggest_base_voice_for_f0,
)
from llm_bridge.tts.voice_clone import (
    OPENVOICE_TONE_DIM,
    OpenVoiceV2Cloner,
    VoiceProfileStore,
    compute_linear_spectrogram,
    embedding_cosine_similarity,
    validate_voice_id,
)
from llm_bridge.tts.voice_studio import VoiceStudioService

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_harmonic_wave(f0_hz: float, sr: int = 24000, dur: float = 1.2) -> np.ndarray:
    t = np.arange(int(sr * dur), dtype=np.float32) / float(sr)
    sig = (
        0.55 * np.sin(2.0 * np.pi * f0_hz * t)
        + 0.25 * np.sin(2.0 * np.pi * 2.0 * f0_hz * t)
        + 0.12 * np.sin(2.0 * np.pi * 3.0 * f0_hz * t)
    )
    return (sig * 0.7).astype(np.float32)


def test_wav_roundtrip_resample_and_metrics(tmp_path: Path) -> None:
    wav_in = _make_harmonic_wave(140.0, sr=24000, dur=1.0)
    out = tmp_path / "tone140.wav"
    save_wav_pcm16(out, wav_in, 24000)

    loaded, sr = load_wav_mono(out, target_sr=22050)
    assert sr == 22050
    assert abs(loaded.size - 22050) <= 4
    m = extract_audio_metrics(loaded, sr)
    assert 0.98 <= m["duration_sec"] <= 1.02
    assert -12.0 <= m["rms_dbfs"] <= -1.0
    assert m["clipped_samples"] == 0
    assert abs(m["median_f0_hz"] - 140.0) <= 5.0

    wav_hi = _make_harmonic_wave(260.0, sr=24000, dur=1.0)
    assert abs(estimate_median_f0_hz(wav_hi, 24000) - 260.0) <= 6.0


def test_save_wav_rejects_empty_and_nan(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        save_wav_pcm16(tmp_path / "empty.wav", np.array([], dtype=np.float32), 24000)
    bad = np.array([0.0, np.nan, 0.1], dtype=np.float32)
    with pytest.raises(ValueError):
        save_wav_pcm16(tmp_path / "nan.wav", bad, 24000)


def test_trim_silence_preserves_active_region() -> None:
    sr = 16000
    lead = np.zeros(sr // 2, dtype=np.float32)
    body = _make_harmonic_wave(200.0, sr=sr, dur=0.5)
    tail = np.zeros(sr // 2, dtype=np.float32)
    trimmed = trim_silence(np.concatenate([lead, body, tail]), sr)
    assert 0.45 * sr <= trimmed.size <= 0.85 * sr


def test_lip_sync_timeline_tracks_rms_and_formant_vowels() -> None:
    sr = 24000
    t = np.arange(sr // 2, dtype=np.float32) / float(sr)

    def _vowel(f1: float, f2: float) -> np.ndarray:
        return (0.55 * np.sin(2 * np.pi * f1 * t) + 0.55 * np.sin(2 * np.pi * f2 * t)).astype(np.float32)

    seg_a = _vowel(730.0, 1350.0)
    seg_sil = np.zeros(sr // 3, dtype=np.float32)
    seg_i = _vowel(300.0, 2400.0)
    seg_u = _vowel(350.0, 850.0)
    seg_e = _vowel(520.0, 2100.0)
    seg_o = _vowel(520.0, 900.0)
    full = np.concatenate([seg_a, seg_sil, seg_i, seg_u, seg_e, seg_o])

    tl = extract_lip_sync_timeline(full, sr, fps=30)
    assert tl["fps"] == 30
    frames = tl["frames"]
    # 0.5s=15f (A), 0.33s=10f (sil), 15f (I), 15f (U), 15f (E), 15f (O)
    assert frames[8]["mouth_open"] > 0.5 and frames[8]["viseme"] == 0
    assert frames[21]["mouth_open"] < 0.25
    assert frames[32]["mouth_open"] > 0.5 and frames[32]["viseme"] == 1
    assert frames[47]["mouth_open"] > 0.5 and frames[47]["viseme"] == 2
    assert frames[62]["mouth_open"] > 0.5 and frames[62]["viseme"] == 3
    assert frames[77]["mouth_open"] > 0.5 and frames[77]["viseme"] == 4


def test_validate_voice_id_blocks_traversal_and_reserved() -> None:
    for bad in ("", "../escape", "a/b", "a\\b", "CON", "nul", "COM1", "中文", "a b", "x" * 65):
        with pytest.raises(ValueError):
            validate_voice_id(bad)
    assert validate_voice_id("nova_voice-01") == "nova_voice-01"


def test_linear_spectrogram_shape_and_short_input_safety() -> None:
    wav = _make_harmonic_wave(180.0, sr=22050, dur=0.5)
    spec = compute_linear_spectrogram(wav)
    assert spec.shape[0] == 513
    assert spec.shape[1] >= 40
    assert np.isfinite(spec).all()

    tiny = np.zeros(64, dtype=np.float32)
    spec_tiny = compute_linear_spectrogram(tiny)
    assert spec_tiny.shape[0] == 513
    assert spec_tiny.shape[1] >= 1


def test_voice_profile_store_consent_gate_crud_and_blend(tmp_path: Path) -> None:
    store = VoiceProfileStore(tmp_path / "voices")
    emb_a = np.ones((1, OPENVOICE_TONE_DIM, 1), dtype=np.float32)
    emb_b = -np.ones((1, OPENVOICE_TONE_DIM, 1), dtype=np.float32)

    # Fail-closed without explicit consent
    with pytest.raises(PermissionError):
        store.save_profile("char_a", "角色A", emb_a, consent_confirmed=False)

    meta_a = store.save_profile("char_a", "角色A", emb_a, consent_confirmed=True)
    meta_b = store.save_profile("char_b", "角色B", emb_b, consent_confirmed=True)
    assert meta_a["consent_confirmed"] is True
    assert meta_b["embedding_dim"] == OPENVOICE_TONE_DIM
    assert len(store.list_profiles()) == 2

    with pytest.raises(PermissionError):
        store.blend_profiles("char_mix", "混合", "char_a", "char_b", alpha=0.7, consent_confirmed=False)

    mix_meta = store.blend_profiles("char_mix", "混合", "char_a", "char_b", alpha=0.75, consent_confirmed=True)
    assert mix_meta["source_kind"] == "blended_voices"
    mix_emb = store.load_embedding("char_mix")
    assert np.allclose(mix_emb, 0.5, atol=1e-5)

    assert store.delete_profile("char_mix") is True
    assert store.delete_profile("char_mix") is False
    assert len(store.list_profiles()) == 2


def test_kokoro_50_voice_catalog_integrity_and_compatibility() -> None:
    from llm_bridge.tts.local_tts import VOICE_CATEGORIES, list_builtin_presets, list_voice_categories

    assert len(KOKORO_V11_PRESETS) == 50
    ids = [p.voice_id for p in KOKORO_V11_PRESETS]
    assert len(set(ids)) == 50

    # All 10 original legacy preset IDs must remain valid
    for legacy in (
        "zh_female_gentle", "zh_female_clear", "zh_female_bright", "zh_neutral_alto",
        "zh_male_warm", "zh_male_clear", "zh_male_deep",
        "en_female_maple", "en_female_sol", "en_female_vale",
    ):
        assert legacy in ids

    # Every Chinese preset must use a unique real Kokoro speaker_id (46/46 unique!)
    zh_sids = [p.speaker_id for p in KOKORO_V11_PRESETS if p.language == "zh"]
    assert len(zh_sids) == 46
    assert len(set(zh_sids)) == 46

    cats = list_voice_categories()
    assert len(cats) == len(VOICE_CATEGORIES) == 7
    assert sum(c["count"] for c in cats) == 50
    assert len(list_builtin_presets("loli")) == 8
    assert len(list_builtin_presets("girl")) == 10
    assert len(list_builtin_presets("yujie")) == 8
    assert len(list_builtin_presets("boy")) == 6
    assert len(list_builtin_presets("male")) == 8
    assert len(list_builtin_presets("special")) == 6
    assert len(list_builtin_presets("en")) == 4

    sid_def, name_def = resolve_kokoro_speaker_id("default")
    assert name_def == "zh_female_gentle" and sid_def == 45
    assert resolve_kokoro_speaker_id("loli_soft") == (41, "loli_soft")
    assert resolve_kokoro_speaker_id("sid:90") == (90, "sid:90")
    assert resolve_kokoro_speaker_id("sid:999", num_speakers=103) == (102, "sid:102")
    assert suggest_base_voice_for_f0(120.0) == "zh_male_deep"
    assert suggest_base_voice_for_f0(145.0) == "zh_male_warm"
    assert suggest_base_voice_for_f0(225.0) == "zh_female_gentle"

    # Verify exact 1:1 parity with Rust native/studio/src/voice_presets.rs
    import re
    rust_src = (REPO_ROOT / "native" / "studio" / "src" / "voice_presets.rs").read_text(encoding="utf-8")
    rust_ids = re.findall(r'BuiltinVoicePreset\s*\{\s*id:\s*"([^"]+)"', rust_src)
    assert rust_ids == ids, f"Rust/Python 50-voice catalog mismatch: {len(rust_ids)} vs {len(ids)}"


def test_voice_fx_pitch_shift_and_character_effects() -> None:
    from llm_bridge.tts.voice_fx import apply_voice_fx, shift_pitch_and_formant

    sr = 24000
    base = _make_harmonic_wave(200.0, sr=sr, dur=1.0)
    up = shift_pitch_and_formant(base, sr, +2.0)
    dn = shift_pitch_and_formant(base, sr, -2.0)

    assert np.isfinite(up).all() and np.isfinite(dn).all()
    assert abs(up.size - base.size) / float(base.size) <= 0.08
    assert abs(dn.size - base.size) / float(base.size) <= 0.08
    f0_up = estimate_median_f0_hz(up, sr)
    f0_dn = estimate_median_f0_hz(dn, sr)
    assert 215.0 <= f0_up <= 236.0, f"expected ~224.5Hz, got {f0_up}"
    assert 168.0 <= f0_dn <= 188.0, f"expected ~178.2Hz, got {f0_dn}"

    for fx in ("whisper", "cyber", "radio", "ethereal"):
        out = apply_voice_fx(base, sr, fx)
        assert np.isfinite(out).all()
        assert float(np.max(np.abs(out))) <= 0.99
        assert float(np.sqrt(np.mean(out * out))) > 0.05
        assert not np.allclose(out[: min(out.size, base.size)], base[: min(out.size, base.size)])


def test_real_archetype_pitch_separation_loli_to_villain() -> None:
    tts = LocalNeuralTTSProvider()
    if not tts.is_available():
        pytest.skip("Local Kokoro model not installed")
    text = "你好呀，欢迎来到工作台。"
    f0s = {}
    for vid in ("loli_soft", "yujie_queen", "boy_shota", "male_villain"):
        wav, sr, meta = tts.synthesize_array(text, voice=vid)
        assert wav.size > sr // 2 and np.isfinite(wav).all()
        assert meta["metrics"]["clipped_samples"] == 0
        f0s[vid] = meta["metrics"]["median_f0_hz"]
    assert f0s["loli_soft"] > 270.0, f"loli_soft should be high-pitched, got {f0s}"
    assert f0s["loli_soft"] > f0s["yujie_queen"] + 45.0, f"loli > yujie expected: {f0s}"
    assert f0s["yujie_queen"] > f0s["male_villain"] + 50.0, f"yujie > villain expected: {f0s}"
    assert f0s["boy_shota"] > f0s["male_villain"] + 45.0, f"shota > villain expected: {f0s}"


def test_real_neural_tts_and_zero_shot_voice_cloning_end_to_end(tmp_path: Path) -> None:
    """Real neural TTS + OpenVoice V2 cloning end-to-end verification (runs when weights exist)."""
    svc = VoiceStudioService(voices_dir=tmp_path / "voices")
    st = svc.status()
    if not (st["tts"]["available"] and st["voice_clone"]["available"]):
        pytest.skip("Local Kokoro/OpenVoice ONNX models not installed in assets/models/")

    # 1. Synthesize real Chinese female & male reference speech with Kokoro v1.1 (Apache-2.0)
    ref_male_wav = tmp_path / "ref_male.wav"
    res_male = svc.synthesize(
        text="大家好，欢迎来到皮格马利翁工作台，这是一段用于声纹提取的本地中文男声参考语音。",
        output_wav=ref_male_wav,
        voice="zh_male_deep",
    )
    assert res_male["ok"] is True
    assert ref_male_wav.is_file()
    assert res_male["metrics"]["duration_sec"] >= 1.5
    assert res_male["metrics"]["clipped_samples"] == 0
    assert -35.0 <= res_male["metrics"]["rms_dbfs"] <= -3.0

    ref_female_wav = tmp_path / "ref_female.wav"
    res_female = svc.synthesize(
        text="你好呀，今天天气真不错，希望我们一起创作出活灵活现的二次元角色。",
        output_wav=ref_female_wav,
        voice="zh_female_bright",
    )
    assert res_female["metrics"]["median_f0_hz"] > res_male["metrics"]["median_f0_hz"] + 40.0

    # 2. Enroll zero-shot cloned voice from ref_male_wav (requires consent)
    with pytest.raises(PermissionError):
        svc.clone_voice(
            voice_id="cloned_male",
            display_name="克隆低沉男声",
            reference_wav=ref_male_wav,
            consent_confirmed=False,
        )

    enrolled = svc.clone_voice(
        voice_id="cloned_male",
        display_name="克隆低沉男声",
        reference_wav=ref_male_wav,
        consent_confirmed=True,
        base_voice="zh_female_gentle",  # intentionally cross-gender base to test tone color transfer!
        tau=0.35,
    )
    assert enrolled["ok"] is True
    assert enrolled["profile"]["voice_id"] == "cloned_male"

    # 3. Synthesize new sentence using cloned voice & verify cosine similarity gain + lip-sync JSON
    out_cloned = tmp_path / "out_cloned.wav"
    out_lipsync = tmp_path / "out_lipsync.json"
    syn = svc.synthesize(
        text="现在正在测试零样本声音克隆与实时口型同步。",
        output_wav=out_cloned,
        voice="clone:cloned_male",
        lip_sync_out=out_lipsync,
    )
    assert syn["ok"] is True
    assert syn["mode"] == "voice_clone"
    assert out_cloned.is_file() and out_lipsync.is_file()
    assert syn["metrics"]["duration_sec"] >= 1.0
    assert syn["metrics"]["clipped_samples"] == 0

    src_cos = syn["clone"]["source_to_target_cosine"]
    cln_cos = syn["clone"]["cloned_to_target_cosine"]
    assert cln_cos > src_cos + 0.10, f"expected tone similarity gain: src={src_cos} cloned={cln_cos}"

    ls_data = json.loads(out_lipsync.read_text(encoding="utf-8"))
    assert ls_data["fps"] == 30
    assert ls_data["frame_count"] >= 30
    active_frames = [f for f in ls_data["frames"] if f["mouth_open"] > 0.2]
    assert len(active_frames) >= 10
    distinct_visemes = {f["viseme"] for f in active_frames}
    assert len(distinct_visemes) >= 2

    # 4. Verify CLI subprocess bridge (status + fail-closed clone without flag)
    cli = REPO_ROOT / "scripts" / "studio_voice.py"
    cp_st = subprocess.run(
        [sys.executable, str(cli), "--voices-dir", str(tmp_path / "voices"), "status"],
        capture_output=True,
        text=True,
        check=True,
    )
    st_json = json.loads(cp_st.stdout)
    assert st_json["ok"] is True and st_json["cloned_count"] == 1

    cp_deny = subprocess.run(
        [
            sys.executable,
            str(cli),
            "--voices-dir",
            str(tmp_path / "voices"),
            "clone",
            "--voice-id",
            "blocked_id",
            "--ref-audio",
            str(ref_male_wav),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert cp_deny.returncode != 0
    deny_json = json.loads(cp_deny.stdout)
    assert deny_json["ok"] is False
