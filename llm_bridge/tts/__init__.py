"""TTS, 50-voice preset library, zero-shot voice cloning, and acoustic shaping."""
from .base import TTSProvider
from .edge_tts import EdgeTTSProvider
from .lip_sync import (
    estimate_median_f0_hz,
    extract_audio_metrics,
    extract_lip_sync_timeline,
    load_wav_mono,
    save_wav_pcm16,
)
from .local_tts import (
    KOKORO_V11_PRESETS,
    VOICE_CATEGORIES,
    LocalNeuralTTSProvider,
    get_voice_preset,
    list_builtin_presets,
    list_voice_categories,
    suggest_base_voice_for_f0,
)
from .openai_tts import OpenAITTSProvider
from .voice_clone import (
    OpenVoiceV2Cloner,
    VoiceProfileStore,
    compute_linear_spectrogram,
    embedding_cosine_similarity,
    validate_voice_id,
)
from .voice_fx import apply_voice_fx, shape_voice_waveform, shift_pitch_and_formant
from .voice_studio import VoiceStudioService

__all__ = [
    "TTSProvider",
    "EdgeTTSProvider",
    "OpenAITTSProvider",
    "LocalNeuralTTSProvider",
    "KOKORO_V11_PRESETS",
    "VOICE_CATEGORIES",
    "get_voice_preset",
    "list_builtin_presets",
    "list_voice_categories",
    "suggest_base_voice_for_f0",
    "shift_pitch_and_formant",
    "apply_voice_fx",
    "shape_voice_waveform",
    "OpenVoiceV2Cloner",
    "VoiceProfileStore",
    "VoiceStudioService",
    "compute_linear_spectrogram",
    "embedding_cosine_similarity",
    "validate_voice_id",
    "load_wav_mono",
    "save_wav_pcm16",
    "estimate_median_f0_hz",
    "extract_audio_metrics",
    "extract_lip_sync_timeline",
]
