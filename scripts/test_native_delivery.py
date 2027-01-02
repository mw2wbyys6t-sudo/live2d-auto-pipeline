"""Local signing and packaging checks. No installer execution or publication."""
import base64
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

    def test_signature_metadata_and_numbered_files(self):
        names = [self.prefix + ".exe", *(f"{self.prefix}-{i}.bin" for i in range(1, 12))]
        for name in names:
            (self.folder / name).write_bytes(name.encode())
        sign_update.sign(self.folder, self.tag, self.seed, self.pub)
        meta = json.loads((self.folder / "pygmalion-stable.json").read_text(encoding="ascii"))
        content = base64.b64decode(meta["payload"])
        self.key.public_key().verify(base64.b64decode(meta["signature"]), content)
        self.assertEqual(names, [item["name"] for item in json.loads(content)["files"]])
        self.assertEqual(len((self.folder / "SHA256SUMS.txt").read_text().splitlines()), len(names))

    def test_missing_slice_wrong_key_and_prerelease_rejected(self):
        for suffix in (".exe", "-2.bin"):
            (self.folder / (self.prefix + suffix)).write_bytes(b"fixture")
        with self.assertRaises(ValueError):
            sign_update.sign(self.folder, self.tag, self.seed, self.pub)
        with self.assertRaises(ValueError):
            sign_update.sign(self.folder, self.tag, self.seed, base64.b64encode(bytes(32)).decode())
        for tag in (self.tag + "-rc1", "v000.1.2", "v99.9.9"):
            with self.assertRaises(ValueError):
                sign_update.version_from_tag(tag)
        self.assertFalse((self.folder / "pygmalion-stable.json").exists())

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


if __name__ == "__main__":
    unittest.main()
