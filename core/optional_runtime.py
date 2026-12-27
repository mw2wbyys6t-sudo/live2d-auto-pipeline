"""Activate application-owned optional dependencies without changing Python itself."""
from __future__ import annotations

import os
import sys
from pathlib import Path


def package_directory(group: str) -> Path | None:
    if group == "diffusion" and os.environ.get("LIVE2D_DIFFUSION_PACKAGES"):
        return Path(os.environ["LIVE2D_DIFFUSION_PACKAGES"]).expanduser().resolve()
    data = (os.environ.get("LIVE2D_OPTIONAL_DATA_DIR", "").strip()
            or os.environ.get("LIVE2D_DATA_DIR", "").strip())
    folder = "diffusion" if group == "diffusion" else "common"
    user = Path(data).resolve() / "capabilities" / folder / "site-packages" if data else None
    if group == "diffusion":
        # An interrupted download may leave a directory without its packages.
        # Prefer an installed GPU stack, otherwise use the offline CPU edition.
        embedded = Path(sys.executable).resolve().parent / "Lib" / "diffusion-packages"
        required = ("torch", "torchvision", "diffusers", "transformers", "accelerate", "safetensors")
        if embedded.is_dir() and not (user and all((user / p / "__init__.py").is_file() for p in required)):
            return embedded
    return user


def activate(group: str) -> Path | None:
    directory = package_directory(group)
    if directory is not None and directory.is_dir():
        path = str(directory)
        if path not in sys.path:
            if group == "diffusion":
                sys.path.insert(0, path)
            else:
                sys.path.append(path)
    return directory
