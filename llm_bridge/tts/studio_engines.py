"""Optional Studio speech sources. Emit the same PCM and sample clock as local TTS."""
from __future__ import annotations

import io
import json
import math
from pathlib import Path


def _voicevox(text: str, speed: float, speaker: int) -> bytes:
    import http.client
    from urllib.parse import urlencode

    if type(speaker) is not int or not 0 <= speaker <= 2**31-1:
        raise ValueError("请选择 VOICEVOX 中已安装的说话人编号")

    def post(path, body=None, limit=1 << 20):
        # Loopback only. Do not follow redirects or system proxies.
        con = http.client.HTTPConnection("127.0.0.1", 50021, timeout=45)
        try:
            con.request("POST", path, body=body, headers={"Content-Type": "application/json"})
            response = con.getresponse()
            if response.status != 200:
                raise ValueError(f"VOICEVOX 响应 {response.status}，请确认本机音色编号")
            data = response.read(limit+1)
            if not data or len(data) > limit:
                raise ValueError("VOICEVOX 返回为空或超过长度限制")
            return data
        except (OSError, http.client.HTTPException):
            raise RuntimeError("请先启动本机 VOICEVOX Engine（127.0.0.1 端口 50021）") from None
        finally:
            con.close()

    query = json.loads(post("/audio_query?" + urlencode({"text": text, "speaker": speaker})))
    if not isinstance(query, dict) or not isinstance(query.get("accent_phrases"), list):
        raise ValueError("VOICEVOX 未返回有效的发音信息")
    query.update(speedScale=speed, outputSamplingRate=24000, outputStereo=False)
    return post(f"/synthesis?speaker={speaker}", json.dumps(query, allow_nan=False).encode(), 48 << 20)


async def _edge(text: str, voice: str, speed: float) -> bytes:
    import edge_tts
    if voice not in {"zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural", "en-US-JennyNeural"}:
        raise ValueError("请选择支持的在线音色")
    stream = edge_tts.Communicate(text, voice, rate=f"{round((speed-1)*100):+d}%")
    output = bytearray()
    async for chunk in stream.stream():
        if chunk.get("type") == "audio":
            if len(output) + len(chunk["data"]) > 16 << 20:
                raise ValueError("语音过长，请分段合成")
            output.extend(chunk["data"])
    return bytes(output)


def render(args):
    """Finish decoding before opening the playback device. No automatic provider switch."""
    import numpy as np
    from .lip_sync import (extract_audio_metrics, extract_lip_sync_timeline,
                           load_wav_mono, save_wav_pcm16)
    text = args.text.strip()
    if not text or len(text) > 3000 or not .5 <= args.speed <= 2.:
        raise ValueError("请提供 1 至 3000 字的文本，语速应在 0.5 到 2 倍之间")
    output = Path(args.output)
    if args.lip_sync_out and Path(args.lip_sync_out).resolve() == output.resolve():
        raise ValueError("音频文件与口型文件需要分别保存")
    if args.engine == "piper":
        from .local_tts import LocalNeuralTTSProvider
        local = LocalNeuralTTSProvider(prefer_backend="piper")
        if not local.is_available():
            raise RuntimeError("Piper 需要本机 sherpa-onnx 和中文小雅模型。可切换到本地语音。")
        samples, rate, _ = local.synthesize_array(text, speed=args.speed, apply_preset_shaping=False)
    else:
        if args.engine == "edge":
            if not args.allow_network:
                raise ValueError("Edge-TTS 需要本次联网授权")
            import asyncio
            try:
                data = asyncio.run(asyncio.wait_for(_edge(text, args.voice, args.speed), 90))
            except Exception:
                raise RuntimeError("Edge-TTS 未能生成有效音频，请检查网络和在线音色") from None
        elif args.engine == "voicevox":
            data = _voicevox(text, args.speed, args.speaker)
        else:
            raise ValueError("不支持的语音来源")
        import soundfile as sf
        with sf.SoundFile(io.BytesIO(data)) as audio:
            rate = audio.samplerate
            if not (8000 <= rate <= 96000 and 1 <= audio.channels <= 2 and .04 <= audio.frames/rate <= 600):
                raise ValueError("语音格式或长度超出播放范围")
            samples = audio.read(dtype="float32", always_2d=True).mean(axis=1)
    if (not math.isfinite(rate) or rate <= 0 or not .04 <= len(samples)/rate <= 600
            or not np.isfinite(samples).all() or np.max(np.abs(samples)) < .0005):
        raise ValueError("引擎没有返回有效的语音信号")
    output.parent.mkdir(parents=True, exist_ok=True)
    save_wav_pcm16(output, samples, rate, normalize_peak=None)
    samples, rate = load_wav_mono(output)
    if args.lip_sync_out:
        lip = extract_lip_sync_timeline(samples, rate, fps=args.fps)
        Path(args.lip_sync_out).write_text(json.dumps(lip, allow_nan=False), "utf8")
    return dict(ok=True, mode=args.engine, output_wav=str(output), lip_sync_json=args.lip_sync_out,
                metrics=extract_audio_metrics(samples, rate))
