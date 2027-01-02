"""Assemble the current app with a validated local Windows runtime seed.

The seed is never edited. Only immutable model weights are hard-linked. The shell
is supplied to ISCC separately via /DStudioShell. No install or upload occurs.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import build_desktop_bundle as builder
from scripts import release_policy as policy


def prepare(seed: Path, dest: Path, repair: dict[str, str]) -> dict:
    manifest = seed / "release-manifest.json"
    data = json.loads(manifest.read_text(encoding="utf8"))
    if data.get("status") != "passed" or data.get("file_count") != len(data["files"]):
        raise ValueError("Expected audited runtime inventory")
    if seed.is_relative_to(dest) or dest.is_relative_to(seed):
        raise ValueError("Keep the staging tree separate from the seed")
    assets = {**policy.MODEL_HASHES, **policy.OPTIONAL_MODEL_HASHES}
    resources = {}
    for item in data["files"]:
        rel = item["path"]
        name = policy.validate_relative(rel)
        if name.parts[0] == "models":
            approved = assets.get(rel.removeprefix("models/"))
            if not approved:
                continue
            if approved != item["sha256"]:
                raise ValueError(f"Model hash not approved: {rel}")
        elif name.parts[0] != "python" and rel not in ("onnxruntime.dll", "face_tracker.exe"):
            continue
        if rel in resources:
            raise ValueError(f"Duplicate resource {rel}")
        resources[rel] = item
    # Allow a new required model when upgrading a known, older inventory.
    # New executables and unhashed resources cannot be added via repair_map.
    for name, digest in policy.MODEL_HASHES.items():
        rel = "models/" + name
        if rel not in resources and rel in repair:
            resources[rel] = {"size": Path(repair[rel]).stat().st_size, "sha256": digest}
    for name in ["python/python.exe", "onnxruntime.dll", "face_tracker.exe",
                 *("models/" + n for n in policy.MODEL_HASHES)]:
        if name not in resources:
            raise ValueError(f"Runtime inventory is missing {name}")
    dest.mkdir(parents=True, exist_ok=False)
    parents = {dest / Path(rel).parent for rel in resources}
    for parent in parents:
        parent.mkdir(parents=True, exist_ok=True)

    def materialize(pair):
        rel, expected = pair
        src = Path(repair[rel]) if rel in repair else seed / rel
        target = dest / rel
        if src.is_symlink() or not src.is_file() or src.stat().st_size != expected["size"]:
            raise ValueError(f"Missing runtime resource or invalid size: {rel}")
        if policy.digest(src) != expected["sha256"]:
            raise ValueError(f"Runtime resource failed digest check: {rel}")
        if rel.startswith("models/"):
            os.link(src, target)
        else:
            shutil.copyfile(src, target)

    with ThreadPoolExecutor(max_workers=6) as workers:
        list(workers.map(materialize, resources.items()))
    print(f"Staged {len(resources)} pinned runtime files from existing bytes", flush=True)
    return {"seed_inventory_sha256": policy.digest(manifest),
            "files_recovered": sum(k in resources for k in repair),
            "runtime_files": len(resources)}


def assemble(dest: Path, go: Path, seed_info: dict) -> None:
    if not go.is_file() or go.is_symlink():
        raise ValueError("A freshly built Go engine is required")
    builder.copy_app_tree(dest / "app")
    builder.copy_license_bundle(dest)
    builder.copy_binary(go, dest / "live2d-api.exe", "Go engine")
    if policy.digest(dest / "live2d-api.exe") != policy.digest(go):
        raise ValueError("Engine copy failed")
    smoke = builder.smoke_test(dest)
    if not smoke.get("ort_providers"):
        raise ValueError("Must pass bundled interpreter smoke test on Windows")
    info = {
        "product": "Pygmalion Studio",
        "version": tomllib.loads((ROOT / "native/studio/Cargo.toml").read_text(encoding="utf8"))["package"]["version"],
        "native_headless_engine": {"go_sha256": policy.digest(go), "embedded_web_ui": False},
        "ort_providers": smoke["ort_providers"],
        "runtime_seed": seed_info,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **builder.source_provenance(),
    }
    (dest / "BUILD-INFO.json").write_text(json.dumps(info, indent=2), encoding="utf8")
    inventory = policy.write_inventory(dest)
    print(f"Ready for ISCC /DStudioBundle={dest} ({inventory['file_count']} resources)")


def refresh_app(dest: Path) -> None:
    """Refresh only project code in an audited, private candidate. No runtime rewriting."""
    dest = dest.resolve(strict=True)
    manifest = dest / "release-manifest.json"
    previous = json.loads(manifest.read_text(encoding="utf8"))
    info = json.loads((dest / "BUILD-INFO.json").read_text(encoding="utf8"))
    if (previous.get("status") != "passed" or not info.get("runtime_seed")
            or previous["file_count"] != len(previous["files"])
            or info["version"] != tomllib.loads(
                (ROOT / "native/studio/Cargo.toml").read_text(encoding="utf8"))["package"]["version"]):
        raise ValueError("Expected an audited candidate of this version")
    old = {r["path"]: r for r in previous["files"] if r["path"].startswith("app/")}
    if any((dest / policy.validate_relative(path)).resolve() != dest / path
           or policy.digest(dest / path) != record["sha256"] for path, record in old.items()):
        raise ValueError("Candidate app was changed outside this staging tool")
    with tempfile.TemporaryDirectory(prefix="studio-stage-source-", dir=dest.parent) as folder:
        temp = Path(folder)
        builder.copy_app_tree(temp / "app")
        fresh = policy.audit_release(temp, require_models=False)["files"]
        source = {r["path"]: r for r in fresh}
        if set(old) - set(source):
            raise ValueError("Stale application files detected, assemble into a new directory")
        changes = [name for name, record in source.items() if old.get(name) != record]
        for name in changes:
            path = dest / name
            if path.resolve() != path or (name not in old and path.exists()):
                raise ValueError(f"Unexpected candidate destination: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            os.replace(temp / name, path)
            if policy.digest(path) != source[name]["sha256"]:
                raise ValueError(f"Failed readback: {name}")
        previous["files"] = sorted([r for r in previous["files"] if r["path"] not in old] + fresh,
                                   key=lambda item: item["path"])
        previous["file_count"] = len(previous["files"])
        previous["total_bytes"] = sum(r["size"] for r in previous["files"])
        staged = temp / manifest.name
        staged.write_text(json.dumps(previous, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        os.replace(staged, manifest)
    print(f"Refreshed {len(changes)} of {len(source)} checked application files", changes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--go-exe", type=Path)
    parser.add_argument("--refresh-app", action="store_true", help="Refresh only audited application sources")
    parser.add_argument("--repair-map", type=Path, help="Optional local {relative_path: identical_file} mapping")
    args = parser.parse_args()
    if args.refresh_app:
        if args.seed or args.go_exe or args.repair_map:
            parser.error("Refresh uses only --dest")
        refresh_app(args.dest)
        return
    if not args.seed or not args.go_exe:
        parser.error("New assemblies require --seed and --go-exe")
    repair = json.loads(args.repair_map.read_text(encoding="utf8")) if args.repair_map else {}
    dest = args.dest.resolve()
    info = prepare(args.seed.resolve(strict=True), dest, repair)
    assemble(dest, args.go_exe, info)


if __name__ == "__main__":
    main()
