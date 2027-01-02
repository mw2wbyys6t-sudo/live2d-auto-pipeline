#!/usr/bin/env python3
"""Audio I/O utilities, acoustic verification metrics, and real-audio RMS/AEIOU lip-sync."""
from __future__ import annotations

import math
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly


def load_wav_mono(
    path: Union[str, Path],
    target_sr: Optional[int] = None,
) -> Tuple[np.ndarray, int]:
    """Load a WAV file as float32 mono in ``[-1.0, 1.0]`` with optional resampling.

    Supports standard 8/16/24/32-bit PCM and 32-bit float WAV files without
    requiring ``ffmpeg`` or ``librosa``.
    """
    src = Path(path)
    if not src.is_file():
        raise FileNotFoundError(f"音频文件不存在: {src}")

    try:
        sr, data = wavfile.read(str(src))
        if data.dtype == np.uint8:
            samples = (data.astype(np.float32) - 128.0) / 128.0
        elif data.dtype == np.int16:
            samples = data.astype(np.float32) / 32768.0
        elif data.dtype == np.int32:
            samples = data.astype(np.float32) / 2147483648.0
        elif data.dtype in (np.float32, np.float64):
            samples = data.astype(np.float32)
        else:
            raise ValueError(f"不支持的 WAV 采样位宽: {data.dtype}")
    except ValueError:
        # 24-bit PCM fallback via stdlib wave
        with wave.open(str(src), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            sw = wf.getsampwidth()
            raw = wf.readframes(wf.getnframes())
        if sw == 3:
            b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
            vals = (
                b[:, 0].astype(np.int32)
                | (b[:, 1].astype(np.int32) << 8)
                | (b[:, 2].astype(np.int32) << 16)
            )
            vals = np.where(vals >= 0x800000, vals - 0x1000000, vals)
            samples = vals.astype(np.float32) / 8388608.0
            if n_ch > 1:
                samples = samples.reshape(-1, n_ch)
        else:
            raise

    if samples.ndim == 2:
        samples = samples.mean(axis=1)
    samples = np.asarray(samples, dtype=np.float32).reshape(-1)
    if samples.size == 0:
        raise ValueError(f"音频文件为空: {src}")
    if not np.isfinite(samples).all():
        samples = np.nan_to_num(samples, nan=0.0, posinf=0.0, neginf=0.0)

    # Remove DC offset
    samples = samples - float(np.mean(samples))

    if target_sr is not None and int(target_sr) != int(sr):
        g = math.gcd(int(sr), int(target_sr))
        up = int(target_sr) // g
        down = int(sr) // g
        samples = resample_poly(samples, up, down).astype(np.float32)
        sr = int(target_sr)

    return np.clip(samples, -1.0, 1.0), int(sr)


def save_wav_pcm16(
    path: Union[str, Path],
    samples: np.ndarray,
    sample_rate: int,
    *,
    normalize_peak: Optional[float] = 0.90,
) -> Path:
    """Save float32 mono samples as standard 16-bit PCM mono WAV."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        raise ValueError("无法写入空音频波形")
    if not np.isfinite(arr).all():
        raise ValueError("音频波形包含 NaN/Inf，已拒绝写出")
    if normalize_peak is not None and normalize_peak > 0.0:
        peak = float(np.max(np.abs(arr)))
        if peak > 1e-6:
            arr = arr * (float(normalize_peak) / peak)
    pcm = np.clip(np.round(arr * 32767.0), -32768, 32767).astype(np.int16)
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    wavfile.write(str(tmp), int(sample_rate), pcm)
    tmp.replace(dest)
    return dest


def trim_silence(
    samples: np.ndarray,
    sample_rate: int,
    *,
    threshold_db: float = -38.0,
    pad_sec: float = 0.06,
) -> np.ndarray:
    """Trim leading and trailing silence while preserving natural onset/offset padding."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    if arr.size == 0:
        return arr
    peak = float(np.max(np.abs(arr)))
    if peak < 1e-6:
        return arr
    win = max(1, int(sample_rate * 0.02))
    hop = max(1, win // 2)
    n_frames = max(1, (arr.size - win) // hop + 1)
    thr = peak * (10.0 ** (threshold_db / 20.0))
    active: List[int] = []
    for idx in range(n_frames):
        s = idx * hop
        frame = arr[s : s + win]
        rms = float(np.sqrt(np.mean(frame * frame)))
        if rms >= thr:
            active.append(idx)
    if not active:
        return arr
    pad = int(round(pad_sec * sample_rate))
    start = max(0, active[0] * hop - pad)
    end = min(arr.size, active[-1] * hop + win + pad)
    return arr[start:end]


def estimate_median_f0_hz(
    samples: np.ndarray,
    sample_rate: int,
    *,
    fmin: float = 75.0,
    fmax: float = 480.0,
) -> float:
    """Estimate median voiced fundamental frequency (F0 in Hz) via autocorrelation."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    win = max(256, int(sample_rate * 0.04))
    hop = max(128, int(sample_rate * 0.02))
    if arr.size < win:
        return 0.0
    min_lag = max(1, int(sample_rate / fmax))
    max_lag = min(win - 2, int(sample_rate / fmin))
    if max_lag <= min_lag:
        return 0.0

    peak = float(np.max(np.abs(arr)))
    if peak < 1e-5:
        return 0.0
    energy_thr = (peak * 0.08) ** 2
    hann = np.hanning(win).astype(np.float32)

    f0s: List[float] = []
    for start in range(0, arr.size - win + 1, hop):
        frame = arr[start : start + win]
        if float(np.mean(frame * frame)) < energy_thr:
            continue
        xw = (frame - float(np.mean(frame))) * hann
        spec = np.fft.rfft(xw, n=2 * win)
        ac = np.fft.irfft(spec * np.conj(spec))[:win].real
        if ac[0] <= 1e-9:
            continue
        seg = ac[min_lag : max_lag + 1] / ac[0]
        idx = int(np.argmax(seg))
        if float(seg[idx]) >= 0.42:
            lag = min_lag + idx
            f0s.append(float(sample_rate) / float(lag))
    if not f0s:
        return 0.0
    return round(float(np.median(f0s)), 2)


def extract_audio_metrics(samples: np.ndarray, sample_rate: int) -> Dict[str, float]:
    """Compute verifiable objective acoustic statistics for a waveform."""
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    n = int(arr.size)
    dur = float(n) / max(1, int(sample_rate))
    rms = float(np.sqrt(np.mean(arr * arr))) if n else 0.0
    rms_dbfs = round(20.0 * math.log10(max(rms, 1e-8)), 2)
    peak = float(np.max(np.abs(arr))) if n else 0.0
    clipped = int(np.sum(np.abs(arr) >= 0.999))
    win = max(1, int(sample_rate * 0.02))
    n_win = max(1, n // win)
    thr = max(1e-4, peak * 0.05)
    active_wins = sum(
        1 for i in range(n_win)
        if float(np.sqrt(np.mean(arr[i * win : (i + 1) * win] ** 2))) >= thr
    )
    return {
        "sample_rate": int(sample_rate),
        "sample_count": n,
        "duration_sec": round(dur, 3),
        "rms_dbfs": rms_dbfs,
        "peak_abs": round(peak, 4),
        "clipped_samples": clipped,
        "active_speech_ratio": round(active_wins / float(n_win), 3),
        "median_f0_hz": estimate_median_f0_hz(arr, sample_rate),
    }


def extract_lip_sync_timeline(
    samples: np.ndarray,
    sample_rate: int,
    *,
    fps: int = 30,
) -> Dict[str, object]:
    """Extract frame-accurate RMS ``mouth_open`` and AEIOU spectral formant visemes.

    Viseme index mapping matches Rust ``pet_center::VISEMES``:
    ``0=A, 1=I, 2=U, 3=E, 4=O``.
    """
    arr = np.asarray(samples, dtype=np.float32).reshape(-1)
    fps = max(10, min(60, int(fps)))
    duration = float(arr.size) / max(1, int(sample_rate))
    if arr.size == 0:
        return {"fps": fps, "duration_sec": 0.0, "frame_count": 0, "frames": []}

    if sample_rate < fps or not np.all(np.isfinite(arr)):
        raise ValueError("采样率或音频样本无效")
    # Recompute every interval from the absolute sample index. A fixed
    # round(22050 / 60) hop drifts by ~82 ms per minute.
    n_frames = (arr.size * fps + sample_rate - 1) // sample_rate
    edges = np.minimum(arr.size, (np.arange(n_frames + 1, dtype=np.int64) * sample_rate) // fps)
    n_fft = 1 << max(9, min(13, int(round(math.log2(sample_rate * .046)))))
    hann = np.hanning(n_fft).astype(np.float32)
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / float(sample_rate))

    # Five strictly non-overlapping F1/F2 formant bands (Hz):
    #   A=(b3,b4), I=(b1,b5), U=(b1,b3), E=(b2,b5), O=(b2,b3)
    b1 = (freqs >= 180.0) & (freqs < 430.0)     # closed F1 (I, U)
    b2 = (freqs >= 430.0) & (freqs < 650.0)     # mid F1 (E, O)
    b3 = (freqs >= 650.0) & (freqs < 1050.0)    # open F1 / back F2 (A, U, O)
    b4 = (freqs >= 1050.0) & (freqs < 1750.0)   # central F2 (A)
    b5 = (freqs >= 1750.0) & (freqs < 3200.0)   # front F2 (I, E)

    # Local AC energy removes a DC offset. The absolute floor prevents a
    # nearly silent recording from being normalized to full-scale jaw motion.
    span = np.diff(edges)
    means = np.add.reduceat(arr, edges[:-1], dtype=np.float64) / span
    power = np.add.reduceat(arr * arr, edges[:-1], dtype=np.float64) / span
    raw_rms = np.sqrt(np.maximum(power - means*means, 0.))
    audible = raw_rms[raw_rms > .001]
    ref_rms = max(.004, float(np.percentile(audible, 92)) if audible.size else .004)
    noise_floor = max(.001, ref_rms * .06)
    attack = 1. - math.exp(-1. / (.014 * fps))
    release = 1. - math.exp(-1. / (.032 * fps))
    blend = 1. - math.exp(-1. / (.023 * fps))
    padded = np.pad(arr, (n_fft // 2, n_fft // 2))

    frames: List[Dict[str, float]] = []
    smooth_open = 0.0
    smooth_vowels = np.zeros(5, dtype=np.float32)

    for idx in range(n_frames):
        center = (edges[idx] + edges[idx+1]) // 2
        seg = padded[center:center + n_fft]
        mag = np.abs(np.fft.rfft(seg * hann))
        pwr = mag * mag

        norm_e = max(0.0, (float(raw_rms[idx]) - noise_floor) / max(1e-5, ref_rms - noise_floor))
        target_open = min(1.0, norm_e ** 0.72)
        # Fast attack, slightly smoother release for natural Live2D jaw motion
        alpha = attack if target_open >= smooth_open else release
        smooth_open = smooth_open + (target_open - smooth_open) * alpha

        if target_open == 0. and smooth_open < .035:
            smooth_open = 0.
        if smooth_open > 0.05 and target_open > 0.:
            e1 = float(pwr[b1].sum())
            e2 = float(pwr[b2].sum())
            e3 = float(pwr[b3].sum())
            e4 = float(pwr[b4].sum())
            e5 = float(pwr[b5].sum())
            tot = e1 + e2 + e3 + e4 + e5 + 1e-9
            p1, p2, p3, p4, p5 = e1 / tot, e2 / tot, e3 / tot, e4 / tot, e5 / tot

            scores = np.array(
                [
                    p3 + p4 + 0.6 * math.sqrt(p3 * p4),   # A: F1~750, F2~1350
                    p1 + p5 + 0.6 * math.sqrt(p1 * p5),   # I: F1~300, F2~2400
                    p1 + p3 + 0.6 * math.sqrt(p1 * p3),   # U: F1~350, F2~850
                    p2 + p5 + 0.6 * math.sqrt(p2 * p5),   # E: F1~500, F2~2000
                    p2 + p3 + 0.6 * math.sqrt(p2 * p3),   # O: F1~500, F2~950
                ],
                dtype=np.float32,
            )
            # Sharpen dominant formant into soft distribution weighted by mouth openness
            scores = scores - float(scores.min())
            s_sum = float(scores.sum())
            if s_sum > 1e-7:
                probs = (scores / s_sum) ** 1.6
                probs = probs / max(1e-7, float(probs.sum()))
            else:
                probs = np.array([1.0, 0.0, 0.0, 0.0, 0.0], dtype=np.float32)
            target_v = probs * smooth_open
        else:
            target_v = np.zeros(5, dtype=np.float32)

        smooth_vowels += (target_v - smooth_vowels) * blend
        if smooth_open == 0.:
            smooth_vowels.fill(0.)
        magnitude = float(smooth_vowels.sum())
        if magnitude > smooth_open:
            smooth_vowels *= smooth_open / max(magnitude, 1e-8)
        viseme = int(np.argmax(smooth_vowels)) if smooth_open > 0.06 else 0
        frames.append(
            {
                "t": round(int(edges[idx]) / float(sample_rate), 7),
                "sample": int(edges[idx]),
                "rms": round(float(raw_rms[idx]), 7),
                "mouth_open": round(float(smooth_open), 4),
                "viseme": viseme,
                "a": round(float(smooth_vowels[0]), 4),
                "i": round(float(smooth_vowels[1]), 4),
                "u": round(float(smooth_vowels[2]), 4),
                "e": round(float(smooth_vowels[3]), 4),
                "o": round(float(smooth_vowels[4]), 4),
            }
        )

    # Offline PCM permits a sub-frame preview of the next sample. A bounded
    # 8.3 ms look-ahead compensates part of the envelope delay without
    # shifting the timebase or predicting phonemes.
    lead = min(.5, fps / 120.)
    for current, following in zip(frames, frames[1:]):
        for key in ("mouth_open", "a", "i", "u", "e", "o"):
            current[key] = round(current[key]*(1.-lead) + following[key]*lead, 4)
        current["viseme"] = int(np.argmax([current[key] for key in "aiueo"]))

    return {
        "fps": fps,
        "duration_sec": round(duration, 7),
        "sample_rate": int(sample_rate),
        "sample_count": int(arr.size),
        "method": "pcm_rms_spectral_vowels",
        "frame_count": len(frames),
        "frames": frames,
    }
