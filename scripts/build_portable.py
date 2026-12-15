#!/usr/bin/env python3
"""
Build the self-contained Windows runtime folder used by the installer.

Produces ``runtime/`` next to the project root:

    runtime/python/          venv with the CUDA torch trio + requirements.txt
    config.portable.json     python_path / scripts_dir pointing at runtime/

不再打包任何 HuggingFace 权重：重型学习式分层后端已移除，分层只走随包内置的
ISNet ONNX 权重（由装配脚本放 models/），没有需要复制的 hf-cache 快照。

Why a folder and not a frozen exe: ``api/config/config.go`` already takes
``python_path`` and ``scripts_dir``, so the Go desktop binary needs no change
to run against a bundled interpreter.

Usage:
    python scripts/build_portable.py [--dest runtime] [--dry-run]

Nothing here installs system tools. Compiling the installer itself needs Inno
Setup (``iscc.exe``), which this script deliberately does not fetch.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if __package__:
    from .build_desktop_bundle import prune_release_tree
else:
    from build_desktop_bundle import prune_release_tree

ROOT = Path(__file__).resolve().parent.parent

#: Pinned because it is the CUDA build matching the CPU wheel already verified
#: on this machine (torch 2.14.0 cp314). cu126 over cu130: the RTX 2060 this
#: pipeline was measured on is Turing/sm_75, and newer CUDA builds start
#: dropping older architectures.
#: torch 只服务可选能力（CLIP 嵌入 / 本地扩散生成），分层主链路用 ISNet ONNX，
#: 不需要 torch。保留这两个包是为了让 runtime 内可选能力开箱可用。
TORCH_INDEX = "https://download.pytorch.org/whl/cu126"
TORCH_PACKAGES = ["torch==2.14.0+cu126", "torchvision==0.29.0+cu126"]


def _run_timeout() -> "int | None":
    """子步骤超时（秒）。CUDA torch 等包体积大，默认 1 小时；0=不限。"""
    raw = os.environ.get("LIVE2D_PORTABLE_TIMEOUT", "").strip()
    if not raw:
        return 3600
    try:
        val = int(raw)
        return val if val > 0 else None
    except ValueError:
        return 3600


def run(cmd: list[str], dry: bool) -> int:
    print(f"  $ {' '.join(cmd)}")
    if dry:
        return 0
    timeout = _run_timeout()
    try:
        return subprocess.call(cmd, env=dict(os.environ), timeout=timeout)
    except subprocess.TimeoutExpired:
        limit = f"{timeout}s" if timeout else "不限"
        print(f"\n❌ 步骤超时（上限 {limit}）：{' '.join(cmd[:4])} ...")
        print("   可用环境变量 LIVE2D_PORTABLE_TIMEOUT 调大上限（0=不限）")
        return 124


def human(nbytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1024 or unit == "GB":
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} GB"


def dir_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def build_venv(dest: Path, pip_args: list[list[str]], dry: bool) -> Path:
    python = dest / "python"
    if python.exists():
        print(f"[1/3] 复用已存在的 venv: {python}")
    else:
        print(f"[1/3] 创建 venv: {python}")
        if run([sys.executable, "-m", "venv", str(python)], dry) != 0:
            sys.exit("venv 创建失败")
    exe = python / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    exe = python / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    print(f"[2/3] 安装 CUDA 版 torch（索引 {TORCH_INDEX}）")
    if run([str(exe), "-m", "pip", "install", "--no-cache-dir", *pip_args[0],
            "--index-url", TORCH_INDEX], dry) != 0:
        sys.exit("torch 安装失败：runtime 不完整，不能继续")
    print("[3/3] 安装 requirements.txt")
    req = ROOT / "requirements.txt"
    if run([str(exe), "-m", "pip", "install", "--no-cache-dir", "-r", str(req)],
           dry) != 0:
        sys.exit(f"requirements.txt 安装失败（很可能是某个包没有 cp{sys.version_info[1]}"
                 f" 轮子）：runtime 不完整，不能继续")
    return exe if not dry else python / "Scripts/python.exe"


def write_config(dest: Path, dry: bool) -> None:
    py = dest / "python" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    config = {
        "python_path": str(py),
        "scripts_dir": str(ROOT),
        # hf_cache 指向 runtime 内的可写目录；目录由运行时按需创建，
        # 本脚本不再预置任何权重快照。
        "hf_cache": str(dest / "hf-cache"),
    }
    out = ROOT / "config.portable.json"
    print(f"[cfg] 写入 {out}")
    if not dry:
        out.write_text(json.dumps(config, ensure_ascii=False, indent=2),
                       encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(ROOT / "runtime"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    dest = Path(args.dest)
    dest.mkdir(parents=True, exist_ok=True)
    exe = build_venv(dest, [TORCH_PACKAGES], args.dry_run)

    pruned = prune_release_tree(dest / "python", dry=args.dry_run)
    print(f"[prune] {'将排除' if args.dry_run else '已排除'} {pruned} 项测试与开发残留")
    write_config(dest, args.dry_run)

    if args.dry_run:
        print("\n[dry-run] 未真正执行。")
        return 0
    venv_bytes = dir_size(dest / "python")
    print("\n=== 实测体积 ===")
    print(f"  runtime/python    {human(venv_bytes)}")
    print("\n下一步：装 Inno Setup 后编译 deploy/installer/desktop.iss；"
          "运行时用 PygmalionStudio.exe -config config.portable.json 指向该 runtime。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
