#!/usr/bin/env python3
"""
Pygmalion Studio 纯原生桌面启动器（跨平台）

Usage:
    python start.py              # 启动纯原生 Rust 桌面工作台（由宿主自动托管无头 Go 引擎）
    python start.py --check      # 仅做环境与原生二进制检测，不启动
    python start.py --api-only   # 仅启动本地无头 JSON 计算引擎 (127.0.0.1:8080，无 Web 界面)

Supports: Windows, macOS, Linux.
架构约束：正式运行零本地 Web 前端、零浏览器打开、零 Tauri WebView。
"""

import argparse
import platform
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.resolve()
API_DIR = PROJECT_ROOT / "api"
STUDIO_DIR = PROJECT_ROOT / "native" / "studio"
API_URL = "http://127.0.0.1:8080"

PYTHON_MIN = (3, 11)
GO_MIN = (1, 26)

IS_WINDOWS = platform.system() == "Windows"
API_BIN_NAME = "live2d-api.exe" if IS_WINDOWS else "live2d-api"
STUDIO_BIN_NAME = "pygmalion-studio.exe" if IS_WINDOWS else "pygmalion-studio"
API_BIN = API_DIR / API_BIN_NAME
STUDIO_RELEASE_BIN = STUDIO_DIR / "target" / "release" / STUDIO_BIN_NAME
STUDIO_DEBUG_BIN = STUDIO_DIR / "target" / "debug" / STUDIO_BIN_NAME


class C:
    """终端颜色（非 tty 自动清空，避免管道乱码）。"""
    GREEN = "\033[92m" if sys.stdout.isatty() else ""
    YELLOW = "\033[93m" if sys.stdout.isatty() else ""
    RED = "\033[91m" if sys.stdout.isatty() else ""
    CYAN = "\033[96m" if sys.stdout.isatty() else ""
    BOLD = "\033[1m" if sys.stdout.isatty() else ""
    RESET = "\033[0m" if sys.stdout.isatty() else ""


def banner():
    print(f"""
{C.CYAN}{C.BOLD}╔══════════════════════════════════════════════════════════╗
║     Pygmalion Studio 纯原生桌面启动器                    ║
║     Rust Native Workbench + Headless Local Engine        ║
╚══════════════════════════════════════════════════════════╝{C.RESET}
""")


_VERSION_RE = re.compile(r"v?(\d+)\.(\d+)")
_GO_FULL_RE = re.compile(r"go(\d+\.\d+(?:\.\d+)?)")


def parse_version(text):
    if not text:
        return None
    m = _VERSION_RE.search(text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)))


def parse_go_version(text):
    return parse_version(text)


def format_go_display(raw, ver):
    if raw:
        m = _GO_FULL_RE.search(raw)
        if m:
            return f"go{m.group(1)}"
    return f"go{ver[0]}.{ver[1]}"


def _run_version_cmd(cmd):
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=10,
            encoding="utf-8",
            errors="replace",
        )
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return None
    if result.returncode != 0:
        return None
    return (result.stdout or "") + (result.stderr or "")


def check_python_version(version_info=None):
    vi = version_info if version_info is not None else sys.version_info
    try:
        major, minor, micro = vi.major, vi.minor, vi.micro
    except AttributeError:
        major, minor, micro = vi[0], vi[1], vi[2]
    if (major, minor) < PYTHON_MIN:
        print(
            f"{C.RED}❌ Python {PYTHON_MIN[0]}.{PYTHON_MIN[1]}+ required. "
            f"You have {major}.{minor}.{micro}{C.RESET}"
        )
        sys.exit(1)
    print(f"{C.GREEN}✓ Python {major}.{minor}.{micro}{C.RESET}")
    return True


