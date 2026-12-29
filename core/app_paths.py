"""应用级路径解析（产品名 Pygmalion Studio）。

v0.10.13 起使用全新的 ``PygmalionStudio/profile`` 子树，绝不读取旧版本
遗留在 ``Live2DMasterAgent`` / ``live2d-master-agent`` / 旧根目录里的
配置、密钥、项目或日志。旧文件保留原处，但新安装不会读取它们。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Mapping, Optional

#: 产品显示名与各平台的目录名（唯一真源，其余模块从这里取）。
APP_DISPLAY_NAME = "Pygmalion Studio"
APP_DIR_NAME = "PygmalionStudio"
#: 干净配置/数据子树；旧版本直接写在 APP_DIR_NAME 根下的文件不再读取。
APP_PROFILE_DIR = "profile"

#: 历史目录名（仅保留常量记录，不再参与任何路径读取）。
LEGACY_DIR_NAMES = ("live2d-master-agent", "Live2DMasterAgent")


def _candidate_bases(platform: str, env: Mapping[str, str], home: Path) -> list[Path]:
    """按平台给出候选根目录（顺序即优先级）。

    Windows 同时看 %APPDATA% 与主目录：历史实现里 Go 用 %APPDATA%、
    Python 用主目录，两边本来就不一致；把两个都列为候选，改名才不会
    把某一侧的数据留在原地无人认领。
    """
    if platform == "win32":
        appdata = env.get("APPDATA")
        bases = [Path(appdata)] if appdata else [home / "AppData" / "Roaming"]
        return bases + [home]
    if platform == "darwin":
        return [home / "Library" / "Application Support", home]
    xdg = env.get("XDG_DATA_HOME")
    bases = [Path(xdg)] if xdg else [home / ".local" / "share"]
    xdg_config = env.get("XDG_CONFIG_HOME")
    if xdg_config:
        bases.insert(0, Path(xdg_config))
    return bases + [home]


def data_root_for_platform(
    platform: str,
    env: Optional[Mapping[str, str]] = None,
    home: Optional[Path] = None,
) -> Path:
    """数据/产物根目录：显式覆盖 > 全新 profile 子树（不读取任何旧目录）。"""
    environment = dict(os.environ) if env is None else dict(env)
    override = environment.get("LIVE2D_DATA_DIR", "").strip()
    if override:
        return Path(override)
    base_home = Path(home) if home else Path(environment.get("HOME") or Path.home())
    base = _candidate_bases(platform, environment, base_home)[0]
    return base / APP_DIR_NAME / APP_PROFILE_DIR


def data_root() -> Path:
    """当前运行环境下的数据根目录。"""
    return data_root_for_platform(sys.platform)


def writable_data_root() -> Path:
    """子进程写日志/保险库的根：**只改打包版，不动开发版**。

    Go 桌面版启动时会在进程环境里放 ``LIVE2D_DATA_DIR``（%APPDATA%\\…），
    子进程继承它 —— 于是日志与密钥落在可写用户目录，卸载不会连诊断证据
    和 vault.key 一起删掉，装在 Program Files 下也写得进去。

    没有该变量时（开发环境直接跑 Python、或跑老包）沿用历史行为：
    ``LIVE2D_PROJECT_ROOT`` → 仓库内的 ``logs/``。这里刻意不退回到
    :func:`data_root`，否则开发者一升级就找不到日志了。
    """
    override = os.environ.get("LIVE2D_DATA_DIR", "").strip()
    if override:
        return Path(override)
    return Path(os.environ.get("LIVE2D_PROJECT_ROOT", str(Path.home())))


VAULT_FILENAME = ".env.encrypted"


def vault_file_path() -> Path:
    """加密配置（API Key 密文）的存放位置。

    v0.10.13 起只使用 :func:`writable_data_root` 下的全新路径；不再从
    ``LIVE2D_PROJECT_ROOT`` 或旧版本数据目录复制/读取旧密文，保证新安装
    不会接触旧版本遗留信息。
    """
    return writable_data_root() / VAULT_FILENAME
