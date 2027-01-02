"""Offline Windows speech for built-in presets when optional neural voices are absent."""
from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .lip_sync import load_wav_mono
from .local_tts import VoicePreset
from .voice_fx import shape_voice_waveform

# Only constant source is passed as the command. Text is read as plain UTF-8
# from stdin, never treated as SSML, interpolated code or command arguments.
_SYNTH = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$reader = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [Text.Encoding]::UTF8)
$text = $reader.ReadToEnd()
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $installed = @($voice.GetInstalledVoices() | Where-Object {
        $_.Enabled -and $_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $env:STUDIO_SPEECH_LANG
    })
    if (!$installed.Count) { exit 31 }
    $voice.SelectVoice($installed[0].VoiceInfo.Name)
    $voice.Rate = [int]$env:STUDIO_SPEECH_RATE
    $voice.SetOutputToWaveFile($env:STUDIO_SPEECH_FILE)
    $voice.Speak($text)
    $voice.SetOutputToNull()
} finally { $voice.Dispose() }
"""


def available() -> bool:
    return sys.platform == "win32" and any(_tokens())


def _tokens():
    if sys.platform != "win32":
        return
    import winreg
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Speech\Voices\Tokens") as key:
                yield winreg.QueryInfoKey(key)[0]
        except OSError:
            continue


def synthesize(text: str, preset: VoicePreset, speed: float):
    text = text.strip()
    if not text or not math.isfinite(speed):
        raise ValueError("请输入有效文字和语速")
    language = "zh" if any("\u3400" <= c <= "\u9fff" for c in text) else "en"
    rate = round(6 * math.log2(max(0.5, min(2.0, speed * preset.default_speed))))
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    with tempfile.TemporaryDirectory(prefix="pygmalion-speech-") as td:
        dest = Path(td) / "voice.wav"
        env = dict(os.environ, STUDIO_SPEECH_LANG=language,
                   STUDIO_SPEECH_RATE=str(rate), STUDIO_SPEECH_FILE=str(dest))
        try:
            proc = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", _SYNTH],
                                  input=text.encode("utf8"), stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, env=env, timeout=180,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError("系统离线语音未能启动或超时") from exc
        if proc.returncode == 31:
            raise RuntimeError("系统中缺少对应语言的离线音色，请安装系统语音包")
        if proc.returncode != 0 or not dest.is_file():
            raise RuntimeError("系统离线语音未能生成音频")
        samples, sr = load_wav_mono(dest)
    if abs(samples).max() < 0.0001:
        raise RuntimeError("系统生成的语音为空")
    samples = shape_voice_waveform(samples, sr, pitch_semitones=preset.pitch_semitones, fx=preset.fx)
    return samples, sr, {"backend": "windows_speech", "license": "Installed OS voice",
                         "voice": preset.voice_id}
