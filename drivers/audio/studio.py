"""Audio commands used by the Rust workbench. Output one JSON event per line."""
import argparse
import asyncio
import json
from pathlib import Path
import tempfile
import time


def event(**fields):
    print(json.dumps(fields, ensure_ascii=False), flush=True)


def microphone():
    from .capture import AudioCapture

    with AudioCapture() as capture:
        if not capture.is_running():
            raise RuntimeError("麦克风采集未启动，请检查驱动、设备与权限")
        event(status="正在本地采集麦克风")
        while capture.is_running():
            event(volume=capture.get_volume(), mouth_open=capture.get_mouth_open_amount())
            time.sleep(0.1)
        raise RuntimeError("麦克风采集中断")


def play(path):
    import pygame

    pygame.mixer.init()
    try:
        pygame.mixer.music.load(str(path))
        pygame.mixer.music.play()
        event(status="正在播放音频")
        while pygame.mixer.music.get_busy():
            pygame.time.wait(50)
    finally:
        pygame.mixer.quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("mic", "play", "tts", "asr"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    try:
        if args.mode == "mic":
            microphone()
        elif args.mode == "tts":
            if not args.value or not args.value.strip():
                raise ValueError("请输入要朗读的文本")
            with tempfile.TemporaryDirectory(prefix="pygmalion-voice-") as folder:
                from llm_bridge.tts.local_tts import LocalNeuralTTSProvider

                local_tts = LocalNeuralTTSProvider()
                if local_tts.is_available():
                    path = Path(folder) / "speech.wav"
                    local_tts.synthesize_to_wav(args.value, path)
                    event(status="已完成本地神经语音合成", backend="local_neural_tts")
                    play(path)
                else:
                    from llm_bridge.tts.edge_tts import EdgeTTSProvider

                    path = Path(folder) / "speech.mp3"
                    asyncio.run(EdgeTTSProvider().synthesize(args.value, str(path)))
                    play(path)
        else:
            path = Path(args.value or "").resolve(strict=True)
            if not path.is_file():
                raise ValueError("请选择音频文件")
            if args.mode == "play":
                play(path)
            else:
                from llm_bridge.asr.whisper_local import WhisperProvider

                event(transcript=asyncio.run(WhisperProvider().transcribe(str(path))))
    except KeyboardInterrupt:
        return 0
    except Exception as error:
        event(error=str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
