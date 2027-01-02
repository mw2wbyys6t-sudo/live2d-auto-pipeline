"""Source identifiers and staged binary identifiers remain independent."""
import hashlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest


spec = importlib.util.spec_from_file_location(
    "bundle_provenance", Path(__file__).with_name("build_desktop_bundle.py"))
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def write(root, relative, content):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def source_tree(root, *, reverse=False):
    files = {
        "native/studio/Cargo.toml": '[package]\nname = "studio"\nversion = "0.10.13"\n[dependencies]\n',
        "native/studio/Cargo.lock": '# locked\n',
        "native/studio/src/main.rs": 'mod nested;\nfn main() {}\n',
        "native/studio/src/nested/mod.rs": 'pub fn run() {}\n',
        "desktop/studio-preview.iss": '#define MyAppVersion "0.10.13"\n',
    }
    for name in sorted(files, reverse=reverse):
        write(root, name, files[name])
    return files


def test_native_source_identifies_exact_files_and_version(tmp_path):
    expected = source_tree(tmp_path)
    record = bundle.native_source_provenance(tmp_path)
    assert record["algorithm"] == "sha256" and record["expected_version"] == "0.10.13"
    assert record["file_count"] == len(expected)
    assert record["files"] == {name: hashlib.sha256((tmp_path / name).read_bytes()).hexdigest()
                               for name in expected}
    canonical = json.dumps(record["files"], ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    assert record["sha256"] == hashlib.sha256(canonical).hexdigest()
    assert all(not Path(name).is_absolute() and "\\" not in name for name in record["files"])


def test_native_source_is_deterministic_across_creation_order_and_roots(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    source_tree(first)
    source_tree(second, reverse=True)
    assert bundle.native_source_provenance(first) == bundle.native_source_provenance(second)
    assert list(bundle.native_source_provenance(first)["files"]) == sorted(
        bundle.native_source_provenance(first)["files"])


def test_native_source_digest_changes_with_source_content(tmp_path):
    source_tree(tmp_path)
    before = bundle.native_source_provenance(tmp_path)
    write(tmp_path, "native/studio/src/nested/mod.rs", "pub fn run() { println!(\"changed\"); }\n")
    after = bundle.native_source_provenance(tmp_path)
    changed = [name for name in before["files"] if before["files"][name] != after["files"][name]]
    assert changed == ["native/studio/src/nested/mod.rs"]
    assert before["sha256"] != after["sha256"]


def test_native_source_hashes_line_endings_as_actual_bytes(tmp_path):
    source_tree(tmp_path)
    main = tmp_path / "native/studio/src/main.rs"
    main.write_bytes(b"fn main() {}\n")
    first = bundle.native_source_provenance(tmp_path)
    main.write_bytes(b"fn main() {}\r\n")
    second = bundle.native_source_provenance(tmp_path)
    assert first["files"]["native/studio/src/main.rs"] != second["files"]["native/studio/src/main.rs"]
    assert first["sha256"] != second["sha256"]


def test_native_source_digest_tracks_paths_and_excludes_unrelated_assets(tmp_path):
    source_tree(tmp_path)
    before = bundle.native_source_provenance(tmp_path)
    for name in ("native/studio/target/debug/private.rs", ".cache/native.rs",
                 "models/private.rs", "acceptance/private.png", "private.rs",
                 "native/studio/src/private.png", "native/studio/src/private.json"):
        write(tmp_path, name, "private\n")
    assert bundle.native_source_provenance(tmp_path) == before
    (tmp_path / "native/studio/src/nested/mod.rs").rename(tmp_path / "native/studio/src/nested/renamed.rs")
    assert bundle.native_source_provenance(tmp_path)["sha256"] != before["sha256"]


def test_missing_or_unversioned_native_source_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="source tree"):
        bundle.native_source_provenance(tmp_path)
    source_tree(tmp_path)
    write(tmp_path, "native/studio/Cargo.toml", '[package]\nversion.workspace = true\n')
    with pytest.raises(ValueError, match="package version"):
        bundle.native_source_provenance(tmp_path)


def test_linked_native_source_is_rejected(tmp_path):
    source_tree(tmp_path)
    original = Path.is_symlink
    with patch.object(Path, "is_symlink", lambda path: path.name == "main.rs" or original(path)):
        with pytest.raises(ValueError, match="Linked native source"):
            bundle.native_source_provenance(tmp_path)


def test_source_record_survives_unavailable_git(tmp_path):
    source_tree(tmp_path)
    with patch.object(bundle, "ROOT", tmp_path), patch.object(
            bundle.subprocess, "run", return_value=SimpleNamespace(returncode=1, stdout="")):
        record = bundle.source_provenance()
    assert set(record) == {"native_source"}
    assert record["native_source"] == bundle.native_source_provenance(tmp_path)


def test_existing_git_fields_are_preserved(tmp_path):
    source_tree(tmp_path)
    responses = [SimpleNamespace(returncode=0, stdout=value)
                 for value in ("f" * 40, "v0.10.12-dirty", " M native/studio/src/main.rs")]
    with patch.object(bundle, "ROOT", tmp_path), patch.object(bundle.subprocess, "run", side_effect=responses):
        record = bundle.source_provenance()
    assert record["git_commit"] == "f" * 40 and record["git_describe"] == "v0.10.12-dirty"
    assert record["git_dirty"] is True and record["native_source"]["expected_version"] == "0.10.13"


def test_actual_shell_has_independent_hash_and_no_source_attestation(tmp_path):
    empty = bundle.native_shell_provenance(tmp_path)
    assert empty == {"path": "pygmalion-studio.exe", "present": False, "build_source_verified": False}
    shell = tmp_path / "pygmalion-studio.exe"
    shell.write_bytes(b"previously compiled binary")
    old = bundle.native_shell_provenance(tmp_path)
    assert old["sha256"] == hashlib.sha256(shell.read_bytes()).hexdigest()
    assert old["size_bytes"] == shell.stat().st_size and not old["build_source_verified"]
    shell.write_bytes(b"new binary")
    assert bundle.native_shell_provenance(tmp_path)["sha256"] != old["sha256"]
