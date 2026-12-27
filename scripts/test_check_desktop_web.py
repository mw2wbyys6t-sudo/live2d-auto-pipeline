"""Isolated release-gate tests. No builds or installers are executed."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

spec = importlib.util.spec_from_file_location("gate", Path(__file__).with_name("check_desktop_web.py"))
gate = importlib.util.module_from_spec(spec)
if spec.loader and Path(spec.origin).exists():
    spec.loader.exec_module(gate)


class WebGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="desktop-web-gate-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / "web/out"
        self.out.mkdir(parents=True)
        self.write("web/pages/index.tsx", "source")
        self.write("web/.next/BUILD_ID", "production-id")
        self.write("web/.next/build-manifest.json", json.dumps({"pages": {"/": ["static/a.js", "static/a.css"]}}))
        self.write("web/.next/export-detail.json", json.dumps({"success": True, "outDirectory": str(self.out)}))
        for name in ("index.html", "help.html", "voice.html", "pet.html", "characters/[id].html"):
            self.write("web/out/" + name, '<html><script src="/_next-123/_next/static/a.js"></script><link rel="stylesheet" href="/_next-123/static/a.css"></html>')
        self.write("web/out/_next/static/a.js", "console.log('production')")
        self.write("web/out/_next/static/a.css", 'body{background:url("/logo.svg")}')
        self.write("web/out/logo.svg", "<svg/>")
        self.write("api/live2d-api.exe", "binary")
        now = time.time()
        os.utime(self.root / "web/pages/index.tsx", (now - 20, now - 20))
        os.utime(self.root / "web/.next/BUILD_ID", (now - 10, now - 10))
        os.utime(self.root / "api/live2d-api.exe", (now + 10, now + 10))
        shutil.copytree(self.out, self.root / "api/webui/dist")

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")

    def check(self):
        self.assertTrue(hasattr(gate, "validate_release_web"), "release web gate is missing")
        return gate.validate_release_web(self.root, self.root / "api/live2d-api.exe")

    def test_complete_export(self):
        self.check()

    def test_private_character_fixtures_are_rejected(self):
        self.write('web/out/nova/character.png', 'private fixture')
        with self.assertRaisesRegex(ValueError, 'Private development fixtures'):
            gate.validate_export(self.root)

    def test_missing_required_pages(self):
        for name in ("help.html", "voice.html", "pet.html", "characters/[id].html"):
            with self.subTest(name=name):
                path = self.out / name
                content = path.read_bytes()
                path.unlink()
                with self.assertRaises(ValueError):
                    self.check()
                path.write_bytes(content)

    def test_missing_lazy_chunk(self):
        self.write("web/.next/build-manifest.json", '{"pages":{"/help":["static/missing.js"]}}')
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_chunk(self):
        (self.out / "_next/static/a.js").unlink()
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_css_dependency(self):
        (self.out / "logo.svg").unlink()
        with self.assertRaises(ValueError):
            self.check()

    def test_stale_export(self):
        now = time.time() + 50
        os.utime(self.root / "web/pages/index.tsx", (now, now))
        with self.assertRaises(ValueError):
            self.check()

    def test_failed_export(self):
        self.write("web/.next/export-detail.json", '{"success":false}')
        with self.assertRaises(ValueError):
            self.check()

    def test_embed_drift(self):
        self.write("api/webui/dist/help.html", "old")
        with self.assertRaises(ValueError):
            self.check()

    def test_old_go_binary(self):
        os.utime(self.root / "api/live2d-api.exe", (1, 1))
        with self.assertRaises(ValueError):
            self.check()

    def test_prepare_preserves_previous_trees(self):
        before = (self.out / "help.html").read_bytes()
        proc = subprocess.run([sys.executable, "-B", str(Path(spec.origin)), "prepare", "--root", str(self.root)], capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(self.out.exists())
        backups = list((self.root / "web").glob(".desktop-backup-out-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / "help.html").read_bytes(), before)
        self.assertTrue((self.root / "api/live2d-api.exe").exists())

    def test_next_constants_and_svg_fragment(self):
        self.write('web/out/_next/static/a.js', 'const chunk="react-refresh"')
        self.write('web/out/_next/static/a.css', 'svg{filter:url(%23noiseFilter)}')
        gate.validate_export(self.root)

    def test_dev_script(self):
        self.write("web/out/_next/static/a.js", "/_next/webpack-hmr")
        with self.assertRaises(ValueError):
            self.check()


if __name__ == "__main__":
    unittest.main()
