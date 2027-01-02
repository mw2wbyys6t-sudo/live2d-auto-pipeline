from pathlib import Path

import pytest

from scripts.release_policy import audit_release, digest, validate_relative, write_inventory
from scripts import release_policy


def write(root, relative, data=b"ok"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_checked_in_sam2_resources_match_release_policy():
    root = Path(__file__).resolve().parents[1] / "models" / "sam2"
    for name in ("config.json", "preprocessor_config.json", "processor_config.json",
                 "LICENSE-SAM2.txt", "provenance.json"):
        assert digest(root / name) == release_policy.SAM2_RESOURCE_HASHES[name]


def test_only_explicit_approved_models_are_allowed(tmp_path):
    good = write(tmp_path, "models/parser.onnx")
    expected = {"parser.onnx": digest(good)}
    assert audit_release(tmp_path, model_hashes=expected)["models"] == ["parser.onnx"]
    write(tmp_path, "models/unapproved/model.onnx")
    with pytest.raises(ValueError, match="unapproved model"):
        audit_release(tmp_path, model_hashes=expected)


@pytest.mark.parametrize("group", [release_policy.ANIME_HEAD_RESOURCE_HASHES,
                                   release_policy.FACE_MESH_RESOURCE_HASHES,
                                   release_policy.SD15_RESOURCE_HASHES,
                                   release_policy.ANIME_BODY_RESOURCE_HASHES])
def test_optional_groups_require_licenses_and_complete_payloads(tmp_path, group, monkeypatch):
    for name in group:
        if "license" in name.lower():
            continue
        path = write(tmp_path, "models/" + name)
        monkeypatch.setitem(release_policy.OPTIONAL_MODEL_HASHES, name, digest(path))
    with pytest.raises(ValueError, match="incomplete optional model bundle"):
        audit_release(tmp_path, model_hashes={})
    for name in group:
        if "license" in name.lower():
            path = write(tmp_path, "models/" + name)
            monkeypatch.setitem(release_policy.OPTIONAL_MODEL_HASHES, name, digest(path))
    assert audit_release(tmp_path, model_hashes={})["models"] == sorted(group)


@pytest.mark.parametrize("omitted", sorted(release_policy.ANIME_BODY_RESOURCE_HASHES))
def test_anime_body_requires_every_file_and_preserves_rejected_input(tmp_path, omitted, monkeypatch):
    paths = []
    for name in release_policy.ANIME_BODY_RESOURCE_HASHES:
        if name == omitted:
            continue
        path = write(tmp_path, "models/" + name)
        paths.append(path)
        monkeypatch.setitem(release_policy.OPTIONAL_MODEL_HASHES, name, digest(path))
    with pytest.raises(ValueError, match="incomplete optional model bundle"):
        audit_release(tmp_path, model_hashes={}, require_models=False)
    assert all(p.read_bytes() == b"ok" for p in paths)


def test_hash_mismatch_and_missing_resources_fail(tmp_path):
    write(tmp_path, "models/parser.onnx")
    with pytest.raises(ValueError, match="digest mismatch"):
        audit_release(tmp_path, model_hashes={"parser.onnx": "0" * 64})
    with pytest.raises(ValueError, match="missing runtime"):
        audit_release(tmp_path, model_hashes={"absent.onnx": "0" * 64})


@pytest.mark.parametrize("name", ["app/core/logs/old.log", "app/core/test_private.py",
                                 "app/core/data.pt", "app/core/reference.zip",
                                 "app/drivers/user.model3.json", "app/core/.env",
                                 "app/prompts/private.md", "historical.png"])
def test_development_assets_fail_without_deleting_them(tmp_path, name):
    path = write(tmp_path, name)
    with pytest.raises(ValueError):
        audit_release(tmp_path, model_hashes={})
    assert path.exists()


@pytest.mark.parametrize("value", ["../a", "a/../b", "/abs", "C:/private", "a\\b", "a//b"])
def test_unsafe_inventory_paths_fail(value):
    with pytest.raises(ValueError):
        validate_relative(value)


def test_inventory_is_content_addressed_and_excludes_itself(tmp_path):
    write(tmp_path, "app/core/module.py", b"# ordinary source\n")
    first = write_inventory(tmp_path, model_hashes={})
    second = audit_release(tmp_path, model_hashes={})
    assert first == second
    assert first["file_count"] == 1
    assert (tmp_path / "release-manifest.json").is_file()


@pytest.mark.parametrize("text", [b"path = 'C:/Users/Example/picture.png'",
                                  b"key = 'sk-" + b"A" * 30 + b"'"])
def test_own_source_is_scanned_for_workstation_paths_and_credentials(tmp_path, text):
    write(tmp_path, "app/core/settings.py", text)
    with pytest.raises(ValueError):
        audit_release(tmp_path, model_hashes={})


def test_allowlisted_scripts_pass_and_unapproved_scripts_fail(tmp_path):
    write(tmp_path, "app/scripts/studio_voice.py", b"# voice bridge\n")
    write(tmp_path, "app/scripts/studio_segment_52.py", b"# segment bridge\n")
    write(tmp_path, "app/scripts/face_video_tracker.py", b"# tracker\n")
    write(tmp_path, "app/scripts/studio_video_retarget.py", b"# video retarget\n")
    write(tmp_path, "app/scripts/face_video_tracker.py", b"# video face tracker\n")
    write(tmp_path, "app/scripts/studio_cloth_lining.py", b"# cloth lining\n")
    write(tmp_path, "app/scripts/download_models.py", b"# model downloader\n")
    write(tmp_path, "app/scripts/windows/hashes.json", b"{}\n")
    report = audit_release(tmp_path, model_hashes={})
    assert report["status"] == "passed"
    assert report["file_count"] == 7

    write(tmp_path, "app/scripts/private_experiment.py", b"# unapproved\n")
    with pytest.raises(ValueError, match="unapproved application resource"):
        audit_release(tmp_path, model_hashes={})


@pytest.mark.parametrize("bad_rel", [
    "studio.html",
    "index.html",
    "_next/static/app.js",
    "webui/dist/index.html",
    "tauri.conf.json",
    "app/core/preview.html",
])
def test_web_and_tauri_artifacts_fail_closed(tmp_path, bad_rel):
    write(tmp_path, bad_rel, b"<html></html>")
    with pytest.raises(ValueError, match="forbidden local web/tauri resource"):
        audit_release(tmp_path, model_hashes={})
