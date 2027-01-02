#!/usr/bin/env python3
"""JSON-over-stdout CLI bridge for Pygmalion Studio voice synthesis & zero-shot cloning.

Invoked both directly by users/automation and as a background worker from
``native/studio/src/pet_center.rs``.

Examples:
    python scripts/studio_voice.py status
    python scripts/studio_voice.py list-voices
    python scripts/studio_voice.py clone --voice-id my_char --name "我的角色" \
        --ref-audio sample.wav --consent-confirmed
    python scripts/studio_voice.py synthesize --text "你好，欢迎回来！" \
        --voice clone:my_char --output out.wav --lip-sync-out out_lipsync.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from llm_bridge.tts.voice_studio import VoiceStudioService


def _try_play_wav(wav_path: Path) -> Dict[str, Any]:
    """Best-effort local playback that never masks successful WAV generation."""
    if sys.platform == "win32":
        try:
            import winsound

            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
            return {"played": True, "backend": "winsound", "warning": ""}
        except Exception as exc:
            return {"played": False, "backend": "winsound", "warning": str(exc)}
    try:
        import pygame

        pygame.mixer.init()
        try:
            pygame.mixer.music.load(str(wav_path))
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                pygame.time.wait(40)
        finally:
            pygame.mixer.quit()
        return {"played": True, "backend": "pygame", "warning": ""}
    except Exception as exc:
        return {
            "played": False,
            "backend": "none",
            "warning": f"音频文件已生成，但当前环境无可用扬声器输出: {exc}",
        }


def _emit(payload: Dict[str, Any]) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    print(json.dumps(payload, ensure_ascii=False), flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Pygmalion Studio Local Neural TTS & Zero-Shot Voice Cloning CLI"
    )
    p.add_argument(
        "--voices-dir",
        type=str,
        default=None,
        help="Directory storing cloned voice profiles (defaults to workspace/voices)",
    )
    sub = p.add_subparsers(dest="action", required=True)

    sub.add_parser("status", help="Inspect local TTS and OpenVoice V2 model availability")
    p_list = sub.add_parser("list-voices", help="List 50 built-in neural presets and cloned voices")
    p_list.add_argument("--category", default=None, help="Filter category (loli/girl/yujie/boy/male/special/en)")

    p_clone = sub.add_parser("clone", help="Extract speaker embedding from a reference WAV")
    p_clone.add_argument("--voice-id", required=True, help="ASCII ID (1-64 chars, A-Z a-z 0-9 _ -)")
    p_clone.add_argument("--name", default="", help="Human-readable display name")
    p_clone.add_argument("--ref-audio", required=True, help="Path to local reference WAV file")
    p_clone.add_argument(
        "--base-voice",
        default="auto",
        help="Base Kokoro speaker preset ('auto' matches reference F0 automatically)",
    )
    p_clone.add_argument("--tau", type=float, default=0.3, help="Tone conversion strength [0.0, 1.0]")
    p_clone.add_argument(
        "--consent-confirmed",
        action="store_true",
        help="Explicitly confirm lawful ownership/authorization of reference audio",
    )

    p_blend = sub.add_parser("blend", help="Blend two cloned voice embeddings into a new voice")
    p_blend.add_argument("--voice-id", required=True, help="New voice ASCII ID")
    p_blend.add_argument("--name", default="", help="Display name for blended voice")
    p_blend.add_argument("--source-a", required=True, help="First cloned voice ID")
    p_blend.add_argument("--source-b", required=True, help="Second cloned voice ID")
    p_blend.add_argument("--alpha", type=float, default=0.5, help="Weight of source A in [0.0, 1.0]")
    p_blend.add_argument("--base-voice", default="auto", help="Base Kokoro speaker preset")
    p_blend.add_argument("--tau", type=float, default=0.3, help="Tone conversion strength")
    p_blend.add_argument("--consent-confirmed", action="store_true")

    p_del = sub.add_parser("delete", help="Delete a cloned voice profile")
    p_del.add_argument("--voice-id", required=True, help="Cloned voice ID to remove")

    p_file = sub.add_parser("analyze-wav", help="Analyze a local WAV without synthesis or network I/O")
    p_file.add_argument("--input", required=True)
    p_file.add_argument("--output", required=True)
    p_file.add_argument("--lip-sync-out", required=True)
    p_file.add_argument("--fps", type=int, default=60)

    p_syn = sub.add_parser("synthesize", help="Synthesize speech WAV + 30fps AEIOU lip-sync JSON")
    text = p_syn.add_mutually_exclusive_group(required=True)
    text.add_argument("--text", help="Text to synthesize")
    text.add_argument("--text-stdin", action="store_true", help="Read UTF-8 from standard input")
    p_syn.add_argument("--engine", choices=["local", "edge", "voicevox", "piper"], default="local")
    p_syn.add_argument("--allow-network", action="store_true")
    p_syn.add_argument("--speaker", type=int, default=1)
    p_syn.add_argument("--voice", default="zh_female_gentle", help="Preset ID, sid:<N>, or clone:<id>")
    p_syn.add_argument("--speed", type=float, default=1.0, help="Speech speed [0.5, 2.0]")
    p_syn.add_argument("--tau", type=float, default=None, help="Optional override for OpenVoice tau")
    p_syn.add_argument("--base-voice", default=None, help="Optional override for cloned voice base speaker")
    p_syn.add_argument("--output", required=True, help="Destination PCM-16 WAV file path")
    p_syn.add_argument("--lip-sync-out", default=None, help="Optional destination lip-sync JSON path")
    p_syn.add_argument("--fps", type=int, default=30, help="Lip-sync frame rate (10-60)")
    p_syn.add_argument("--play", action="store_true", help="Attempt local audio playback after synthesis")
    p_syn.add_argument("--no-similarity", action="store_true", help="Skip speaker cosine check")

    return p


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.action == "analyze-wav":
            from llm_bridge.tts.lip_sync import (load_wav_mono, save_wav_pcm16,
                extract_audio_metrics, extract_lip_sync_timeline)
            source = Path(args.input)
            if (source.suffix.lower() != ".wav" or source.stat().st_size > 64 << 20
                    or source.resolve() in (Path(args.output).resolve(), Path(args.lip_sync_out).resolve())
                    or Path(args.output).resolve() == Path(args.lip_sync_out).resolve()):
                raise ValueError("请选择 64 MB 以内的 WAV，并另存输出")
            samples, rate = load_wav_mono(source, target_sr=24000)
            if not 0.04 <= len(samples) / rate <= 600:
                raise ValueError("支持 40 毫秒至 10 分钟的 WAV 文件")
            save_wav_pcm16(args.output, samples, rate, normalize_peak=None)
            samples, rate = load_wav_mono(args.output)
            lip = extract_lip_sync_timeline(samples, rate, fps=args.fps)
            Path(args.lip_sync_out).write_text(json.dumps(lip, allow_nan=False), "utf8")
            _emit(dict(ok=True, mode="local_wav", output_wav=args.output,
                       lip_sync_json=args.lip_sync_out, metrics=extract_audio_metrics(samples, rate)))
            return 0
        if args.action == "synthesize":
            if args.text_stdin:
                args.text = sys.stdin.buffer.read(65537).decode("utf8")
                if len(args.text.encode("utf8")) > 65536:
                    raise ValueError("合成文本过长，请分段处理")
            if args.engine != "local":
                from llm_bridge.tts.studio_engines import render
                res = render(args)
                if args.play:
                    res["playback"] = _try_play_wav(Path(res["output_wav"]))
                _emit(res)
                return 0
        svc = VoiceStudioService(voices_dir=args.voices_dir)
        if args.action == "status":
            _emit(svc.status())
        elif args.action == "list-voices":
            _emit(svc.list_voices(category=args.category))
        elif args.action == "clone":
            res = svc.clone_voice(
                voice_id=args.voice_id,
                display_name=args.name or args.voice_id,
                reference_wav=args.ref_audio,
                consent_confirmed=bool(args.consent_confirmed),
                base_voice=args.base_voice,
                tau=args.tau,
            )
            _emit(res)
        elif args.action == "blend":
            res = svc.blend_voices(
                voice_id=args.voice_id,
                display_name=args.name or args.voice_id,
                source_a=args.source_a,
                source_b=args.source_b,
                alpha=args.alpha,
                consent_confirmed=bool(args.consent_confirmed),
                base_voice=args.base_voice,
                tau=args.tau,
            )
            _emit(res)
        elif args.action == "delete":
            _emit(svc.delete_voice(args.voice_id))
        elif args.action == "synthesize":
            res = svc.synthesize(
                text=args.text,
                output_wav=args.output,
                voice=args.voice,
                speed=args.speed,
                tau=args.tau,
                base_voice_override=args.base_voice,
                lip_sync_out=args.lip_sync_out,
                lip_sync_fps=args.fps,
                measure_similarity=not bool(args.no_similarity),
            )
            if args.play:
                res["playback"] = _try_play_wav(Path(res["output_wav"]))
            _emit(res)
        else:
            raise ValueError(f"未知操作: {args.action}")
        return 0
    except Exception as exc:
        _emit({"ok": False, "error": str(exc), "error_type": type(exc).__name__})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
