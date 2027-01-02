"""Static and offline contract tests for single-file release signing & updates.

Uses temporary Ed25519 keys only; never touches the network, real certificates,
or GitHub. PowerShell/ISCC execution itself requires a Windows runner.
"""
from __future__ import annotations

import ast
import base64
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import tomllib
import unittest
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.windows import sign_update  # noqa: E402


def windows_argv(command_line: str) -> list[str]:
    """Minimal CommandLineToArgvW-style splitter for simple quoted tokens."""
    tokens: list[str] = []
    current: list[str] = []
    in_quotes = False
    started = False
    for ch in command_line:
        if ch == '"':
            in_quotes = not in_quotes
            started = True
        elif ch.isspace() and not in_quotes:
            if started:
                tokens.append("".join(current))
                current = []
                started = False
        else:
            current.append(ch)
            started = True
    if in_quotes:
        raise AssertionError(f"Unbalanced quotes in command line: {command_line}")
    if started:
        tokens.append("".join(current))
    return tokens


def inno_expand(command: str, file_path: str, params: str = "") -> str:
    """Inno Setup SignTool sequence expansion ($f, $q, $p, $$)."""
    sentinel_dollar = "\x00DOLLAR\x00"
    out = command.replace("$$", sentinel_dollar)
    out = out.replace("$q", '"')
    out = out.replace("$f", f'"{file_path}"')
    out = out.replace("$p", params)
    return out.replace(sentinel_dollar, "$")


