"""新安装必须使用干净的 profile 数据根，不读取旧版本遗留信息。"""

import os
from pathlib import Path

from core import app_paths
from core.app_paths import vault_file_path
from core.config import SecureConfig


def test_data_root_uses_clean_profile_and_ignores_legacy(tmp_path):
    for name in ("Live2DMasterAgent", "live2d-master-agent", "PygmalionStudio"):
        (tmp_path / name).mkdir()
    got = app_paths.data_root_for_platform("win32", {"APPDATA": str(tmp_path)}, tmp_path)
    assert got == tmp_path / "PygmalionStudio" / "profile"

    legacy_home = tmp_path / "home"
    (legacy_home / ".live2d-master-agent").mkdir(parents=True)
    got_unix = app_paths.data_root_for_platform("linux", {"HOME": str(legacy_home)}, legacy_home)
    assert got_unix == legacy_home / ".local" / "share" / "PygmalionStudio" / "profile"


def test_env_search_ignores_cwd_and_legacy_home_paths(tmp_path, monkeypatch):
    cwd = tmp_path / "work"
    cwd.mkdir()
    (cwd / ".env").write_text("ARK_API_KEY=from-cwd\n", encoding="utf-8")
    home = tmp_path / "home"
    legacy = home / ".trae-cn" / "skills" / "live2d-master-agent"
    legacy.mkdir(parents=True)
    (legacy / ".env").write_text("ARK_API_KEY=legacy\n", encoding="utf-8")
    (home / ".live2d").mkdir()
    (home / ".live2d" / ".env").write_text("ARK_API_KEY=home\n", encoding="utf-8")
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("LIVE2D_ENV_PATH", raising=False)
    monkeypatch.delenv("LIVE2D_PROJECT_ROOT", raising=False)
    obj = SecureConfig.__new__(SecureConfig)
    assert obj._find_env_file() is None

    explicit = tmp_path / "explicit.env"
    explicit.write_text("ARK_API_KEY=explicit\n", encoding="utf-8")
    monkeypatch.setenv("LIVE2D_ENV_PATH", str(explicit))
    assert obj._find_env_file() == explicit


def test_vault_does_not_copy_legacy_encrypted_file(tmp_path, monkeypatch):
    data = tmp_path / "profile"
    project = tmp_path / "app"
    project.mkdir()
    (project / ".env.encrypted").write_text("old-cipher", encoding="utf-8")
    monkeypatch.setenv("LIVE2D_DATA_DIR", str(data))
    monkeypatch.setenv("LIVE2D_PROJECT_ROOT", str(project))
    target = vault_file_path()
    assert target == data / ".env.encrypted"
    assert not target.exists()


def test_installer_uses_fresh_identity_and_cleans_previous_install_files():
    root = Path(__file__).resolve().parents[1]
    text = (root / "desktop" / "studio-preview.iss").read_text(encoding="utf-8")
    assert "AppId=PygmalionStudio\n" in text
    assert "AppId=PygmalionStudioLocalPreview" not in text
    for line in ("UsePreviousAppDir=no", "UsePreviousGroup=no", "UsePreviousTasks=no",
                 "UsePreviousSetupType=no", "UsePreviousLanguage=no"):
        assert line in text
    assert "[InstallDelete]" in text
    assert 'Name: "{app}\\models"' in text
    assert 'Subkey: "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\PygmalionStudioLocalPreview_is1"' in text

