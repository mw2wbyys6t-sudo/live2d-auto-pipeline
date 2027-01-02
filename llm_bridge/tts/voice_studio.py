#!/usr/bin/env python3
"""Unified Local Voice Synthesis, Zero-Shot Voice Cloning, and Audio Lip-Sync Service.

Combines:
* ``LocalNeuralTTSProvider`` (Kokoro-82M v1.1 FP32 Apache-2.0 / Piper MIT via sherpa-onnx)
* ``OpenVoiceV2Cloner`` + ``VoiceProfileStore`` (OpenVoice V2 ONNX MIT via onnxruntime)
* ``extract_lip_sync_timeline`` (30fps RMS mouth openness + AEIOU formant visemes)

All inference runs 100% locally without PyTorch or external cloud APIs.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from core.logger import get_logger
from llm_bridge.tts.lip_sync import (
    extract_audio_metrics,
    extract_lip_sync_timeline,
    save_wav_pcm16,
)
from llm_bridge.tts.local_tts import (
    LocalNeuralTTSProvider,
    get_voice_preset,
    list_builtin_presets,
    suggest_base_voice_for_f0,
)
from llm_bridge.tts.voice_clone import (
    OpenVoiceV2Cloner,
    VoiceProfileStore,
    embedding_cosine_similarity,
    validate_voice_id,
)

log = get_logger("tts.voice_studio")


def default_voices_dir() -> Path:
    import os

    data_dir = os.environ.get("LIVE2D_DATA_DIR")
    if data_dir:
        return Path(data_dir) / "workspace" / "voices"
    from core.app_paths import data_root

    return data_root() / "workspace" / "voices"


class VoiceStudioService:
    """High-level facade for local TTS synthesis, zero-shot voice cloning, and lip-sync."""

    def __init__(
        self,
        *,
        voices_dir: Optional[Union[str, Path]] = None,
        tts_models_root: Optional[Union[str, Path]] = None,
        openvoice_dir: Optional[Union[str, Path]] = None,
    ) -> None:
        self.voices_dir = Path(voices_dir) if voices_dir is not None else default_voices_dir()
        self.tts = LocalNeuralTTSProvider(models_root=tts_models_root)
        self.cloner = OpenVoiceV2Cloner(model_dir=openvoice_dir)
        self.store = VoiceProfileStore(self.voices_dir)

    def status(self) -> Dict[str, Any]:
        from . import system_voice
        tts_st = self.tts.status()
        clone_st = self.cloner.status()
        profiles = self.store.list_profiles()
        return {
            "ok": True,
            "local_only": True,
            "tts": tts_st,
            "system_tts_available": system_voice.available(),
            "voice_clone": {
                "available": clone_st.available,
                "model_dir": clone_st.model_dir,
                "encoder_path": clone_st.encoder_path,
                "converter_path": clone_st.converter_path,
                "license": clone_st.license,
                "reason": clone_st.reason,
            },
            "voices_dir": str(self.voices_dir),
            "builtin_count": len(list_builtin_presets()),
            "cloned_count": len(profiles),
        }

    def list_voices(self, category: Optional[str] = None) -> Dict[str, Any]:
        from llm_bridge.tts.local_tts import list_voice_categories

        return {
            "ok": True,
            "categories": list_voice_categories(),
            "builtin": list_builtin_presets(category=category),
            "cloned": self.store.list_profiles(),
        }

    def clone_voice(
        self,
        *,
        voice_id: str,
        display_name: str,
        reference_wav: Union[str, Path],
        consent_confirmed: bool,
        base_voice: Optional[str] = None,
        tau: float = 0.3,
    ) -> Dict[str, Any]:
        """Enroll a zero-shot cloned voice from a local reference WAV file."""
        if not consent_confirmed:
            raise PermissionError(
                "必须勾选并确认参考音频合法授权（--consent-confirmed）才能克隆音色"
            )
        vid = validate_voice_id(voice_id)
        t0 = time.perf_counter()
        se, stats = self.cloner.extract_embedding(reference_wav)
        chosen_base = (base_voice or "").strip()
        if not chosen_base or chosen_base == "auto":
            chosen_base = suggest_base_voice_for_f0(float(stats.get("median_f0_hz", 0.0)))
        profile = self.store.save_profile(
            voice_id=vid,
            display_name=display_name or vid,
            embedding=se,
            consent_confirmed=True,
            base_voice=chosen_base,
            tau=tau,
            acoustic_stats=stats,
            source_kind="cloned_reference",
            extra={"reference_filename": Path(reference_wav).name},
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        log.info(
            f"Cloned voice profile id={vid} base={chosen_base} "
            f"ref_f0={stats.get('median_f0_hz', 0.0)}Hz in {elapsed_ms}ms"
        )
        return {
            "ok": True,
            "elapsed_ms": elapsed_ms,
            "profile": profile,
        }

    def blend_voices(
        self,
        *,
        voice_id: str,
        display_name: str,
        source_a: str,
        source_b: str,
        alpha: float = 0.5,
        consent_confirmed: bool,
        base_voice: Optional[str] = None,
        tau: float = 0.3,
    ) -> Dict[str, Any]:
        """Blend two cloned voice embeddings into a new custom voice."""
        prof_a = self.store.get_profile(source_a)
        chosen_base = (base_voice or "").strip()
        if not chosen_base or chosen_base == "auto":
            chosen_base = (
                str(prof_a.get("base_voice", "zh_female_gentle"))
                if isinstance(prof_a, dict)
                else "zh_female_gentle"
            )
        profile = self.store.blend_profiles(
            new_voice_id=voice_id,
            display_name=display_name or voice_id,
            voice_id_a=source_a,
            voice_id_b=source_b,
            alpha=alpha,
            consent_confirmed=consent_confirmed,
            base_voice=chosen_base,
            tau=tau,
        )
        return {"ok": True, "profile": profile}

    def delete_voice(self, voice_id: str) -> Dict[str, Any]:
        removed = self.store.delete_profile(voice_id)
        return {"ok": True, "voice_id": validate_voice_id(voice_id), "deleted": removed}

    def synthesize(
        self,
        *,
        text: str,
        output_wav: Union[str, Path],
        voice: str = "zh_female_gentle",
        speed: float = 1.0,
        tau: Optional[float] = None,
        base_voice_override: Optional[str] = None,
        lip_sync_out: Optional[Union[str, Path]] = None,
        lip_sync_fps: int = 30,
        measure_similarity: bool = True,
    ) -> Dict[str, Any]:
        """Synthesize speech with a built-in preset or cloned voice (``clone:<id>`` or profile ID).

        Writes a 16-bit PCM WAV file and optionally a 30fps AEIOU lip-sync JSON file.
        """
        t0 = time.perf_counter()
        raw_voice = (voice or "zh_female_gentle").strip()
        cloned_profile: Optional[Dict[str, Any]] = None
        cloned_id: Optional[str] = None

        if raw_voice.startswith("clone:"):
            cloned_id = validate_voice_id(raw_voice[6:])
            cloned_profile = self.store.get_profile(cloned_id)
            if cloned_profile is None:
                raise FileNotFoundError(f"未找到已克隆音色: {cloned_id}")
        else:
            # Also accept bare cloned voice_id if it exists in store
            try:
                cand = validate_voice_id(raw_voice)
                prof = self.store.get_profile(cand)
                if prof is not None:
                    cloned_id = cand
                    cloned_profile = prof
            except ValueError:
                pass

        if cloned_profile is not None and cloned_id is not None:
            base_v = (base_voice_override or "").strip() or str(
                cloned_profile.get("base_voice", "zh_female_gentle")
            )
            use_tau = float(cloned_profile.get("tau", 0.3) if tau is None else tau)
            base_samples, base_sr, base_meta = self.tts.synthesize_array(
                text,
                voice=base_v,
                speed=speed,
                apply_preset_shaping=False,
            )
            target_se = self.store.load_embedding(cloned_id)
            source_se, _ = self.cloner.extract_embedding_from_samples(base_samples, base_sr)
            final_samples, final_sr = self.cloner.convert_voice(
                base_samples,
                base_sr,
                target_se,
                source_se=source_se,
                tau=use_tau,
            )
            mode = "voice_clone"
            clone_info: Dict[str, Any] = {
                "cloned_voice_id": cloned_id,
                "display_name": cloned_profile.get("display_name", cloned_id),
                "base_voice": base_meta["voice"],
                "tau": round(use_tau, 3),
                "license": OpenVoiceV2Cloner.LICENSE,
            }
            if measure_similarity:
                conv_se, _ = self.cloner.extract_embedding_from_samples(final_samples, final_sr)
                clone_info["source_to_target_cosine"] = round(
                    embedding_cosine_similarity(source_se, target_se), 4
                )
                clone_info["cloned_to_target_cosine"] = round(
                    embedding_cosine_similarity(conv_se, target_se), 4
                )
        else:
            from . import system_voice
            preset = get_voice_preset(raw_voice)
            if preset and not self.tts.is_available() and system_voice.available():
                final_samples, final_sr, base_meta = system_voice.synthesize(text, preset, speed)
                mode = "system_tts"
            else:
                final_samples, final_sr, base_meta = self.tts.synthesize_array(
                    text,
                    voice=raw_voice,
                    speed=speed,
                )
                mode = "local_neural_tts"
            clone_info = {}

        out_path = save_wav_pcm16(output_wav, final_samples, final_sr)
        metrics = extract_audio_metrics(final_samples, final_sr)
        lip_sync = extract_lip_sync_timeline(final_samples, final_sr, fps=lip_sync_fps)

        lip_sync_path_str = ""
        if lip_sync_out is not None:
            ls_dest = Path(lip_sync_out)
            ls_dest.parent.mkdir(parents=True, exist_ok=True)
            ls_tmp = ls_dest.with_suffix(ls_dest.suffix + ".tmp")
            ls_tmp.write_text(json.dumps(lip_sync, ensure_ascii=False), encoding="utf-8")
            ls_tmp.replace(ls_dest)
            lip_sync_path_str = str(ls_dest)

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        result: Dict[str, Any] = {
            "ok": True,
            "mode": mode,
            "voice": raw_voice,
            "output_wav": str(out_path),
            "lip_sync_json": lip_sync_path_str,
            "elapsed_ms": elapsed_ms,
            "tts_backend": base_meta["backend"],
            "tts_license": base_meta["license"],
            "metrics": metrics,
            "lip_sync_summary": {
                "fps": lip_sync["fps"],
                "duration_sec": lip_sync["duration_sec"],
                "frame_count": lip_sync["frame_count"],
            },
        }
        if clone_info:
            result["clone"] = clone_info
        return result
