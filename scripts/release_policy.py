"""Fail-closed release inventory. This module never removes source or user data."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path, PurePosixPath

# Individually approved runtime assets, with upstream licenses recorded in NOTICE.
# User-configured engines are loaded from the user data directory at runtime.
MODEL_HASHES = {
    "face_detection_yunet_2023mar.onnx": "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "pose_landmarker.task": "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
    "face_landmarker.task": "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff",
    "pose_landmarker.task": "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a",
    "rembg/isnet-anime.onnx": "f15622d853e8260172812b657053460e20806f04b9e05147d49af7bed31a6e99",
}
OPTIONAL_MODEL_HASHES: dict[str, str] = {
    "schp.onnx": "871c9e209dc67d6be61c73dcc79cb49e638fcf5bbc35a19b4c7429eba0bfc046",
    "lama.onnx": "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6",
}
SAM2_RESOURCE_HASHES = {
    "vision_encoder_quantized.onnx": "8800fdd04b9045cb6060ba8962b83c78ce9bb0976da8f030afa073467a888524",
    "vision_encoder_quantized.onnx_data": "ea1f677596dc82cef0dc317d78135d892f4b26e20a4439f899aa58d84965b324",
    "prompt_encoder_mask_decoder.onnx": "874414704c5d686db7d206a35f6e15d26563d50c8c4468fccc6739bd7e491dcf",
    "prompt_encoder_mask_decoder.onnx_data": "e9874d900dd4134ed60eab1e97910327c2419e0b2954485d8fd6e7f1a1470f47",
    "config.json": "9813c595dfbbe73c6b40ed269a2d6252915f538b8cdef5955f48c79716414cce",
    "preprocessor_config.json": "240c886b428d36b63bbb51b0c17ad4d2668d83ba851a04f09880a2b93f0b7349",
    "processor_config.json": "17756f63e17f4e6a8af56dc28dabbddfa23401384b5b2e56367dc1c468db57a5",
    "LICENSE-SAM2.txt": "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4",
    "provenance.json": "d26f6b4dc56c97ad46b2c7b9fc76f69edef61776ddb787183047db07cd174f48",
}
SAM2_MODEL_HASHES = {"sam2/" + name: sha for name, sha in SAM2_RESOURCE_HASHES.items()}
OPTIONAL_MODEL_HASHES.update(SAM2_MODEL_HASHES)
ANIME_HEAD_RESOURCE_HASHES = {
    "anime-head.onnx": "85e7862ce5c241877b59e778c07f2d20685408ef39033f045e44448c28463a61",
    "anime-head.json": "a57c7307d536c21b02f9a46ae30a6da5c3aa18aeb9a0731562eeda7e6a536132",
    "LICENSE-anime-head.txt": "bd0eab5045709c3be3c38251f9076fa3893d19293c6c452d7f20b451fad7473a",
}
OPTIONAL_MODEL_HASHES.update(ANIME_HEAD_RESOURCE_HASHES)
FACE_MESH_RESOURCE_HASHES = {
    "face_landmark_478.onnx": "111795f8703cdeb6d0c68a9f3cc966a0f23f8786bb00f4577a11f461fc4276ac",
    "LICENSE-face478.txt": "5be6cf80c710a3ec4fc2c269119b00ba714c58acb3cb1e0225a86e3d0c37084b",
}
OPTIONAL_MODEL_HASHES.update(FACE_MESH_RESOURCE_HASHES)
_sd15 = json.loads((Path(__file__).resolve().parent.parent /
                    "core/segment_engine/sd15_manifest.json").read_text(encoding="utf-8"))
SD15_RESOURCE_HASHES = {_sd15["name"] + "/" + item["file"]: item["sha256"] for item in _sd15["files"]}
OPTIONAL_MODEL_HASHES.update(SD15_RESOURCE_HASHES)
_anime_body = json.loads((Path(__file__).resolve().parent.parent /
                          "core/segment_engine/anime_body_manifest.json").read_text(encoding="utf-8"))
ANIME_BODY_RESOURCE_HASHES = {
    _anime_body["name"] + "/" + item["file"]: item["sha256"] for item in _anime_body["files"]
}
OPTIONAL_MODEL_HASHES.update(ANIME_BODY_RESOURCE_HASHES)
ROOT_FILES = {
    ".gitkeep", "LICENSE", "NOTICE", "BUILD-INFO.json", "release-manifest.json",
    "live2d-api.exe", "face_tracker.exe", "onnxruntime.dll",
    "pygmalion-studio.exe",
}
APP_DIRS = {"core", "drivers", "live2d_builder", "llm_bridge", "prompts", "templates"}
APP_FILES = {
    "local_image_generator.py",
    "LICENSE",
    "scripts/studio_voice.py",
    "scripts/studio_segment_52.py",
    "scripts/studio_cloth_lining.py",
    "scripts/studio_build_deploy.py",
    "scripts/audit_native_motion.py",
    "scripts/studio_video_retarget.py",
    "scripts/face_video_tracker.py",
    "scripts/download_models.py",
    "scripts/windows/hashes.json",
}
FORBIDDEN_DIRS = {
    ".git", ".cache", ".pytest_cache", "__pycache__", "training", "datasets",
    "checkpoints", "experiments", "annotations", "logs", "output", "outputs",
    "node_modules", "tests", "web", "webui", "_next", "tauri",
}
APP_RESOURCES = {
    "core/segment_engine/sd15_manifest.json",
    "core/segment_engine/anime_body_manifest.json",
    "prompts/image_generation.md", "prompts/naming.md", "prompts/physics.md",
    "prompts/qa.md", "prompts/rigging.md", "prompts/split.md",
    "templates/cubism_params.md", "templates/export_rules.md", "templates/psd_structure.md",
}
FORBIDDEN_WEB_SUFFIXES = {".html", ".htm"}
OWN_TEXT = {".md", ".py", ".json", ".yaml", ".yml", ".toml", ".txt"}
ABSOLUTE_DEVELOPER_PATH = re.compile(
    r"(?i)(?:[c-z]:[\\/](?:users|codex1|documents|desktop|projects|work|workspace|杂物|前沿虚拟偶像)[\\/]|/Users/|/home/)"
)
SECRET = re.compile(r"(?:sk-[A-Za-z0-9_-]{24,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            value.update(chunk)
    return value.hexdigest()


def validate_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value)
    if path.is_absolute() or any(p in ("", ".", "..") for p in value.split("/")) or "\\" in value or ":" in value:
        raise ValueError("Release inventory contains an unsafe relative path")
    return path


def audit_release(root: Path, *, model_hashes: dict[str, str] | None = None,
                  require_models: bool = True) -> dict:
    """Validate an assembled tree without modifying it, then return its inventory."""
    root = root.resolve(strict=True)
    expected = MODEL_HASHES if model_hashes is None else model_hashes
    errors: list[str] = []
    inventory = []
    seen_models: set[str] = set()
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        name = rel.as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            errors.append(f"linked resource: {name}")
            continue
        if path.is_dir():
            continue
        parts = rel.parts
        if parts[0] not in {"python", "models"} and (
            path.suffix.lower() in FORBIDDEN_WEB_SUFFIXES
            or any(p.lower() in {"web", "webui", "_next", "tauri"} for p in parts)
            or path.name.lower() == "tauri.conf.json"
        ):
            errors.append(f"forbidden local web/tauri resource: {name}")
        if parts[0] == "models":
            asset = PurePosixPath(*parts[1:]).as_posix()
            approved = expected.get(asset) or OPTIONAL_MODEL_HASHES.get(asset)
            if not approved:
                errors.append(f"unapproved model resource: {name}")
            elif digest(path) != approved:
                errors.append(f"model digest mismatch: {name}")
            seen_models.add(asset)
        elif parts[0] == "app":
            app = parts[1:]
            app_rel = PurePosixPath(*app).as_posix() if app else ""
            if not app or (app[0] not in APP_DIRS and app_rel not in APP_FILES):
                errors.append(f"unapproved application resource: {name}")
            elif any(p.lower() in FORBIDDEN_DIRS for p in app) or path.name.startswith("test_"):
                errors.append(f"development resource: {name}")
            elif (PurePosixPath(*app).as_posix() not in APP_RESOURCES | APP_FILES
                  and not (app[0] in {"core", "drivers", "live2d_builder", "llm_bridge"}
                           and path.suffix == ".py")):
                errors.append(f"application data resource: {name}")
            elif path.suffix.lower() in OWN_TEXT:
                text = path.read_text(encoding="utf-8", errors="replace")
                if SECRET.search(text):
                    errors.append(f"credential-like content: {name}")
                # Generic documentation examples use environment variables.
                if ABSOLUTE_DEVELOPER_PATH.search(text):
                    errors.append(f"absolute workstation path: {name}")
        elif parts[0] != "python" and not (len(parts) == 1 and name in ROOT_FILES):
            errors.append(f"unapproved root resource: {name}")
        if name != "release-manifest.json":
            inventory.append({"path": name, "size": path.stat().st_size, "sha256": digest(path)})
    if require_models:
        errors.extend(f"missing runtime model: models/{n}" for n in sorted(set(expected) - seen_models))
    for group in (ANIME_HEAD_RESOURCE_HASHES, FACE_MESH_RESOURCE_HASHES,
                  SD15_RESOURCE_HASHES, SAM2_MODEL_HASHES, ANIME_BODY_RESOURCE_HASHES):
        if set(group) & seen_models:
            errors.extend(f"incomplete optional model bundle: models/{name}"
                          for name in sorted(set(group) - seen_models))
    if errors:
        raise ValueError("Release audit failed\n" + "\n".join(errors))
    return {"schema_version": 1, "files": inventory,
            "file_count": len(inventory), "total_bytes": sum(x["size"] for x in inventory),
            "models": sorted(seen_models), "status": "passed"}


def write_inventory(root: Path, **kwargs) -> dict:
    report = audit_release(root, **kwargs)
    (root / "release-manifest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    options = parser.parse_args()
    report = write_inventory(options.root)
    print(json.dumps({k: v for k, v in report.items() if k != "files"}))
