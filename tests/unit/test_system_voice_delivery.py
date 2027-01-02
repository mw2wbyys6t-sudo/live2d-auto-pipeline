"""The Windows fallback is restricted to built-in presets, never voice clones."""
from unittest.mock import patch

import pytest

from llm_bridge.tts.voice_studio import VoiceStudioService


def test_missing_clone_not_replaced_by_system_voice(tmp_path):
    svc = VoiceStudioService(voices_dir=tmp_path)
    with patch("llm_bridge.tts.system_voice.synthesize") as synth:
        with pytest.raises(FileNotFoundError):
            svc.synthesize(text="不应导出", voice="clone:missing", output_wav=tmp_path / "absent.wav")
    synth.assert_not_called()
    assert not (tmp_path / "absent.wav").exists()


def test_known_neural_preset_remains_first_choice(tmp_path):
    svc = VoiceStudioService(voices_dir=tmp_path)
    with (
        patch.object(svc.tts, "is_available", return_value=True),
        patch.object(svc.tts, "synthesize_array", side_effect=RuntimeError("model error")),
        patch("llm_bridge.tts.system_voice.synthesize") as synth,
    ):
        with pytest.raises(RuntimeError, match="model error"):
            svc.synthesize(text="测试", output_wav=tmp_path / "output.wav")
    synth.assert_not_called()


def test_windows_fallback_reports_missing_language_support(tmp_path):
    svc = VoiceStudioService(voices_dir=tmp_path)
    with (
        patch.object(svc.tts, "is_available", return_value=False),
        patch("llm_bridge.tts.system_voice.available", return_value=True),
        patch("llm_bridge.tts.system_voice.synthesize", side_effect=RuntimeError("missing language")),
    ):
        with pytest.raises(RuntimeError, match="missing language"):
            svc.synthesize(text="测试", output_wav=tmp_path / "output.wav")
    assert not (tmp_path / "output.wav").exists()
