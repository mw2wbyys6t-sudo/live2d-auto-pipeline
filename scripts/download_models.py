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


def main():
    parser = argparse.ArgumentParser(description="Download AI models")
    parser.add_argument("--model", choices=["rembg", "isnet", "face", "clip", "all"],
                       default="all", help="Which model to download")
    args = parser.parse_args()

    print(f"🎭 Pygmalion Studio - Model Downloader\n")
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

    print("\n✅ Done!")


if __name__ == "__main__":
    main()