class UpdateManifestContractTests(unittest.TestCase):
    def setUp(self):
        self.stage = tempfile.TemporaryDirectory()
        self.addCleanup(self.stage.cleanup)
        self.folder = Path(self.stage.name)
        self.version = tomllib.loads(
            (ROOT / "native/studio/Cargo.toml").read_text(encoding="utf8")
        )["package"]["version"]
        self.tag = f"v{self.version}"
        self.prefix = f"Pygmalion-Studio-{self.version}-x64"
        self.key = Ed25519PrivateKey.generate()
        self.seed = base64.b64encode(self.key.private_bytes_raw()).decode("ascii")
        self.public = base64.b64encode(
            self.key.public_key().public_bytes_raw()
        ).decode("ascii")

    def test_sign_update_module_has_no_network_imports_or_dynamic_eval(self):
        source = (ROOT / "scripts/windows/sign_update.py").read_text(encoding="utf8")
        tree = ast.parse(source)
        forbidden_roots = {
            "socket", "urllib", "http", "requests", "httpx", "aiohttp",
            "ftplib", "asyncio", "subprocess",
        }
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], forbidden_roots)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], forbidden_roots)
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self.assertNotIn(node.func.id, {"eval", "exec", "__import__"})

    def assert_updates_rs_compatible(self, folder: Path, expected_size: int) -> None:
        """Mirror updates.rs Envelope/Release/Asset with deny_unknown_fields."""
        envelope = json.loads((folder / "pygmalion-stable.json").read_text("ascii"))
        self.assertEqual({"payload", "signature"}, set(envelope))
        payload_bytes = base64.b64decode(envelope["payload"])
        sig = base64.b64decode(envelope["signature"])
        self.key.public_key().verify(sig, payload_bytes)

        release = json.loads(payload_bytes)
        self.assertEqual({"product", "version", "files"}, set(release))
        self.assertEqual("Pygmalion Studio/windows-x64/stable/v1", release["product"])
        self.assertRegex(release["version"], r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
        files = release["files"]
        self.assertEqual(1, len(files))
        asset = files[0]
        self.assertEqual({"name", "size", "sha256"}, set(asset))
        self.assertEqual(f"{self.prefix}.exe", asset["name"])
        self.assertIs(type(asset["size"]), int)
        self.assertEqual(expected_size, asset["size"])
        self.assertTrue(1 <= asset["size"] <= 2_147_483_647)
        self.assertRegex(asset["sha256"], r"^[0-9a-f]{64}$")

        installer = (folder / asset["name"]).read_bytes()
        self.assertEqual(hashlib.sha256(installer).hexdigest(), asset["sha256"])
        self.assertEqual(
            f"{asset['sha256']}  {asset['name']}\n",
            (folder / "SHA256SUMS.txt").read_text("ascii"),
        )

    def test_local_publisher_sign_entrypoint_is_compatible(self):
        installer = self.folder / f"{self.prefix}.exe"
        installer.write_bytes(b"local-publisher-single-installer-fixture" * 64)
        size = installer.stat().st_size

        scripts_win = str(ROOT / "scripts" / "windows")
        sys.path.insert(0, scripts_win)
        self.addCleanup(lambda: sys.path.remove(scripts_win) if scripts_win in sys.path else None)
        with mock.patch.dict(os.environ, {"PYGMALION_UPDATE_PUBLIC_KEY": self.public}):
            import local_publisher

            with mock.patch.object(local_publisher, "identity", return_value=(self.key, self.public)):
                argv = ["local_publisher.py", "sign", "--tag", self.tag, "--dir", str(self.folder)]
                with mock.patch.object(sys, "argv", argv):
                    with contextlib.redirect_stdout(io.StringIO()):
                        local_publisher.main()

        self.assert_updates_rs_compatible(self.folder, size)

    def test_local_publisher_refuses_mismatched_channel_public_key(self):
        (self.folder / f"{self.prefix}.exe").write_bytes(b"fixture")
        scripts_win = str(ROOT / "scripts" / "windows")
        if scripts_win not in sys.path:
            sys.path.insert(0, scripts_win)
            self.addCleanup(lambda: sys.path.remove(scripts_win) if scripts_win in sys.path else None)
        import local_publisher

        other_pub = base64.b64encode(bytes(32)).decode("ascii")
        with mock.patch.dict(os.environ, {"PYGMALION_UPDATE_PUBLIC_KEY": other_pub}):
            with mock.patch.object(local_publisher, "identity", return_value=(self.key, self.public)):
                argv = ["local_publisher.py", "sign", "--tag", self.tag, "--dir", str(self.folder)]
                with mock.patch.object(sys, "argv", argv):
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(SystemExit) as ctx:
                            local_publisher.main()
        self.assertNotEqual(ctx.exception.code, 0)
        self.assertFalse((self.folder / "pygmalion-stable.json").exists())

    def test_resigning_twice_is_idempotent_and_still_clean(self):
        (self.folder / f"{self.prefix}.exe").write_bytes(b"installer-v1")
        sign_update.sign(self.folder, self.tag, self.seed, self.public)
        first = (self.folder / "pygmalion-stable.json").read_bytes()
        sign_update.sign(self.folder, self.tag, self.seed, self.public)
        second = (self.folder / "pygmalion-stable.json").read_bytes()
        self.assertEqual(first, second)
        self.assertEqual(
            {f"{self.prefix}.exe", "SHA256SUMS.txt", "pygmalion-stable.json"},
            {p.name for p in self.folder.iterdir()},
        )


class SigningScriptsAndCiContractTests(unittest.TestCase):
    def test_inno_sign_wrapper_is_fail_closed_and_env_only(self):
        script = (ROOT / "scripts/windows/inno_sign.ps1").read_text(encoding="utf8")
        self.assertIn("Mode = 'required'", script)
        self.assertIn("sign_artifacts.ps1", script)
        self.assertIn("Test-Path -LiteralPath $FilePath", script)
        for name in (
            "L2D_SIGN_COMMAND",
            "L2D_SIGN_PFX_BASE64",
            "L2D_SIGN_PFX_PASSWORD",
            "L2D_SIGN_THUMBPRINT",
            "L2D_SIGN_TIMESTAMP_URL",
        ):
            self.assertIn(f"$env:{name}", script)
        self.assertIn("exit 1", script)
        self.assertNotIn("sk-", script)

    def test_sign_artifacts_timestamp_env_fallback_and_default(self):
        script = (ROOT / "scripts/windows/sign_artifacts.ps1").read_text(encoding="utf8")
        self.assertIn("[string]$TimestampUrl = 'http://timestamp.digicert.com'", script)
        self.assertIn("$PSBoundParameters.ContainsKey('TimestampUrl')", script)
        self.assertIn("$env:L2D_SIGN_TIMESTAMP_URL", script)
        self.assertIn("($Mode -eq 'required') -and ($sig.Status -ne 'Valid')", script)

    def test_iscc_signtool_command_expands_q_and_f_cleanly(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf8")
        self.assertIn(
            "'studio=powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q' + $helper + '$q $f'",
            ci,
        )
        self.assertNotIn('"$f"', ci)

        helper = r"C:\Users\runneradmin\work\live2d\live2d\scripts\windows\inno_sign.ps1"
        template = f"powershell.exe -NoProfile -ExecutionPolicy Bypass -File $q{helper}$q $f"
        for target in (
            r"C:\Temp\is-AB12\unins000.exe",
            r"C:\Users\runneradmin\Temp Setup\Pygmalion-Studio-0.12.4-x64.exe",
        ):
            expanded = inno_expand(template, target)
            self.assertNotIn("$f", expanded)
            self.assertNotIn("$q", expanded)
            tokens = windows_argv(expanded)
            self.assertEqual(7, len(tokens), tokens)
            self.assertEqual(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"],
                tokens[:5],
            )
            self.assertEqual(helper, tokens[5])
            self.assertEqual(target, tokens[6])

    def test_inno_iss_and_ci_publish_single_signed_file_only(self):
        iss = (ROOT / "desktop/studio-preview.iss").read_text(encoding="utf8")
        self.assertIn("SignTool=studio", iss)
        self.assertIn("SignedUninstaller=yes", iss)
        self.assertIn("#ifdef StudioSign", iss)
        self.assertNotIn("DiskSpanning=yes", iss)

        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf8")
        self.assertIn("/DStudioSign=1", ci)
        self.assertIn("--signtool=$tool", ci)
        self.assertNotIn("nsis-installer", ci)
        self.assertGreaterEqual(ci.count("name: windows-installer"), 2)
        self.assertNotIn("Sign installer and app shell", ci)
        self.assertIn("Get-AuthenticodeSignature", ci)
        self.assertIn("Status -ne 'Valid'", ci)
        self.assertIn("core/cpp_core/build/Release/pygmalion_core.dll", ci)
        self.assertIn("--cpp-core-dll core/cpp_core/build/Release/pygmalion_core.dll", ci)
        self.assertIn("softprops/action-gh-release@4b16ca36ffa01f3b44351ceb81325d21f48602d5", ci)
        for uploaded in ("dist/installer/*.exe", "dist/installer/SHA256SUMS.txt", "dist/installer/pygmalion-stable.json"):
            self.assertIn(uploaded, ci)

    def test_ci_secrets_and_vars_inventory_matches_expected_set(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf8")
        secrets_used = set(re.findall(r"\$\{\{\s*secrets\.([A-Z0-9_]+)\s*\}\}", ci))
        vars_used = set(re.findall(r"\$\{\{\s*vars\.([A-Z0-9_]+)\s*\}\}", ci))
        self.assertEqual(
            {
                "PYGMALION_UPDATE_PRIVATE_KEY",
                "L2D_SIGN_COMMAND",
                "L2D_SIGN_PFX_BASE64",
                "L2D_SIGN_PFX_PASSWORD",
                "L2D_SIGN_THUMBPRINT",
            },
            secrets_used,
        )
        self.assertEqual(
            {"PYGMALION_UPDATE_PUBLIC_KEY", "L2D_SIGN_TIMESTAMP_URL"},
            vars_used,
        )

    def test_python_checks_run_cpp_core_and_moss_tests(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf8")
        self.assertIn("cmake -S core/cpp_core -B core/cpp_core/build", ci)
        self.assertIn("core/cpp_core/test_cpp_core.py", ci)
        self.assertIn("tests/unit/test_studio_moss.py", ci)
        self.assertIn("scripts/test_native_delivery.py", ci)


if __name__ == "__main__":
    unittest.main()
