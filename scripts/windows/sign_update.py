"""Sign a stable Windows release *after* all other signing. No network access."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import tomllib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "Pygmalion Studio/windows-x64/stable/v1"
MAX_FILE = 2_147_483_647


def version_from_tag(tag: str) -> str:
    if not re.fullmatch(r"v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)", tag):
        raise ValueError("Stable releases require a vMAJOR.MINOR.PATCH tag")
    version = tag[1:]
    cargo = tomllib.loads((ROOT / "native/studio/Cargo.toml").read_text(encoding="utf8"))
    iss = (ROOT / "desktop/studio-preview.iss").read_text(encoding="utf8")
    api = (ROOT / "api/handlers/handlers.go").read_text(encoding="utf8")
    core = (ROOT / "core/version.py").read_text(encoding="utf8")
    if (version != cargo["package"]["version"] or f"AppVersion={version}" not in iss.splitlines()
            or f'__version__ = "{version}"' not in core.splitlines()
            or f'const Version = "v{version}-go"' not in api.splitlines()):
        raise ValueError("Tag, native shell, installer, Python and local API versions must match")
    return version


def collect(directory: Path, version: str) -> list[dict]:
    prefix = f"Pygmalion-Studio-{version}-x64"
    found = {p.name for p in directory.iterdir() if p.suffix.lower() in {".exe", ".bin"}}
    expected = [f"{prefix}.exe", *(f"{prefix}-{i}.bin" for i in range(1, len(found)))]
    if set(expected) != found or not 2 <= len(found) <= 33:
        raise ValueError("Need exactly one matching installer and all numbered .bin slices")
    files = []
    for name in expected:
        path = directory / name
        size = path.stat().st_size
        if path.is_symlink() or not path.is_file() or not 0 < size <= MAX_FILE:
            raise ValueError(f"Invalid release asset: {name}")
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        files.append({"name": name, "size": size, "sha256": digest})
    return files


def sign(directory: Path, tag: str, seed: str, public: str) -> None:
    version = version_from_tag(tag)
    private = Ed25519PrivateKey.from_private_bytes(base64.b64decode(seed.strip(), validate=True))
    if private.public_key().public_bytes_raw() != base64.b64decode(public.strip(), validate=True):
        raise ValueError("Wrong release signing key")
    files = collect(directory, version)
    payload = json.dumps({"product": PRODUCT, "version": version, "files": files},
                         separators=(",", ":"), sort_keys=True).encode("ascii")
    signature = private.sign(payload)
    private.public_key().verify(signature, payload)
    envelope = {"payload": base64.b64encode(payload).decode("ascii"),
                "signature": base64.b64encode(signature).decode("ascii")}
    (directory / "SHA256SUMS.txt").write_text(
        "".join(f"{a['sha256']}  {a['name']}\n" for a in files), encoding="ascii")
    (directory / "pygmalion-stable.json").write_text(json.dumps(envelope), encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--dir", type=Path, required=True)
    args = parser.parse_args()
    sign(args.dir, args.tag, os.environ["PYGMALION_UPDATE_PRIVATE_KEY"],
         os.environ["PYGMALION_UPDATE_PUBLIC_KEY"])
