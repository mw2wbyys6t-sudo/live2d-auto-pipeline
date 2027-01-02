"""Local signing and packaging checks. No installer execution or publication."""
import base64
import hashlib
import json
from pathlib import Path
import tomllib
import unittest
import tempfile

from scripts.windows import sign_update
from scripts import build_desktop_bundle, release_policy


class NativeDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.stage = tempfile.TemporaryDirectory()
        self.addCleanup(self.stage.cleanup)
        self.folder = Path(self.stage.name)
        toml = sign_update.ROOT / "native/studio/Cargo.toml"
        self.version = tomllib.loads(toml.read_text(encoding="utf8"))["package"]["version"]
        self.tag = f"v{self.version}"
        self.prefix = f"Pygmalion-Studio-{self.version}-x64"
        self.key = sign_update.Ed25519PrivateKey.generate()
        self.seed = base64.b64encode(self.key.private_bytes_raw()).decode()
        self.pub = base64.b64encode(self.key.public_key().public_bytes_raw()).decode()

    def subfolder(self, name):
        path = self.folder / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def test_signature_metadata_single_installer(self):
        blob = b"fake-single-file-inno-installer-bytes"
        name = f"{self.prefix}.exe"
        (self.folder / name).write_bytes(blob)
        sign_update.sign(self.folder, self.tag, self.seed, self.pub)

        meta = json.loads((self.folder / "pygmalion-stable.json").read_text(encoding="ascii"))
        self.assertEqual({"payload", "signature"}, set(meta))
        content = base64.b64decode(meta["payload"])
        self.key.public_key().verify(base64.b64decode(meta["signature"]), content)

        payload = json.loads(content)
        self.assertEqual({"product", "version", "files"}, set(payload))
        self.assertEqual("Pygmalion Studio/windows-x64/stable/v1", payload["product"])
        self.assertEqual(self.version, payload["version"])
        files = payload["files"]
        self.assertEqual(1, len(files))
        sha = hashlib.sha256(blob).hexdigest()
        self.assertEqual({"name", "size", "sha256"}, set(files[0]))
        self.assertEqual({"name": name, "size": len(blob), "sha256": sha}, files[0])

        sums_lines = (self.folder / "SHA256SUMS.txt").read_text(encoding="ascii").splitlines()
        self.assertEqual([f"{sha}  {name}"], sums_lines)

    def test_missing_slice_wrong_key_and_prerelease_rejected(self):
        cases = {
            "exe_and_bin": [f"{self.prefix}.exe", f"{self.prefix}-1.bin"],
            "exe_and_upper_bin": [f"{self.prefix}.exe", f"{self.prefix}-1.BIN"],
            "bin_only": [f"{self.prefix}-1.bin"],
            "two_exes": [f"{self.prefix}.exe", "unrelated.exe"],
            "wrong_version_exe": ["Pygmalion-Studio-9.9.9-x64.exe"],
            "case_mismatch_exe": [f"{self.prefix}.EXE"],
            "extra_unknown_file": [f"{self.prefix}.exe", "notes.txt"],
            "empty_dir": [],
        }
        for label, names in cases.items():
            with self.subTest(case=label):
                folder = self.subfolder(label)
                for name in names:
                    (folder / name).write_bytes(b"fixture-bytes")
                with self.assertRaises(ValueError):
                    sign_update.sign(folder, self.tag, self.seed, self.pub)
                self.assertFalse((folder / "pygmalion-stable.json").exists())
                self.assertFalse((folder / "SHA256SUMS.txt").exists())

        with self.assertRaises(ValueError):
            sign_update.collect(self.folder / "does-not-exist", self.version)

        wrong_key_folder = self.subfolder("wrong_key")
        (wrong_key_folder / f"{self.prefix}.exe").write_bytes(b"fixture-bytes")
        with self.assertRaises(ValueError):
            sign_update.sign(wrong_key_folder, self.tag, self.seed, base64.b64encode(bytes(32)).decode())
        self.assertFalse((wrong_key_folder / "pygmalion-stable.json").exists())

        for tag in (self.tag + "-rc1", "v000.1.2", "v99.9.9", self.version):
            with self.subTest(tag=tag):
                tag_folder = self.subfolder("tag_" + tag.replace(".", "_"))
                (tag_folder / f"{self.prefix}.exe").write_bytes(b"fixture-bytes")
                with self.assertRaises(ValueError):
                    sign_update.version_from_tag(tag)
                with self.assertRaises(ValueError):
                    sign_update.sign(tag_folder, tag, self.seed, self.pub)
                self.assertFalse((tag_folder / "pygmalion-stable.json").exists())

    def test_installer_and_app_runtime_contracts(self):
        iss = (sign_update.ROOT / "desktop/studio-preview.iss").read_text(encoding="utf8")
        desktop = next(line for line in iss.splitlines() if "{userdesktop}" in line)
        tasks = next(line for line in iss.splitlines() if line.startswith('Name: "desktopicon"'))
        self.assertIn("Check: not IsolatedCheck", desktop)
        self.assertNotIn("unchecked", tasks)
        self.assertIn("IconFilename:", desktop)
        self.assertEqual(set(build_desktop_bundle.APP_FILES), release_policy.APP_FILES)
        self.assertIn("scripts/studio_build_deploy.py", release_policy.APP_FILES)
        self.assertIn("core.image_gen.studio_art", build_desktop_bundle.SMOKE_REQUIRED)

        self.assertIn("#ifdef StudioSign", iss)
        sign_block = iss.split("#ifdef StudioSign", 1)[1].split("#endif", 1)[0]
        self.assertIn("SignTool=studio", sign_block)
        self.assertIn("SignedUninstaller=yes", sign_block)
        outside_block = iss.replace("#ifdef StudioSign" + sign_block + "#endif", "")
        active_lines = [line.strip() for line in outside_block.splitlines() if not line.strip().startswith((";", "#"))]
        self.assertFalse(any(line.startswith("SignTool") for line in active_lines))
        self.assertNotIn("DiskSpanning", iss)
        self.assertNotIn('Name: "{app}\\profile"', iss)


if __name__ == "__main__":
    unittest.main()
