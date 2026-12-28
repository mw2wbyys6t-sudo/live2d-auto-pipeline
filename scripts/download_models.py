#!/usr/bin/env python3
"""
Download AI models for Pygmalion Studio.
Usage:
    python scripts/download_models.py --model rembg      # rembg background removal
    python scripts/download_models.py --model isnet      # ISNet foreground segmentation
    python scripts/download_models.py --model face        # YuNet face detector (self_split)
    python scripts/download_models.py --model clip       # CLIP character embeddings
    python scripts/download_models.py --model all        # All models
"""

import os
import sys
import argparse
from pathlib import Path


PROJECT_ROOT = Path(__file__).parent.parent.resolve()
MODELS_DIR = PROJECT_ROOT / "assets" / "models"


def download_rembg():
    """Download rembg background removal model."""
    print("📦 Downloading rembg model...")
    try:
        from rembg import new_session
        session = new_session("u2net")
        print("✓ rembg model ready")
    except Exception as e:
        print(f"⚠ rembg download failed: {e}")
        print("  Will use fallback background removal")


def download_isnet():
    """Download ISNet anime segmentation model."""
    print("📦 Downloading ISNet anime-segmentation model...")
    try:
        from huggingface_hub import hf_hub_download
        path = hf_hub_download(
            repo_id="skytnt/anime-segmentation",
            filename="isnetis.onnx",
            local_dir=str(MODELS_DIR / "isnet"),
        )
        print(f"✓ ISNet model saved to {path}")
    except ImportError:
        print("⚠ huggingface_hub not installed, skipping ISNet")
        print("  Install with: pip install huggingface-hub")
    except Exception as e:
        print(f"⚠ ISNet download failed: {e}")


def download_clip():
    """Download CLIP model for character embeddings."""
    print("📦 Downloading CLIP model (for character consistency)...")
    try:
        import torch
        from transformers import CLIPModel, CLIPProcessor
        model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
        processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
        print("✓ CLIP model ready")
    except ImportError:
        print("⚠ torch/transformers not installed, skipping CLIP")
        print("  Install with: pip install torch transformers")
    except Exception as e:
        print(f"⚠ CLIP download failed: {e}")


def download_face():
    """Download the YuNet face detector (OpenCV Zoo, Apache-2.0) used by self_split.

    与 ``scripts/windows/hashes.json`` 里的 ``yunet-onnx`` 固定哈希一致：下完就校验，
    哈希不符直接删掉并报错，避免把"看起来能用"的错文件放进模型目录。
    权重不入库，放在 ``assets/models/face/``（自研拆分按需读取）。
    """
    import hashlib

    import urllib.request

    name = "face_detection_yunet_2023mar.onnx"
    url = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
           "face_detection_yunet/" + name)
    expected = _pinned_hash("yunet-onnx")
    target_dir = MODELS_DIR / "face"
    target = target_dir / name
    print("📦 Downloading YuNet face detector (OpenCV Zoo, Apache-2.0)...")
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, target)
    except Exception as exc:
        print(f"⚠ YuNet download failed: {exc}")
        print(f"  Manual: curl -L {url} -o {target}")
        return
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if expected and digest != expected:
        target.unlink(missing_ok=True)
        print(f"⚠ YuNet hash mismatch (got {digest[:12]}…, want {expected[:12]}…); removed")
        return
    print(f"✓ YuNet saved to {target} (sha256 {digest[:12]}…)")


def _pinned_hash(key: str) -> str:
    """读取 ``scripts/windows/hashes.json`` 里的固定哈希（读不到就跳过校验）。"""
    import json
    path = PROJECT_ROOT / "scripts" / "windows" / "hashes.json"
    try:
        return str(json.loads(path.read_text()).get(key, ""))
    except Exception:
        return ""


