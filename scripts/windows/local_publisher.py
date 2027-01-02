"""Local Windows release signing. Requires pywin32 and cryptography.

The signing seed stays under DPAPI CurrentUser outside the repository.
Only the public part is printed. Initialization never replaces an existing key.
"""
from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path


def identity(initialize: bool):
    import win32crypt
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    root = Path(os.environ["LOCALAPPDATA"]) / "PygmalionStudio-Publisher"
    target = root / "stable-v1.dpapi"
    if initialize and not target.exists():
        root.mkdir(parents=True, exist_ok=True)
        private = Ed25519PrivateKey.generate()
        encrypted = win32crypt.CryptProtectData(
            private.private_bytes_raw(), "Pygmalion Windows stable channel", None, None, None, 1)
        with target.open("xb") as writer:
            writer.write(encrypted)
    if not target.is_file():
        raise RuntimeError("No signing identity for this Windows user. Do not rotate an existing channel.")
    _, seed = win32crypt.CryptUnprotectData(target.read_bytes(), None, None, None, 1)
    private = Ed25519PrivateKey.from_private_bytes(seed)
    public = base64.b64encode(private.public_key().public_bytes_raw()).decode("ascii")
    return private, public


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "public", "sign"])
    parser.add_argument("--tag")
    parser.add_argument("--dir", type=Path)
    args = parser.parse_args()
    key, public = identity(args.action == "init")
    if args.action == "sign":
        if not args.tag or not args.dir:
            parser.error("sign needs --tag and --dir")
        if os.environ.get("PYGMALION_UPDATE_PUBLIC_KEY") != public:
            parser.error("Set PYGMALION_UPDATE_PUBLIC_KEY to the same public key used for the build")
        from sign_update import sign
        sign(args.dir, args.tag, base64.b64encode(key.private_bytes_raw()).decode("ascii"), public)
    else:
        print(public)


if __name__ == "__main__":
    main()
