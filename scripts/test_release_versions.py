"""Release source versions must match the native managed-runtime contract."""
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parent.parent


def test_shell_engine_and_installer_versions_match():
    cargo = tomllib.loads((ROOT/"native/studio/Cargo.toml").read_text(encoding="utf-8"))
    version = cargo["package"]["version"]
    go = (ROOT/"api/handlers/handlers.go").read_text(encoding="utf-8")
    installer = (ROOT/"desktop/studio-preview.iss").read_text(encoding="utf-8")
    engine = re.search(r'const Version = "v([^"]+)-go"', go)
    setup = re.search(r"(?m)^AppVersion=([^\r\n]+)", installer)
    assert engine and setup
    assert engine[1] == version
    assert setup[1] == version
