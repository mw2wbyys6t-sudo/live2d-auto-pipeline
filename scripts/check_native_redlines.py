#!/usr/bin/env python3
"""Static red-line, privacy, and zero-local-web compliance guard for Pygmalion Studio."""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
STUDIO = ROOT / "native" / "studio"
SRC = STUDIO / "src"
API_DIR = ROOT / "api"

NEW_P0_MODULES = (
    "compliance.rs",
    "i18n.rs",
    "workspace_store.rs",
    "layer_ir.rs",
    "face_capture.rs",
    "pet_center.rs",
    "voice_presets.rs",
    "window_state.rs",
    "library_hub.rs",
    "companion_chat.rs",
    "settings_center.rs",
    "splash.rs",
    "command_palette.rs",
    "pipeline_bridge.rs",
    "floating_pet.rs",
)

FORBIDDEN_BINARIES = (".moc3", ".cmo3", ".dll", ".pyd", "live2dcubismcore")
FORBIDDEN_PATTERNS = (
    re.compile(r"\beval\s*\("),
    re.compile(r"pickle\.loads\s*\("),
    re.compile(r"verify\s*=\s*False"),
    re.compile(r"danger_accept_invalid_certs"),
)
FORBIDDEN_BROWSER_OR_WEBVIEW = (
    re.compile(r"\b(?:xdg-open|webbrowser)\b"),
    re.compile(r"\b(?:tauri_runtime|wry|webview2)\b", re.IGNORECASE),
    re.compile(r'Command::new\s*\(\s*"(?:open|start|cmd)"\s*\).*http://'),
)
FORBIDDEN_LEGACY_PATHS = (
    "web",
    "api/webui",
    "desktop/tauri.conf.json",
    "desktop/src",
    "desktop/Cargo.toml",
)
FORBIDDEN_GO_WEB_PATTERNS = (
    re.compile(r'"live2d-api/webui"'),
    re.compile(r"\bwebui\.Dist\s*\("),
    re.compile(r'"text/html'),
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
    rust_files = sorted(SRC.glob("*.rs"))
    for path in rust_files:
        text = path.read_text(encoding="utf-8")
        prod = strip_tests(text)
        for pat in FORBIDDEN_PATTERNS:
            if pat.search(prod):
                errors.append(f"forbidden pattern {pat.pattern!r} in {path.relative_to(ROOT)}")
        for pat in FORBIDDEN_BROWSER_OR_WEBVIEW:
            if pat.search(prod):
                errors.append(f"forbidden browser/webview invocation {pat.pattern!r} in {path.relative_to(ROOT)}")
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

    # 4. Zero-Local-Web & Zero-Tauri permanent compliance gate
    for rel in FORBIDDEN_LEGACY_PATHS:
        if (ROOT / rel).exists():
            errors.append(f"legacy web/tauri path must not exist: {rel}")

    go_files = [p for p in sorted(API_DIR.rglob("*.go")) if not p.name.endswith("_test.go")]
    for go_path in go_files:
        text = go_path.read_text(encoding="utf-8", errors="replace")
        for pat in FORBIDDEN_GO_WEB_PATTERNS:
            if pat.search(text):
                errors.append(f"headless Go API must not serve web UI ({pat.pattern!r}) in {go_path.relative_to(ROOT)}")

    start_py = ROOT / "start.py"
    if start_py.is_file():
        start_text = start_py.read_text(encoding="utf-8", errors="replace")
        for forbidden in ("open_browser", "localhost:3000", "web/out", "npm"):
            if forbidden in start_text:
                errors.append(f"start.py must not launch web UI or browser ({forbidden!r})")

    if errors:
        print("RED-LINE CHECK FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"RED-LINE CHECK PASSED: {len(rust_files)} Rust files & {len(go_files)} Go files scanned, "
        f"0 forbidden binaries/patterns/non-loopback URLs, 0 local-web/Tauri artifacts, "
        f"{len(required_gates)}/{len(required_gates)} consent gates verified, "
        f"0 production .unwrap() in {len(NEW_P0_MODULES)} guarded native modules."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