def _download_checked(url: str, target: Path, expected_sha256: str = "") -> str:
    """下载单个文件并做可选 SHA256 校验（不匹配即删除并抛出异常）。"""
    import hashlib
    import urllib.request

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    try:
        urllib.request.urlretrieve(url, tmp)
        h = hashlib.sha256()
        with tmp.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        digest = h.hexdigest()
        if expected_sha256 and digest != expected_sha256:
            tmp.unlink(missing_ok=True)
            raise ValueError(
                f"SHA256 mismatch for {target.name}: got {digest[:16]}…, want {expected_sha256[:16]}…"
            )
        tmp.replace(target)
        return digest
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def download_tts(variant: str = "kokoro"):
    """Download local offline neural TTS models (Apache-2.0 Kokoro v1.1 or MIT Piper ZH).

    * ``kokoro``: ``kokoro-multi-lang-v1_1`` (Apache-2.0, 103 Chinese+English speakers, FP32, ~347 MB)
    * ``piper``: ``vits-piper-zh_CN-xiao_ya-medium`` (MIT, lightweight Chinese voice, ~57 MB)
    """
    import tarfile

    specs = {
        "kokoro": (
            "kokoro-multi-lang-v1_1.tar.bz2",
            "kokoro-multi-lang-v1_1",
            "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/kokoro-multi-lang-v1_1.tar.bz2",
            "kokoro-multi-lang-v1_1-tar",
            "Apache-2.0 (103 ZH/EN voices, FP32)",
        ),
        "piper": (
            "vits-piper-zh_CN-xiao_ya-medium.tar.bz2",
            "vits-piper-zh_CN-xiao_ya-medium",
            "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-zh_CN-xiao_ya-medium.tar.bz2",
            "piper-zh-xiaoya-tar",
            "MIT (Chinese female voice)",
        ),
    }
    tar_name, folder_name, url, hash_key, license_note = specs[variant]
    tts_root = MODELS_DIR / "tts"
    target_dir = tts_root / folder_name
    if target_dir.is_dir() and any(target_dir.glob("*.onnx")):
        print(f"✓ TTS model already ready at {target_dir}")
        return
    print(f"📦 Downloading local TTS ({folder_name}, {license_note})...")
    archive = tts_root / tar_name
    try:
        digest = _download_checked(url, archive, _pinned_hash(hash_key))
        with tarfile.open(archive, "r:bz2") as tf:
            # 防路径穿越校验
            for member in tf.getmembers():
                dest = (tts_root / member.name).resolve()
                if not str(dest).startswith(str(tts_root.resolve())):
                    raise ValueError(f"Unsafe tar member path: {member.name}")
            tf.extractall(tts_root, filter="data")
        archive.unlink(missing_ok=True)
        print(f"✓ TTS model extracted to {target_dir} (archive sha256 {digest})")
    except Exception as exc:
        archive.unlink(missing_ok=True)
        print(f"⚠ TTS model download failed: {exc}")


def download_voice_clone():
    """Download OpenVoice V2 ONNX speaker encoder & tone color converter (MIT, ~125 MB).

    Source: https://huggingface.co/Miyauel/openvoice-v2-onnx
    Upstream weights: myshell-ai/OpenVoiceV2@f36e7ed (MIT License, commercial use allowed).
    """
    base_url = "https://huggingface.co/Miyauel/openvoice-v2-onnx/resolve/main/"
    target_dir = MODELS_DIR / "voice_clone" / "openvoice_v2"
    files = (
        ("tone_encoder.onnx", "openvoice-v2-encoder"),
        ("tone_converter.onnx", "openvoice-v2-converter"),
        ("openvoice.json", ""),
        ("LICENSE", ""),
    )
    print("📦 Downloading OpenVoice V2 ONNX voice cloning weights (MIT, ~125 MB)...")
    try:
        for fname, hash_key in files:
            dest = target_dir / fname
            expected = _pinned_hash(hash_key) if hash_key else ""
            if dest.is_file() and expected:
                import hashlib
                cur = hashlib.sha256(dest.read_bytes()).hexdigest()
                if cur == expected:
                    print(f"  ✓ {fname} verified (sha256 {cur[:12]}…)")
                    continue
            digest = _download_checked(base_url + fname, dest, expected)
            print(f"  ✓ {fname} saved (sha256 {digest[:12]}…)")
        print(f"✓ OpenVoice V2 ONNX ready at {target_dir}")
    except Exception as exc:
        print(f"⚠ OpenVoice V2 ONNX download failed: {exc}")


def main():
    parser = argparse.ArgumentParser(description="Download AI models")
    parser.add_argument(
        "--model",
        choices=["rembg", "isnet", "face", "clip", "tts", "tts-piper", "voice-clone", "all"],
        default="all",
        help="Which model to download",
    )
    args = parser.parse_args()

    print("🎭 Pygmalion Studio - Model Downloader\n")
    print(f"Models directory: {MODELS_DIR}\n")

    if args.model in ("rembg", "all"):
        download_rembg()
        print()
    if args.model in ("isnet", "all"):
        download_isnet()
        print()
    if args.model in ("face", "all"):
        download_face()
        print()
    if args.model in ("clip", "all"):
        download_clip()
        print()
    if args.model == "tts":
        download_tts("kokoro")
        print()
    if args.model == "tts-piper":
        download_tts("piper")
        print()
    if args.model == "voice-clone":
        download_voice_clone()
        print()

    print("\n✅ Done!")


if __name__ == "__main__":
    main()
