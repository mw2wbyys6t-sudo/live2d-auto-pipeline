#!/usr/bin/env python3
"""Studio-grade, zero-dependency acoustic voice shaping & character FX (NumPy + SciPy).

Provides:
* ``shift_pitch_and_formant`` — phase-vocoder time-stretch + polyphase resample so
  pitch (F0) and vocal-tract formants shift smoothly together while preserving natural
  speaking speed (ideal for anime loli, shota, chibi, and deep boss voices).
* ``apply_voice_fx`` — clean character audio treatments (``none``, ``whisper``,
  ``cyber``, ``radio``, ``ethereal``) with finite-value & peak safety guarantees.
"""
from __future__ import annotations

import math

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt, sosfiltfilt


def _phase_vocoder_stretch(samples: np.ndarray, stretch: float, n_fft: int = 1024, hop_a: int = 256) -> np.ndarray:
    """Stretch audio duration by ``stretch`` (>1 lengthens, <1 shortens) preserving pitch."""
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    if x.size < n_fft + hop_a or abs(stretch - 1.0) < 1e-3:
        return x.copy()

    # Reflect-pad edges so onset and release remain smooth
    pad = n_fft // 2
    x_pad = np.pad(x, (pad, pad), mode="reflect")
    win = np.hanning(n_fft).astype(np.float32)

    # Analysis STFT frames
    n_frames = 1 + (x_pad.size - n_fft) // hop_a
    if n_frames < 3:
        return x.copy()

    strides = (x_pad.strides[0] * hop_a, x_pad.strides[0])
    frames = np.lib.stride_tricks.as_strided(x_pad, shape=(n_frames, n_fft), strides=strides)
    stft = np.fft.rfft(frames * win[None, :], axis=1)  # [n_frames, n_bins]
    n_bins = stft.shape[1]

    # Synthesis frame positions in analysis frame units
    out_frames = max(2, int(round(n_frames * stretch)))
    time_steps = np.linspace(0.0, float(n_frames - 1), out_frames, dtype=np.float64)

    omega = 2.0 * np.pi * np.arange(n_bins, dtype=np.float64) * (hop_a / float(n_fft))
    phase_acc = np.angle(stft[0]).astype(np.float64)

    out_len = (out_frames - 1) * hop_a + n_fft
    y = np.zeros(out_len, dtype=np.float64)
    w_sum = np.zeros(out_len, dtype=np.float64)
    win_sq = (win.astype(np.float64)) ** 2

    for out_i, t in enumerate(time_steps):
        idx = int(math.floor(t))
        idx_next = min(idx + 1, n_frames - 1)
        frac = t - idx

        s0 = stft[idx]
        s1 = stft[idx_next]
        mag = (1.0 - frac) * np.abs(s0) + frac * np.abs(s1)

        if out_i > 0:
            dphi = np.angle(s1) - np.angle(s0) - omega
            dphi = dphi - 2.0 * np.pi * np.round(dphi / (2.0 * np.pi))
            phase_acc = phase_acc + omega + dphi

        spec_syn = mag * np.exp(1j * phase_acc)
        frame_out = np.fft.irfft(spec_syn, n=n_fft) * win
        pos = out_i * hop_a
        y[pos : pos + n_fft] += frame_out
        w_sum[pos : pos + n_fft] += win_sq

    mask = w_sum > 1e-6
    y[mask] /= w_sum[mask]
    # Remove edge padding scaled by stretch
    trim = min(int(round(pad * stretch)), y.size // 4)
    if trim > 0 and y.size > 2 * trim + 32:
        y = y[trim:-trim]
    return y.astype(np.float32)


def shift_pitch_and_formant(
    samples: np.ndarray,
    sample_rate: int,
    semitones: float,
) -> np.ndarray:
    """Shift pitch (F0) and vocal-tract formants together while keeping speaking speed fixed."""
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    if x.size == 0 or abs(float(semitones)) < 0.05:
        return x.copy()

    st = float(np.clip(semitones, -6.0, 6.0))
    factor = 2.0 ** (st / 12.0)

    # 1. Stretch time by factor (preserving pitch)
    stretched = _phase_vocoder_stretch(x, stretch=factor)
    # 2. Resample by 1/factor back to original duration -> shifts F0 & formants cleanly
    scale_base = 200
    up = scale_base
    down = max(1, int(round(scale_base * factor)))
    g = math.gcd(up, down)
    shifted = resample_poly(stretched, up // g, down // g).astype(np.float32)

    if not np.isfinite(shifted).all():
        return x.copy()

    # Gentle 4ms fade at boundaries to prevent any edge click
    fade = min(int(sample_rate * 0.004), shifted.size // 4)
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        shifted[:fade] *= ramp
        shifted[-fade:] *= ramp[::-1]

    # Match original RMS energy closely
    rms_in = float(np.sqrt(np.mean(x * x))) + 1e-7
    rms_out = float(np.sqrt(np.mean(shifted * shifted))) + 1e-7
    shifted *= min(2.0, rms_in / rms_out)
    return np.clip(shifted, -0.98, 0.98).astype(np.float32)


def apply_voice_fx(
    samples: np.ndarray,
    sample_rate: int,
    fx: str = "none",
) -> np.ndarray:
    """Apply optional studio character FX (``none``, ``whisper``, ``cyber``, ``radio``, ``ethereal``)."""
    mode = (fx or "none").strip().lower()
    x = np.asarray(samples, dtype=np.float32).reshape(-1)
    if x.size < 64 or mode in ("", "none"):
        return x.copy()

    nyq = 0.5 * float(sample_rate)
    y = x.astype(np.float64)

    if mode == "whisper":
        # Light low-cut + airy high-frequency presence for soft/shy/yandere delivery
        hp_lo = butter(2, min(0.95, 165.0 / nyq), btype="highpass", output="sos")
        hp_air = butter(2, min(0.95, 2500.0 / nyq), btype="highpass", output="sos")
        base = sosfilt(hp_lo, y)
        air = sosfilt(hp_air, base)
        y = base * 0.88 + air * 0.34
    elif mode == "cyber":
        # Crisp synthetic assistant sheen: presence shelf + subtle ring-mod + 6ms micro-comb
        bp = butter(2, [min(0.92, 1300.0 / nyq), min(0.96, 4800.0 / nyq)], btype="bandpass", output="sos")
        presence = sosfilt(bp, y)
        t = np.arange(y.size, dtype=np.float64) / float(sample_rate)
        ring = y * (0.86 + 0.14 * np.sin(2.0 * np.pi * 62.0 * t))
        delay = max(1, int(round(sample_rate * 0.0055)))
        comb = np.zeros_like(ring)
        comb[delay:] = ring[:-delay] * 0.16
        y = ring * 0.84 + presence * 0.28 + comb
    elif mode == "radio":
        # Vintage broadcast radio bandpass + gentle warm saturation
        bp = butter(4, [min(0.90, 320.0 / nyq), min(0.95, 3500.0 / nyq)], btype="bandpass", output="sos")
        y = sosfiltfilt(bp, y)
        peak = float(np.max(np.abs(y))) + 1e-7
        y = np.tanh((y / peak) * 1.45) * (peak * 0.85)
    elif mode == "ethereal":
        # Silky celestial 4-tap damped reverb with clean tail padding
        pad_tail = int(sample_rate * 0.22)
        buf = np.pad(y, (0, pad_tail))
        lp = butter(2, min(0.95, 3400.0 / nyq), btype="lowpass", output="sos")
        damped = sosfilt(lp, buf)
        wet = np.zeros_like(buf)
        for ms, gain in ((34.0, 0.22), (69.0, 0.15), (112.0, 0.10), (164.0, 0.06)):
            d = int(round(sample_rate * ms / 1000.0))
            if 0 < d < buf.size:
                wet[d:] += damped[:-d] * gain
        y = buf * 0.88 + wet
        fade = min(int(sample_rate * 0.05), pad_tail)
        if fade > 1:
            y[-fade:] *= np.linspace(1.0, 0.0, fade)
    else:
        return x.copy()

    out = y.astype(np.float32)
    if not np.isfinite(out).all():
        return x.copy()

    peak = float(np.max(np.abs(out)))
    if peak > 0.95:
        out = out * (0.92 / peak)
    return np.clip(out, -0.98, 0.98).astype(np.float32)


def shape_voice_waveform(
    samples: np.ndarray,
    sample_rate: int,
    *,
    pitch_semitones: float = 0.0,
    fx: str = "none",
) -> np.ndarray:
    """Apply optional pitch/formant shift followed by character FX."""
    out = shift_pitch_and_formant(samples, sample_rate, pitch_semitones)
    out = apply_voice_fx(out, sample_rate, fx)
    return out