def check_environment():
    """检测 Python / Rust(Cargo) / Go 原生运行时版本。"""
    ok = True
    try:
        pmajor, pminor, pmicro = (
            sys.version_info.major,
            sys.version_info.minor,
            sys.version_info.micro,
        )
    except AttributeError:
        pmajor, pminor, pmicro = sys.version_info[0], sys.version_info[1], sys.version_info[2]
    if (pmajor, pminor) < PYTHON_MIN:
        print(f"{C.RED}✗ Python {pmajor}.{pminor}.{pmicro} < {PYTHON_MIN[0]}.{PYTHON_MIN[1]}{C.RESET}")
        ok = False
    else:
        print(f"{C.GREEN}✓ Python {pmajor}.{pminor}.{pmicro}{C.RESET}")

    cargo_raw = _run_version_cmd(["cargo", "--version"])
    if cargo_raw:
        print(f"{C.GREEN}✓ {cargo_raw.strip()}{C.RESET}")
    else:
        print(f"{C.YELLOW}⚠ Cargo 未安装（如已预编译原生二进制可忽略）{C.RESET}")

    go_raw = _run_version_cmd(["go", "version"])
    go_ver = parse_go_version(go_raw)
    if go_ver is None:
        print(f"{C.RED}✗ Go 未安装{C.RESET}")
        ok = False
    elif go_ver < GO_MIN:
        print(f"{C.RED}✗ Go {format_go_display(go_raw, go_ver)} < go{GO_MIN[0]}.{GO_MIN[1]}{C.RESET}")
        ok = False
    else:
        print(f"{C.GREEN}✓ Go {format_go_display(go_raw, go_ver)}{C.RESET}")

    return ok


def find_studio_binary():
    for candidate in (STUDIO_RELEASE_BIN, STUDIO_DEBUG_BIN):
        if candidate.is_file():
            return candidate
    return None


def print_environment_report():
    print(f"{C.BOLD}━━━ 运行时检测 ━━━{C.RESET}")
    runtime_ok = check_environment()

    print(f"\n{C.BOLD}━━━ 原生构件检测 ━━━{C.RESET}")
    file_ok = True

    studio_bin = find_studio_binary()
    if studio_bin:
        print(f"{C.GREEN}✓ 原生桌面工作台 {studio_bin} [已编译]{C.RESET}")
    else:
        print(f"{C.YELLOW}✗ 原生桌面工作台尚未编译{C.RESET}")
        print(f"{C.CYAN}  → 请运行: cargo build --locked --release --manifest-path native/studio/Cargo.toml{C.RESET}")
        file_ok = False

    if API_BIN.exists():
        print(f"{C.GREEN}✓ 无头本地引擎 {API_BIN} [已编译]{C.RESET}")
    else:
        print(f"{C.YELLOW}✗ 无头本地引擎 {API_BIN} [未编译]{C.RESET}")
        print(f"{C.CYAN}  → 请运行: cd api && go build -trimpath -tags nomsgpack -o {API_BIN_NAME} .{C.RESET}")
        file_ok = False

    print()
    all_ok = runtime_ok and file_ok
    if all_ok:
        print(f"{C.GREEN}{C.BOLD}✅ 全部就绪，可以启动纯原生桌面端：python start.py{C.RESET}")
    else:
        print(f"{C.YELLOW}{C.BOLD}⚠ 有缺失项。可先编译原生程序或运行：python install.py{C.RESET}")
    return all_ok


