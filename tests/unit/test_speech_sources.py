"""Contract tests. No external speech service is contacted."""
import io
from types import SimpleNamespace
import wave

import numpy as np
import pytest

from llm_bridge.tts import studio_engines as engines


def args(tmp_path):
    return SimpleNamespace(engine="edge", text="本地测试", voice="zh-CN-XiaoxiaoNeural",
                           speed=1., speaker=1, fps=60, allow_network=False,
                           output=tmp_path / "sound.wav", lip_sync_out=tmp_path / "lip.json")


def test_edge_requires_explicit_consent_before_stream(tmp_path, monkeypatch):
    def should_not_run(*_a):
        pytest.fail("network reached")
    monkeypatch.setattr(engines, "_edge", should_not_run)
    with pytest.raises(ValueError, match="授权"):
        engines.render(args(tmp_path))
    assert not list(tmp_path.iterdir())


def test_failed_remote_is_not_replaced_with_other_speech(tmp_path, monkeypatch):
    arg = args(tmp_path)
    arg.allow_network = True
    async def unavailable(*_a):
        raise ConnectionError("upstream transport details")
    monkeypatch.setattr(engines, "_edge", unavailable)
    with pytest.raises(RuntimeError, match="Edge-TTS") as error:
        engines.render(arg)
    assert "upstream" not in str(error.value) and not arg.output.exists()


def test_vox_rejects_bad_speaker_before_http():
    with pytest.raises(ValueError, match="说话人"):
        engines._voicevox("测试", 1., -1)


def test_voicevox_uses_shared_clock_with_real_pcm_bytes(tmp_path, monkeypatch):
    pytest.importorskip("soundfile")
    arg = args(tmp_path)
    arg.engine="voicevox"
    buf = io.BytesIO()
    with wave.open(buf, "wb") as fh:
        fh.setparams((1,2,24000,0,"NONE","NONE"))
        raw = np.zeros(24000,dtype="<i2")
        raw[6000:15000] = np.random.default_rng(3).integers(-10000,10001,size=9000)
        fh.writeframes(raw.tobytes())
    monkeypatch.setattr(engines, "_voicevox", lambda *_: buf.getvalue())
    result = engines.render(arg)
    import json
    doc = json.loads(arg.lip_sync_out.read_bytes())
    assert result["mode"] == "voicevox" and doc["sample_count"]==24000
    assert len(doc["frames"])==60 and doc["frames"][-1]["mouth_open"]<.05
