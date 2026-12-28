#!/usr/bin/env python3
"""Static red-line & privacy guard for native/studio (honest check, not provemark_guard)."""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STUDIO = ROOT / "native" / "studio"
SRC = STUDIO / "src"

NEW_P0_MODULES = (
    "compliance.rs",
    "i18n.rs",
    "workspace_store.rs",
    "layer_ir.rs",
    "face_capture.rs",
    "pet_center.rs",
    "voice_presets.rs",
)

FORBIDDEN_BINARIES = (".moc3", ".cmo3", ".dll", ".pyd", "live2dcubismcore")
FORBIDDEN_PATTERNS = (
    re.compile(r"\beval\s*\("),
    re.compile(r"pickle\.loads\s*\("),
    re.compile(r"verify\s*=\s*False"),
    re.compile(r"danger_accept_invalid_certs"),
)
URL_RE = re.compile(r"http://([^\s\"'/:#)]+)")


def strip_tests(code: str) -> str:
    idx = code.find("#[cfg(test)]")
    return code[:idx] if idx != -1 else code


def main() -> int:
    errors: list[str] = []

    # 1. No proprietary Cubism / moc3 binaries bundled in native/studio
    for path in STUDIO.rglob("*"):
        if "target" in path.parts or not path.is_file():
            continue
        low = path.name.lower()
        if any(low.endswith(ext) or (ext in low and ext == "live2dcubismcore") for ext in FORBIDDEN_BINARIES):
            errors.append(f"forbidden binary in native/studio: {path.relative_to(ROOT)}")

    # 2. Scan Rust source files
    for path in sorted(SRC.glob("*.rs")):
        text = path.read_text(encoding="utf-8")
        prod = strip_tests(text)
        for pat in FORBIDDEN_PATTERNS:
            if pat.search(prod):
                errors.append(f"forbidden pattern {pat.pattern!r} in {path.relative_to(ROOT)}")
        for m in URL_RE.finditer(prod):
            host = m.group(1)
            if host not in ("127.0.0.1", "localhost"):
                errors.append(f"non-loopback http:// host {host!r} in {path.relative_to(ROOT)}")
        if path.name in NEW_P0_MODULES and ".unwrap(" in prod:
            errors.append(f"production .unwrap() found in new P0 module {path.relative_to(ROOT)}")

    # 3. Verify explicit consent checks exist in expected modules
    required_gates = (
        ("face_capture.rs", "camera_local_consent"),
        ("runtime_tools.rs", "mic_local_consent"),
        ("rig.rs", "allow_experimental_moc3"),
        ("pet_center.rs", "allow_network_tts"),
        ("pet_center.rs", "voice_cloning_ownership_consent"),
    )
    for fname, token in required_gates:
        fpath = SRC / fname
        if not fpath.exists() or token not in fpath.read_text(encoding="utf-8"):
            errors.append(f"missing consent gate {token!r} in {fname}")

    if errors:
        print("RED-LINE CHECK FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"RED-LINE CHECK PASSED: {len(list(SRC.glob('*.rs')))} Rust files scanned, "
        f"0 forbidden binaries/patterns/non-loopback URLs, {len(required_gates)}/{len(required_gates)} consent gates verified, "
        f"0 production .unwrap() in {len(NEW_P0_MODULES)} new P0 modules."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