class ManagedProcess:
    def __init__(self, name, cmd, cwd, prefix):
        self.name = name
        self.cmd = cmd
        self.cwd = cwd
        self.prefix = prefix
        self.proc = None
        self.reader = None
        self.lines = deque(maxlen=50)
        self._terminated_by_us = False

    def start(self):
        self.proc = subprocess.Popen(
            self.cmd,
            cwd=str(self.cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.reader = threading.Thread(target=self._read_loop, daemon=True)
        self.reader.start()
        return self

    def _read_loop(self):
        if self.proc is None or self.proc.stdout is None:
            return
        try:
            for line in self.proc.stdout:
                line = line.rstrip("\r\n")
                self.lines.append(line)
                print(f"{self.prefix} {line}", flush=True)
        except Exception:
            pass

    def is_alive(self):
        return self.proc is not None and self.proc.poll() is None

    def terminate(self):
        if self.proc is None:
            return
        self._terminated_by_us = True
        try:
            self.proc.terminate()
        except Exception:
            pass

    def kill(self):
        if self.proc is None:
            return
        try:
            self.proc.kill()
        except Exception:
            pass

    @property
    def returncode(self):
        return self.proc.returncode if self.proc is not None else None


def build_api_cmd():
    if API_BIN.exists():
        return [str(API_BIN), "-host", "127.0.0.1", "-port", "8080"], API_DIR
    return ["go", "run", ".", "-host", "127.0.0.1", "-port", "8080"], API_DIR


def build_studio_cmd():
    studio_bin = find_studio_binary()
    if studio_bin:
        return [str(studio_bin)], PROJECT_ROOT
    return [
        "cargo",
        "run",
        "--locked",
        "--release",
        "--manifest-path",
        str(STUDIO_DIR / "Cargo.toml"),
    ], PROJECT_ROOT


def run(api_only=False):
    """启动纯原生工作台（默认）或仅启动本地无头 JSON 计算引擎。"""
    if api_only:
        cmd, cwd = build_api_cmd()
        proc = ManagedProcess("Headless Local API", cmd, cwd, "[engine]")
    else:
        cmd, cwd = build_studio_cmd()
        proc = ManagedProcess("Pygmalion Native Studio", cmd, cwd, "[studio]")

    print(f"{C.CYAN}🚀 正在启动：{proc.name}{C.RESET}")
    print(f"   $ {' '.join(proc.cmd)}\n")
    try:
        proc.start()
    except (FileNotFoundError, OSError) as exc:
        print(f"{C.RED}❌ 启动 {proc.name} 失败：{exc}{C.RESET}")
        sys.exit(1)

    state = {"shutting_down": False}

    def shutdown(signum=None, frame=None):
        if state["shutting_down"]:
            return
        state["shutting_down"] = True
        print(f"\n{C.YELLOW}🛑 正在停止 {proc.name}...{C.RESET}")
        proc.terminate()
        try:
            if proc.proc is not None:
                proc.proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    try:
        signal.signal(signal.SIGTERM, shutdown)
    except (OSError, ValueError):
        pass

    if api_only:
        print(f"{C.GREEN}✓ 本地无头 JSON 计算引擎已启动: {API_URL}（不提供 Web 前端，不打开浏览器）{C.RESET}")
    else:
        print(f"{C.GREEN}✓ 纯原生桌面工作台已启动（不打开浏览器、不启动本地 Web 页面）{C.RESET}")

    while proc.is_alive():
        time.sleep(0.5)

    rc = proc.returncode or 0
    if rc != 0 and not proc._terminated_by_us:
        print(f"\n{C.RED}💥 {proc.name} 异常退出（exit={rc}）{C.RESET}")
        for line in list(proc.lines)[-20:]:
            print(f"{C.RED}  {proc.prefix} {line}{C.RESET}")
        sys.exit(rc)


def main():
    parser = argparse.ArgumentParser(
        description="Pygmalion Studio 纯原生桌面启动器（无 Web 前端 / 无浏览器）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--check", action="store_true", help="仅检测原生运行环境，不启动")
    parser.add_argument(
        "--api-only",
        "--no-web",
        dest="api_only",
        action="store_true",
        help="仅启动本地无头 JSON 计算引擎 (127.0.0.1:8080)",
    )
    args = parser.parse_args()

    banner()
    check_python_version()

    if args.check:
        ok = print_environment_report()
        sys.exit(0 if ok else 1)

    run(api_only=args.api_only)


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(errors="replace")
    main()