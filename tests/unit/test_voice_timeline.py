"""Voice input regressions. No microphone, external services, or clone references."""
import json

import numpy as np
import pytest
from llm_bridge.tts.lip_sync import extract_lip_sync_timeline, save_wav_pcm16
from scripts.studio_voice import main


@pytest.mark.parametrize("rate, fps", [(22050, 60), (22050, 30), (44100, 29), (16000, 24)])
def test_fractional_hops_follow_integer_sample_clock(rate, fps):
    signal = np.zeros(rate*7+1, np.float32)
    signal[rate:2*rate] = .08*np.sin(2*np.pi*260*np.arange(rate)/rate)
    tl = extract_lip_sync_timeline(signal, rate, fps=fps)
    assert len(tl["frames"]) == 7 * fps + 1
    for i, frame in enumerate(tl["frames"]):
        assert 0 <= i*rate-frame["sample"]*fps < fps
        assert abs(frame["t"]-i/fps) <= 1/rate + 1e-7
        assert 0 <= frame["mouth_open"] <= 1
        if i > fps*3:
            assert max(frame[c] for c in "aiueo") == frame["mouth_open"] == 0.
    assert max(f["mouth_open"] for f in tl["frames"]) > .8


def test_low_noise_or_dc_cannot_drive_speech():
    x = np.random.default_rng(9).normal(0., .0002, 44100).astype("f")
    for samples in (x, x+.02, np.zeros_like(x)):
        stream = extract_lip_sync_timeline(samples, 22050, fps=60)["frames"]
        assert not any(s["mouth_open"] for s in stream)
    with pytest.raises(ValueError):
        extract_lip_sync_timeline(np.array([0., np.nan]), 22050)


def test_local_recording_import_preserves_source_and_silence(tmp_path):
    original, wav, timeline = (tmp_path/p for p in ("原声.wav", "out.wav", "out.json"))
    source = np.zeros(32000, np.float32)
    source[10000:16000] = np.sin(np.arange(6000) * .15)*.22
    save_wav_pcm16(original, source, 16000, normalize_peak=None)
    raw = original.read_bytes()
    assert main(["analyze-wav", "--input", str(original), "--output", str(wav),
                 "--lip-sync-out", str(timeline)]) == 0
    frames = json.loads(timeline.read_bytes())["frames"]
    assert original.read_bytes() == raw and wav.read_bytes().startswith(b"RIFF")
    assert len(frames) == 120
    assert frames[0]["mouth_open"] == frames[-1]["mouth_open"] == 0.
    assert frames[52]["mouth_open"] > .8
