#!/usr/bin/env python3
"""OpenVoice V2 ONNX zero-shot voice cloning & local voice profile store (MIT, zero PyTorch).

Uses the MIT-licensed OpenVoice V2 speaker encoder (``tone_encoder.onnx``) and
tone color converter (``tone_converter.onnx``) via ONNX Runtime so voice cloning
runs fully offline on CPU or GPU without PyTorch.

Privacy & ethics gate:
* All reference audio stays strictly local — never uploaded.
* Enrolling or blending a cloned voice profile requires explicit
  ``consent_confirmed=True`` confirming lawful authorization of the voice sample.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

import numpy as np
from scipy.signal.windows import hann as _hann_window

from core.logger import get_logger
from llm_bridge.tts.lip_sync import (
    extract_audio_metrics,
    load_wav_mono,
    trim_silence,
)

log = get_logger("tts.voice_clone")

OPENVOICE_SR = 22050
OPENVOICE_N_FFT = 1024
OPENVOICE_HOP = 256
OPENVOICE_WIN = 1024
OPENVOICE_TONE_DIM = 256

_VALID_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_RESERVED_WIN_NAMES = frozenset(
    {
        "CON", "PRN", "AUX", "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


def validate_voice_id(voice_id: str) -> str:
    """Validate voice profile ID against path traversal and Windows reserved names."""
    cleaned = str(voice_id or "").strip()
    if not _VALID_ID_RE.match(cleaned):
        raise ValueError("音色 ID 仅允许 1–64 位 ASCII 字母、数字、连字符 (-) 和下划线 (_)")
    if cleaned.upper() in _RESERVED_WIN_NAMES:
        raise ValueError(f"音色 ID 不能使用系统保留名: {cleaned}")
    return cleaned


def default_openvoice_dir() -> Path:
    """Return the default repository path for OpenVoice V2 ONNX weights."""
    return Path(__file__).resolve().parents[2] / "assets" / "models" / "voice_clone" / "openvoice_v2"


def compute_linear_spectrogram(
    samples: np.ndarray,
    *,
    n_fft: int = OPENVOICE_N_FFT,
    hop_length: int = OPENVOICE_HOP,
    win_length: int = OPENVOICE_WIN,
) -> np.ndarray:
    """Compute PyTorch-matching OpenVoice V2 linear magnitude spectrogram ``[n_fft//2+1, T]``.

    Matches OpenVoice V2 ``mel_processing.spectrogram_torch``:
    * reflect padding of ``(n_fft - hop_length) // 2`` on both ends;
    * periodic Hann window (``sym=False``);
    * uncentered framing, magnitude ``sqrt(re^2 + im^2 + 1e-6)``.
    """
    y = np.asarray(samples, dtype=np.float32).reshape(-1)
    pad = (n_fft - hop_length) // 2
    if y.size <= pad:
        # Repeat-pad ultra-short inputs safely so reflect padding never raises
        y = np.pad(y, (0, pad + n_fft - y.size), mode="edge")
    padded = np.pad(y, (pad, pad), mode="reflect")
    n_frames = 1 + (padded.size - n_fft) // hop_length
    if n_frames <= 0:
        raise ValueError("音频过短，无法提取频谱帧")

    strides = (padded.strides[0] * hop_length, padded.strides[0])
    frames = np.lib.stride_tricks.as_strided(
        padded,
        shape=(n_frames, n_fft),
        strides=strides,
    )
    window = _hann_window(win_length, sym=False).astype(np.float32)
    if win_length < n_fft:
        left = (n_fft - win_length) // 2
        w_full = np.zeros(n_fft, dtype=np.float32)
        w_full[left : left + win_length] = window
        window = w_full

    spec_c = np.fft.rfft(frames * window[None, :], n=n_fft, axis=1)
    mag = np.sqrt(spec_c.real * spec_c.real + spec_c.imag * spec_c.imag + 1e-6)
    # Transpose to [freq_bins=513, frames=T]
    return mag.T.astype(np.float32, copy=False)


def embedding_cosine_similarity(se_a: np.ndarray, se_b: np.ndarray) -> float:
    """Cosine similarity in ``[-1, 1]`` between two speaker embeddings."""
    a = np.asarray(se_a, dtype=np.float64).reshape(-1)
    b = np.asarray(se_b, dtype=np.float64).reshape(-1)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def _normalize_embedding_shape(se: np.ndarray) -> np.ndarray:
    arr = np.asarray(se, dtype=np.float32).reshape(-1)
    if arr.size != OPENVOICE_TONE_DIM:
        raise ValueError(f"说话人嵌入维度异常: 期望 {OPENVOICE_TONE_DIM}, 实际 {arr.size}")
    return arr.reshape(1, OPENVOICE_TONE_DIM, 1)


@dataclass
class OpenVoiceStatus:
    available: bool
    model_dir: str
    encoder_path: str
    converter_path: str
    license: str
    reason: str = ""


class OpenVoiceV2Cloner:
    """Zero-shot tone-color voice cloning using OpenVoice V2 ONNX (MIT)."""

    LICENSE = "MIT (MyShell OpenVoice V2)"

    def __init__(self, model_dir: Optional[Union[str, Path]] = None) -> None:
        self.model_dir = Path(model_dir) if model_dir is not None else default_openvoice_dir()
        self._enc_sess = None
        self._conv_sess = None
        self._cfg: Dict[str, Any] = {
            "sampling_rate": OPENVOICE_SR,
            "filter_length": OPENVOICE_N_FFT,
            "hop_length": OPENVOICE_HOP,
            "win_length": OPENVOICE_WIN,
            "tone_dim": OPENVOICE_TONE_DIM,
        }
        cfg_path = self.model_dir / "openvoice.json"
        if not cfg_path.is_file():
            cfg_path = self.model_dir / "tone_config.json"
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._cfg.update(loaded)
            except Exception as exc:
                log.warning(f"读取 OpenVoice 配置失败，沿用默认参数: {exc}")

    def _resolve_onnx_paths(self) -> Tuple[Path, Path]:
        enc = self.model_dir / "tone_encoder.onnx"
        if not enc.is_file():
            enc = self.model_dir / "tone_extract.onnx"
        conv = self.model_dir / "tone_converter.onnx"
        if not conv.is_file():
            conv = self.model_dir / "tone_color.onnx"
        return enc, conv

    def status(self) -> OpenVoiceStatus:
        enc, conv = self._resolve_onnx_paths()
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return OpenVoiceStatus(
                available=False,
                model_dir=str(self.model_dir),
                encoder_path=str(enc),
                converter_path=str(conv),
                license=self.LICENSE,
                reason="未安装 onnxruntime",
            )
        if not enc.is_file() or not conv.is_file():
            return OpenVoiceStatus(
                available=False,
                model_dir=str(self.model_dir),
                encoder_path=str(enc),
                converter_path=str(conv),
                license=self.LICENSE,
                reason="尚未下载 OpenVoice V2 ONNX 权重，请运行: python scripts/download_models.py --model voice-clone",
            )
        return OpenVoiceStatus(
            available=True,
            model_dir=str(self.model_dir),
            encoder_path=str(enc),
            converter_path=str(conv),
            license=self.LICENSE,
        )

    def is_available(self) -> bool:
        return self.status().available

    def _ensure_sessions(self) -> None:
        if self._enc_sess is not None and self._conv_sess is not None:
            return
        st = self.status()
        if not st.available:
            raise RuntimeError(st.reason)
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        providers = ["CPUExecutionProvider"]
        avail = ort.get_available_providers()
        if "CUDAExecutionProvider" in avail:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self._enc_sess = ort.InferenceSession(st.encoder_path, sess_options=opts, providers=providers)
        self._conv_sess = ort.InferenceSession(st.converter_path, sess_options=opts, providers=providers)
        log.info(f"Loaded OpenVoice V2 ONNX sessions from {self.model_dir} (providers={providers})")

    def extract_embedding_from_samples(
        self,
        samples: np.ndarray,
        sample_rate: int,
    ) -> Tuple[np.ndarray, Dict[str, float]]:
        """Extract a ``[1, 256, 1]`` speaker tone-color embedding from mono audio."""
        self._ensure_sessions()
        sr_target = int(self._cfg.get("sampling_rate", OPENVOICE_SR))
        wav = np.asarray(samples, dtype=np.float32).reshape(-1)
        if int(sample_rate) != sr_target:
            from math import gcd
            from scipy.signal import resample_poly
            g = gcd(int(sample_rate), sr_target)
            wav = resample_poly(wav, sr_target // g, int(sample_rate) // g).astype(np.float32)

        trimmed = trim_silence(wav, sr_target)
        if trimmed.size < int(sr_target * 0.4):
            trimmed = wav
        if trimmed.size < int(sr_target * 0.25):
            raise ValueError("参考音频有效语音过短（需至少 0.5 秒清晰人声，建议 3–15 秒）")

        metrics = extract_audio_metrics(trimmed, sr_target)
        # Split long clips into <=8s segments so memory stays low and embedding averages cleanly
        seg_len = sr_target * 8
        chunks: List[np.ndarray] = []
        if trimmed.size <= seg_len:
            chunks.append(trimmed)
        else:
            step = sr_target * 6
            for start in range(0, trimmed.size, step):
                chunk = trimmed[start : start + seg_len]
                if chunk.size >= int(sr_target * 1.0):
                    chunks.append(chunk)
                if len(chunks) >= 6:
                    break

        inp_name = self._enc_sess.get_inputs()[0].name
        embs: List[np.ndarray] = []
        for chunk in chunks:
            spec = compute_linear_spectrogram(
                chunk,
                n_fft=int(self._cfg.get("filter_length", OPENVOICE_N_FFT)),
                hop_length=int(self._cfg.get("hop_length", OPENVOICE_HOP)),
                win_length=int(self._cfg.get("win_length", OPENVOICE_WIN)),
            )
            # Encoder expects [1, T, 513] (time-first)
            enc_in = spec.T[None, :, :].astype(np.float32, copy=False)
            out = self._enc_sess.run(None, {inp_name: enc_in})[0]
            embs.append(_normalize_embedding_shape(out))

        mean_se = np.mean(np.stack(embs, axis=0), axis=0).astype(np.float32)
        if not np.isfinite(mean_se).all():
            raise RuntimeError("说话人嵌入包含 NaN/Inf，请检查参考音频是否损坏")
        return mean_se, metrics

    def extract_embedding(
        self,
        wav_path: Union[str, Path],
    ) -> Tuple[np.ndarray, Dict[str, float]]:
        """Load a reference WAV file and extract its ``[1, 256, 1]`` tone embedding."""
        sr_target = int(self._cfg.get("sampling_rate", OPENVOICE_SR))
        samples, sr = load_wav_mono(wav_path, target_sr=sr_target)
        return self.extract_embedding_from_samples(samples, sr)

    def convert_voice(
        self,
        source_samples: np.ndarray,
        source_sr: int,
        target_se: np.ndarray,
        *,
        source_se: Optional[np.ndarray] = None,
        tau: float = 0.3,
    ) -> Tuple[np.ndarray, int]:
        """Convert base TTS speech into the target speaker's tone color.

        Args:
            source_samples: Mono float32 waveform from base TTS.
            source_sr: Sample rate of ``source_samples``.
            target_se: Cloned speaker embedding ``[1, 256, 1]`` (or 256-dim flat).
            source_se: Optional pre-extracted source speaker embedding; extracted
                automatically from ``source_samples`` when omitted.
            tau: Conversion strength in ``[0.0, 1.0]`` (OpenVoice V2 default ``0.3``).

        Returns:
            ``(converted_samples_f32, 22050)``.
        """
        self._ensure_sessions()
        sr_target = int(self._cfg.get("sampling_rate", OPENVOICE_SR))
        wav = np.asarray(source_samples, dtype=np.float32).reshape(-1)
        if int(source_sr) != sr_target:
            from math import gcd
            from scipy.signal import resample_poly
            g = gcd(int(source_sr), sr_target)
            wav = resample_poly(wav, sr_target // g, int(source_sr) // g).astype(np.float32)

        if wav.size < int(sr_target * 0.1):
            raise ValueError("待转换语音过短")

        src_se = (
            _normalize_embedding_shape(source_se)
            if source_se is not None
            else self.extract_embedding_from_samples(wav, sr_target)[0]
        )
        tgt_se = _normalize_embedding_shape(target_se)

        spec = compute_linear_spectrogram(
            wav,
            n_fft=int(self._cfg.get("filter_length", OPENVOICE_N_FFT)),
            hop_length=int(self._cfg.get("hop_length", OPENVOICE_HOP)),
            win_length=int(self._cfg.get("win_length", OPENVOICE_WIN)),
        )
        t_frames = int(spec.shape[1])
        spec_in = spec[None, :, :].astype(np.float32, copy=False)  # [1, 513, T]
        lengths_in = np.array([t_frames], dtype=np.int64)
        tau_val = float(np.clip(tau, 0.0, 1.0))

        # Bind inputs dynamically by inspecting ONNX input names & shapes
        feeds: Dict[str, np.ndarray] = {}
        for inp in self._conv_sess.get_inputs():
            name = inp.name
            low = name.lower()
            if "spec" in low or low == "y":
                feeds[name] = spec_in
            elif "len" in low:
                feeds[name] = lengths_in
            elif "src" in low or "source" in low:
                feeds[name] = src_se
            elif "tgt" in low or "target" in low:
                feeds[name] = tgt_se
            elif "tau" in low:
                if len(inp.shape) == 0:
                    feeds[name] = np.array(tau_val, dtype=np.float32)
                else:
                    feeds[name] = np.array([tau_val], dtype=np.float32)
            else:
                raise RuntimeError(f"未识别的 OpenVoice converter ONNX 输入节点: {name}")

        out = self._conv_sess.run(None, feeds)[0]
        converted = np.asarray(out, dtype=np.float32).reshape(-1)
        if converted.size == 0 or not np.isfinite(converted).all():
            raise RuntimeError("OpenVoice V2 音色转换输出无效（空波形或包含 NaN/Inf）")

        # Gentle peak normalization so cloned loudness matches base TTS
        peak = float(np.max(np.abs(converted)))
        if peak > 1e-6:
            converted = converted * min(1.5, 0.88 / peak)
        return np.clip(converted, -1.0, 1.0), sr_target


class VoiceProfileStore:
    """Local filesystem store for user-cloned and blended voice profiles."""

    def __init__(self, root_dir: Union[str, Path]) -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _profile_dir(self, voice_id: str) -> Path:
        vid = validate_voice_id(voice_id)
        d = (self.root_dir / vid).resolve()
        if not str(d).startswith(str(self.root_dir.resolve())):
            raise ValueError(f"非法音色目录路径: {voice_id}")
        return d

    def list_profiles(self) -> List[Dict[str, Any]]:
        profiles: List[Dict[str, Any]] = []
        if not self.root_dir.is_dir():
            return profiles
        for child in sorted(self.root_dir.iterdir()):
            meta_file = child / "profile.json"
            emb_file = child / "embedding.npy"
            if child.is_dir() and meta_file.is_file() and emb_file.is_file():
                try:
                    data = json.loads(meta_file.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and data.get("voice_id"):
                        profiles.append(data)
                except Exception as exc:
                    log.warning(f"跳过损坏的音色档案 {meta_file}: {exc}")
        return profiles

    def get_profile(self, voice_id: str) -> Optional[Dict[str, Any]]:
        d = self._profile_dir(voice_id)
        meta_file = d / "profile.json"
        if not meta_file.is_file():
            return None
        return json.loads(meta_file.read_text(encoding="utf-8"))

    def load_embedding(self, voice_id: str) -> np.ndarray:
        d = self._profile_dir(voice_id)
        emb_file = d / "embedding.npy"
        if not emb_file.is_file():
            raise FileNotFoundError(f"未找到音色档案的声纹嵌入: {voice_id}")
        return _normalize_embedding_shape(np.load(str(emb_file), allow_pickle=False))

    def save_profile(
        self,
        voice_id: str,
        display_name: str,
        embedding: np.ndarray,
        *,
        consent_confirmed: bool,
        base_voice: str = "zh_female_gentle",
        tau: float = 0.3,
        acoustic_stats: Optional[Dict[str, float]] = None,
        source_kind: str = "cloned_reference",
        extra: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if not consent_confirmed:
            raise PermissionError(
                "必须显式确认已获得参考音频的合法授权（consent_confirmed=True）才能创建克隆音色"
            )
        vid = validate_voice_id(voice_id)
        se = _normalize_embedding_shape(embedding)
        d = self._profile_dir(vid)
        d.mkdir(parents=True, exist_ok=True)

        emb_tmp = d / "embedding.tmp.npy"
        np.save(str(emb_tmp), se)
        emb_tmp.replace(d / "embedding.npy")
        emb_sha = hashlib.sha256((d / "embedding.npy").read_bytes()).hexdigest()

        meta: Dict[str, Any] = {
            "voice_id": vid,
            "display_name": (display_name or vid).strip()[:64],
            "source_kind": source_kind,
            "engine": "openvoice_v2_onnx",
            "license": OpenVoiceV2Cloner.LICENSE,
            "consent_confirmed": True,
            "base_voice": base_voice,
            "tau": round(float(np.clip(tau, 0.0, 1.0)), 3),
            "embedding_dim": OPENVOICE_TONE_DIM,
            "embedding_sha256": emb_sha,
            "acoustic_stats": acoustic_stats or {},
            "created_at": int(time.time()),
        }
        if extra:
            meta.update(extra)

        meta_tmp = d / "profile.json.tmp"
        meta_tmp.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        meta_tmp.replace(d / "profile.json")
        return meta

    def enroll_from_wav(
        self,
        cloner: OpenVoiceV2Cloner,
        voice_id: str,
        display_name: str,
        reference_wav: Union[str, Path],
        *,
        consent_confirmed: bool,
        base_voice: str = "zh_female_gentle",
        tau: float = 0.3,
    ) -> Dict[str, Any]:
        """Extract speaker embedding from a local reference WAV and persist profile."""
        if not consent_confirmed:
            raise PermissionError(
                "必须显式确认已获得参考音频的合法授权（consent_confirmed=True）才能克隆音色"
            )
        ref = Path(reference_wav).resolve()
        if not ref.is_file():
            raise FileNotFoundError(f"参考音频文件不存在: {ref}")
        se, stats = cloner.extract_embedding(ref)
        return self.save_profile(
            voice_id=voice_id,
            display_name=display_name,
            embedding=se,
            consent_confirmed=True,
            base_voice=base_voice,
            tau=tau,
            acoustic_stats=stats,
            source_kind="cloned_reference",
            extra={"reference_filename": ref.name},
        )

    def blend_profiles(
        self,
        new_voice_id: str,
        display_name: str,
        voice_id_a: str,
        voice_id_b: str,
        *,
        alpha: float = 0.5,
        consent_confirmed: bool,
        base_voice: str = "zh_female_gentle",
        tau: float = 0.3,
    ) -> Dict[str, Any]:
        """Blend two existing cloned voice embeddings into a new custom voice."""
        if not consent_confirmed:
            raise PermissionError("混合音色同样需要确认合法授权（consent_confirmed=True）")
        a = float(np.clip(alpha, 0.0, 1.0))
        se_a = self.load_embedding(voice_id_a)
        se_b = self.load_embedding(voice_id_b)
        blended = (a * se_a + (1.0 - a) * se_b).astype(np.float32)
        return self.save_profile(
            voice_id=new_voice_id,
            display_name=display_name,
            embedding=blended,
            consent_confirmed=True,
            base_voice=base_voice,
            tau=tau,
            source_kind="blended_voices",
            extra={
                "blend_sources": [validate_voice_id(voice_id_a), validate_voice_id(voice_id_b)],
                "blend_alpha": round(a, 3),
            },
        )

    def delete_profile(self, voice_id: str) -> bool:
        import shutil
        d = self._profile_dir(voice_id)
        if not d.is_dir():
            return False
        shutil.rmtree(d)
        return True
