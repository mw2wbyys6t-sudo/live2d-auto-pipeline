#!/usr/bin/env python3
"""装配原生 Windows 桌面安装包的运行时资源目录。

产物默认位于 `desktop/bundle/`，由 Inno Setup 放到原生工作台旁。

    bundle/
      live2d-api.exe          Go 无头计算引擎
      face_tracker.exe        原生面捕（C++ build/ 优先，Rust release/ 兜底）
      onnxruntime.dll         面捕 load-dynamic 依赖（须与 exe 同目录）
      models/face_detection_yunet_2023mar.onnx
      models/face_landmark_478.onnx   C++ 478 点网格（含虹膜）
      models/rembg/isnet-anime.onnx   前景（抠图）权重，分层质量的地基
      python/                 嵌入式 CPython 3.12（含离线 site-packages）
      app/                    Python 工程源码树（core/ drivers/ ...）
      BUILD-INFO.json         版本 + SHA256 + 体积清单

``desktop/studio-preview.iss`` 将运行时目录放入安装目录。
``api/config/desktop.go`` 根据 ``app/core/workflow.py`` 布局标记
解析随包解释器、源码和独立用户数据目录。

为什么用 Python 而不是 PS1：a) 仓库已有 ``scripts/build_portable.py`` 先例；
b) 下载 / SHA256 / 离线 wheel 装配 / smoke 校验在 Linux 与 Windows 上同一套
逻辑可跑通，便于本地复现与 CI 一致。hashes.json 里提到的 Bundle-Desktop.ps1
即本脚本的前身命名。

用法（Windows 构建机或 GitHub Actions windows-latest 上）：

    python scripts/build_desktop_bundle.py \\
        --go-exe api/live2d-api.exe \\
        --face-tracker-exe native/face_tracker/target/release/face_tracker.exe

常用开关见 ``--help``。全量依赖清单见 ``requirements.desktop.txt``。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

try:
    from packaging.requirements import InvalidRequirement, Requirement
except ImportError:  # 装配机通常只保证有 pip，而 pip 自带一份 packaging
    from pip._vendor.packaging.requirements import InvalidRequirement, Requirement

# Windows 控制台/CI 的默认编码常是 cp1252（非 UTF-8），直接 print 中文会抛
# UnicodeEncodeError 把整个装配打断。统一切到 UTF-8（reconfigure 需 3.7+，
# 失败则忽略，不影响功能）。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parent.parent

# 面捕可执行文件：C++ 版（478 点 + 虹膜）优先，Rust 版兜底。
# 与 api/services/native_bridge.go、drivers/face_tracker/native_tracker.py 的
# 搜索顺序保持一致，避免「开发跑 C++、安装包跑 Rust」的行为漂移。
TRACKER_CPP_EXE = ROOT / "native" / "face_tracker_cpp" / "build" / "face_tracker.exe"
TRACKER_RUST_EXE = ROOT / "native" / "face_tracker" / "target" / "release" / "face_tracker.exe"


def _default_tracker_exe() -> Path:
    return TRACKER_CPP_EXE if TRACKER_CPP_EXE.is_file() else TRACKER_RUST_EXE


# ---------------------------------------------------------------------------
# 钉死的下载物（版本升级时必须同步更新 scripts/windows/hashes.json）
# ---------------------------------------------------------------------------
PYTHON_VERSION = "3.12.10"
_pv = PYTHON_VERSION.split(".")
PYTHON_TAG = f"python{_pv[0]}{_pv[1]}"           # python312
PYTHON_ABI = f"cp{_pv[0]}{_pv[1]}"               # cp312
PYTHON_EMBED_URL = (
    f"https://www.python.org/ftp/python/{PYTHON_VERSION}/"
    f"python-{PYTHON_VERSION}-embed-amd64.zip"
)

YUNET_NAME = "face_detection_yunet_2023mar.onnx"
# 注意：opencv_zoo 用 Git LFS 托管该模型。`raw.githubusercontent.com` 只会返回
# 131 字节的 LFS 指针文本，必须走 media.githubusercontent.com（或 github.com/.../raw）
# 才会拿到真正的二进制。
YUNET_URL = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/"
    "models/face_detection_yunet/" + YUNET_NAME
)

# ISNet 动漫前景（抠图）模型权重。
#
# 为什么必须内置：rembg 找不到本地权重时会**静默联网下载** 176MB 权重，
# 离线/内网环境必然失败，分层随之退化成颜色启发式（实测：头发占 46%、
# 脸仅 0.7%、眼睛完全缺失）。安装包内置权重才能保证分层质量稳定。
#
# 官方来源是 HuggingFace 的 skytnt/anime-seg（rembg 2.x 也是从这里取），
# **rembg 官方 release 排第一**：2026-10-21 起 skytnt/anime-seg 两个地址都返回
# 404（上游仓库被删/改名），桌面构建因此在「装配运行时」阶段整条挂掉
# （run 39576584827）。rembg 的 v0.0.0 release 里那份 isnet-anime.onnx 与锁定表
# 的 SHA256 逐字节一致（实测 176,069,933 B → f15622d8…），是同一个文件，
# 所以只换下载源、不动哈希锁定。
#
# 2026-10-28 复测：skytnt/anime-seg 至今只有 `isnetis.onnx`（不是同名文件、哈希也
# 不同），原先留下的两条 HuggingFace「镜像」全部稳定 404，等于兜底链形同虚设；
# GitHub 直连在本机只有 ~25 kB/s（176MB → 两小时）。现改为经 gh-proxy 反代同一
# release 资产，实测 7–19 MB/s，落地文件哈希与锁定表一致。反代只改路由、不改字节，
# 但如果哪天被篡改或缓存了别的东西，`verify_hash` 会直接拦下（不是静默接受）。
ISNET_ANIME_NAME = "isnet-anime.onnx"
ISNET_ANIME_URLS = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/"
    + ISNET_ANIME_NAME,
    "https://gh-proxy.com/https://github.com/danielgatis/rembg/releases/"
    "download/v0.0.0/" + ISNET_ANIME_NAME,
)

# 面捕 exe 以 load-dynamic 方式加载 exe 同目录的 onnxruntime.dll，因此必须随包。
#
# 下载源改用 NuGet 的 Microsoft.ML.OnnxRuntime（微软官方、版本化）：
# 包里就是 runtimes/win-x64/native/onnxruntime.dll。
# 此前钉的是 GitHub release 的
#   .../releases/download/v1.31.0/onnxruntime-win-x64-1.31.0.zip
# 该资产并不存在（实测 404；v1.30.0 同样 404）——官方 release 并未给
# Windows x64 提供这个 zip，于是每次构建都在「装配运行时」阶段整条挂掉
# （run 44768521668 / 44770816782 均止步 [4/5]）。
# 版本与 native/face_tracker_cpp/download_deps.ps1 的 v1.30.0 保持一致。
ONNXRUNTIME_VERSION = "1.30.0"
ONNXRUNTIME_ARTIFACT = f"onnxruntime-{ONNXRUNTIME_VERSION}-win-x64.nupkg"
ONNXRUNTIME_URLS = (
    "https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/"
    f"{ONNXRUNTIME_VERSION}/microsoft.ml.onnxruntime.{ONNXRUNTIME_VERSION}.nupkg",
    "https://www.nuget.org/api/v2/package/Microsoft.ML.OnnxRuntime/"
    f"{ONNXRUNTIME_VERSION}",
)
# NuGet 包里 x64 与 arm64 两个架构都有，必须显式取 x64：
# 用 rglob("onnxruntime.dll") 会按目录名先命中 win-arm64。
ONNXRUNTIME_INNER = Path("runtimes") / "win-x64" / "native" / "onnxruntime.dll"

# MediaPipe Tasks 人脸关键点模型：mediapipe>=0.10.30 删除了经典 solutions API，
# drivers/face_tracker 会在缺少 solutions 时改用 Tasks FaceLandmarker，需要此模型。
POSE_LANDMARKER_NAME = "pose_landmarker.task"
POSE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/1/pose_landmarker_lite.task"
)
FACE_LANDMARKER_NAME = "face_landmarker.task"
FACE_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)

# Python 工程源码树：只收运行时真正用到的部分（不含 tests/ tools/ docs/ api/）。
APP_DIRS = ["core", "drivers", "live2d_builder", "llm_bridge", "prompts", "templates"]
APP_FILES = [
    "local_image_generator.py",
    "LICENSE",
    "scripts/studio_voice.py",
    "scripts/studio_segment_52.py",
    "scripts/studio_cloth_lining.py",
    "scripts/studio_build_deploy.py",
    "scripts/audit_native_motion.py",
    "scripts/studio_video_retarget.py",
    "scripts/face_video_tracker.py",
    "scripts/download_models.py",
    "scripts/windows/hashes.json",
]

HASHES_FILE = ROOT / "scripts" / "windows" / "hashes.json"
DEFAULT_REQUIREMENTS = ROOT / "requirements.desktop.txt"

# 随包注入的 sitecustomize：把同目录树下的 app/ 加进 sys.path。
# 嵌入式 Python 存在 pythonXY._pth 时会进入 isolated 模式（忽略 PYTHONPATH），
# 而 Go 桥以 `python <res>/app/core/workflow.py` 调用，脚本目录是 core/ 而非项目
# 根，故必须在此显式补上 <res>/app。按 __file__ 绝对定位，与盘符/用户名无关。
SITECUSTOMIZE = '''"""Pygmalion Studio：把同目录树下的 app/ 注入 sys.path。

嵌入式 Python + pythonXY._pth = isolated 模式，PYTHONPATH 被忽略；Go 桥以脚本
绝对路径调用 core/workflow.py，sys.path[0] 是 core/ 而非项目根。这里按本文件
位置（<res>/python/Lib/site-packages/sitecustomize.py）上溯三级定位 <res>/app。
"""
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_app = os.path.normpath(os.path.join(_here, "..", "..", "..", "app"))
if os.path.isdir(_app) and _app not in sys.path:
    sys.path.insert(0, _app)

# 安装目录运行时必须只读：随包解释器不得把 __pycache__ 写回 <res>。
# 实测安装版跑过一次后 app/core、app/drivers 下长出 __pycache__（装到
# Program Files 时静默失败，可写盘上则污染安装目录、卸载还留垃圾）。
# 有 LIVE2D_DATA_DIR（Go 桌面启动器注入）时把字节码缓存重定向到用户可写
# 目录，保留 import 加速；没有时（手动诊断调用）直接禁写字节码。
# 注意：嵌入式 ._pth 是 isolated 模式，PYTHON* 环境变量全被忽略，
# PYTHONPYCACHEPREFIX 不生效，必须在这里设 sys.pycache_prefix。
_data = os.environ.get("LIVE2D_DATA_DIR", "").strip()
if _data:
    sys.pycache_prefix = os.path.join(_data, "pycache")
else:
    sys.dont_write_bytecode = True
_optional_data = os.environ.get("LIVE2D_OPTIONAL_DATA_DIR", "").strip() or _data
if _optional_data:
    _common = os.path.join(_optional_data, "capabilities", "common", "site-packages")
    if os.path.isdir(_common) and _common not in sys.path:
        sys.path.append(_common)
'''

# 冒烟校验：required 缺失即失败；optional 缺失只告警（按需下载/机型相关）。
SMOKE_REQUIRED = ["PIL", "numpy", "scipy", "sklearn", "cv2", "psd_tools",
                  "onnxruntime", "core.image_gen.studio_art", "core.image_gen.studio_edit",
                  "core.image_gen.moss", "scripts.studio_build_deploy", "defusedxml", "resvg_py",
                  "core.version", "live2d_builder.pipeline",
                  "live2d_builder.exporter.bindings_recompile", "moc3",
                  "mediapipe.tasks.python.vision"]
# 注意：torch / torchvision / transformers 刻意**不在**这两个列表里。
# 它们不随包分发（见 requirements.desktop.txt 与 core/capabilities.py 的设计
# 契约），由应用内按需下载，缺失是**预期状态** —— 留在 optional 里只会让每次
# 装配日志刷出一条无意义的 [warn]。
# rembg 同理（v0.10.10 起移出基础包：它钉着 CPU 版 onnxruntime，会静默顶掉
# Windows 的 DirectML；分层主链路走 isnet 权重直连，不经过 rembg）。
SMOKE_OPTIONAL = ["mediapipe", "mediapipe.tasks.python.vision",
                  "sherpa_onnx", "edge_tts", "sounddevice", "soundfile", "pygame", "live2d"]


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def dir_size(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def native_source_provenance(root: Path | None = None) -> dict:
    """Identify the selected native sources without claiming a binary build match."""
    root = (ROOT if root is None else root).resolve(strict=True)
    source = root / "native/studio/src"
    paths = [root / name for name in (
        "native/studio/Cargo.toml", "native/studio/Cargo.lock", "desktop/studio-preview.iss")]
    paths.extend(source.rglob("*.rs"))
    files = {}
    cargo = ""
    if not source.is_dir() or not any(path.suffix == ".rs" for path in paths):
        raise ValueError("Native source provenance requires the Studio source tree")
    for path in sorted(paths, key=lambda value: value.relative_to(root).as_posix()):
        name = path.relative_to(root).as_posix()
        if not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"Linked native source is outside the source tree: {name}")
        current = path
        while current != root:
            if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
                raise ValueError(f"Linked native source is not permitted: {name}")
            current = current.parent
        content = path.read_bytes()
        files[name] = hashlib.sha256(content).hexdigest()
        if name == "native/studio/Cargo.toml":
            cargo = content.decode("utf-8-sig")
    package = re.search(r"(?ms)^\[package\]\s*\n(.*?)(?=^\[|\Z)", cargo)
    version = re.search(r'(?m)^\s*version\s*=\s*"([^"\r\n]+)"\s*(?:#.*)?$',
                        package.group(1) if package else "")
    if version is None:
        raise ValueError("Native source provenance cannot read the Studio package version")
    canonical = json.dumps(files, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {"algorithm": "sha256", "expected_version": version.group(1),
            "file_count": len(files), "files": files,
            "sha256": hashlib.sha256(canonical).hexdigest()}


def native_shell_provenance(bundle: Path) -> dict:
    """Record the actual staged shell independently of the current source record."""
    shell = bundle / "pygmalion-studio.exe"
    result = {"path": shell.name, "present": shell.is_file(), "build_source_verified": False}
    if result["present"]:
        result.update({"sha256": sha256_file(shell), "size_bytes": shell.stat().st_size})
    return result


def source_provenance() -> dict:
    """Record Git identifiers when available and exact selected native source bytes.

    Git failure does not remove the independently measured native source record.
    The record identifies files observed during assembly. The builder does not
    build the native shell, so this alone cannot attest the shell's build inputs.
    """
    def git(*args: str) -> str:
        try:
            out = subprocess.run(("git", *args), cwd=ROOT, capture_output=True,
                                 text=True, encoding="utf-8", errors="replace",
                                 timeout=20)
        except (OSError, subprocess.SubprocessError):
            return ""
        return out.stdout.strip() if out.returncode == 0 else ""

    commit = git("rev-parse", "HEAD")
    result = {"native_source": native_source_provenance()}
    if not commit:
        return result
    result.update({
        "git_commit": commit,
        "git_describe": git("describe", "--tags", "--always"),
        # 脏 = 产物里有未提交的改动，出问题时不能假定它等于那个 commit。
        # 只统计已跟踪文件的改动：CI 在装配前会生成 web/out 并复制进
        # api/webui/dist，按默认口径会让每个正常构建都变成 git_dirty=True，
        # 让 BUILD-INFO 看起来像「带着未提交改动打包」。
        "git_dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
    })
    return result


def run(cmd: list) -> None:
    printable = " ".join(str(c) for c in cmd)
    print(f"  $ {printable}")
    rc = subprocess.call([str(c) for c in cmd])
    if rc != 0:
        sys.exit(f"❌ 命令失败（退出码 {rc}）：{printable}")


def load_hashes() -> dict:
    if HASHES_FILE.exists():
        try:
            return json.loads(HASHES_FILE.read_text(encoding="utf-8"))
        except Exception as e:  # 损坏的锁定表不应静默放行
            sys.exit(f"❌ 无法解析 {HASHES_FILE}: {e}")
    return {}


def download(url: str, dest: Path, *, offline: bool, retries: int = 3) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"    [cache] {dest.name}  {human(dest.stat().st_size)}")
        return dest
    if offline:
        sys.exit(f"❌ 离线模式（--skip-download）但缓存缺失：{dest}\n"
                 f"   请先联网运行一次以填充缓存。")
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        tmp = dest.with_name(dest.name + ".part")
        try:
            print(f"    [get ] {url}  （尝试 {attempt}/{retries}）")
            req = urllib.request.Request(
                url, headers={"User-Agent": "live2d-desktop-bundler/1.0"})
            with urllib.request.urlopen(req, timeout=180) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, length=1 << 20)
            tmp.replace(dest)
            size = dest.stat().st_size
            print(f"    [ok  ] {dest.name}  {human(size)}")
            if size < 1024:
                print("    [warn] 文件异常小，可能是 Git LFS 指针或错误页；"
                      "随后的 SHA256 校验会拦截")
            return dest
        except Exception as e:  # 网络抖动：退避重试
            last_err = e
            print(f"    [!!  ] 下载失败：{e}")
            time.sleep(2 * attempt)
    sys.exit(f"❌ 下载失败（{retries} 次）：{url}\n   最后错误：{last_err}")


def download_any(urls: tuple[str, ...], dest: Path, *, offline: bool) -> Path:
    """依次尝试多个镜像下载同一文件；任一成功即返回。

    权重 176MB、来源在境外，单一站点抖动就会让整个构建失败，
    因此按顺序重试所有镜像。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"    [cache] {dest.name}  {human(dest.stat().st_size)}")
        return dest
    if offline:
        sys.exit(f"❌ 离线模式（--skip-download）但缓存缺失：{dest}\n"
                 f"   请先联网运行一次以填充缓存。")
    errors = []
    for url in urls:
        try:
            print(f"    [get ] {url}")
            tmp = dest.with_name(dest.name + ".part")
            req = urllib.request.Request(
                url, headers={"User-Agent": "live2d-desktop-bundler/1.0"})
            with urllib.request.urlopen(req, timeout=600) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, length=1 << 20)
            tmp.replace(dest)
            print(f"    [ok  ] {dest.name}  {human(dest.stat().st_size)}")
            return dest
        except Exception as e:
            errors.append(f"{url} → {e}")
            print(f"    [!!  ] 下载失败：{e}")
            try:
                dest.with_name(dest.name + ".part").unlink()
            except OSError:
                pass
    sys.exit("❌ 全部镜像均下载失败：\n   " + "\n   ".join(errors))


def verify_hash(path: Path, expected: str, key: str, record: dict,
                *, evict: Path | None = None) -> None:
    """记录实测 SHA256；锁定表已有值时不匹配即失败。

    `evict` 用于「来源缓存」（如解压前的 zip）：被校验文件只是它的产物，
    只删产物下次还会从同一个坏缓存里解出来，所以两者一起清掉。
    """
    actual = sha256_file(path)
    record[key] = actual
    if not expected:
        print(f"    [hash] {key} 未在锁定表中设置 → 实测 {actual}")
        return
    if actual.lower() != expected.lower():
        # 删掉坏缓存，避免以后每次构建都复用同一个错误文件（如 LFS 指针）。
        removed = []
        for target in (path, evict):
            if target is None:
                continue
            try:
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
                removed.append(str(target))
            except OSError:
                removed.append(f"{target}（删除失败，可手动清理）")
        sys.exit(
            f"❌ SHA256 校验失败：{key}\n"
            f"   期望 {expected}\n   实测 {actual}\n   文件 {path}\n"
            f"   已清理：{', '.join(removed) or '无'}\n"
            f"   若确属版本升级，请更新 {HASHES_FILE.relative_to(ROOT)} 后重试。")
    print(f"    [hash] {key} OK")


def extract_zip(zip_path: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(dest)


def patch_pth(python_dir: Path) -> None:
    """放开 import site + 增加 Lib\\site-packages，并保留标准库 zip 与自身目录。"""
    pth = python_dir / f"{PYTHON_TAG}._pth"
    if not pth.exists():
        found = sorted(python_dir.glob("python*._pth"))
        if not found:
            sys.exit(f"❌ 未找到 ._pth（嵌入式 Python 布局异常）：{python_dir}")
        pth = found[0]
    lines = [f"{PYTHON_TAG}.zip", ".", r"Lib\site-packages", "import site"]
    pth.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"    [pth ] {pth.name} → {lines}")


def write_sitecustomize(site_packages: Path) -> None:
    site_packages.mkdir(parents=True, exist_ok=True)
    (site_packages / "sitecustomize.py").write_text(SITECUSTOMIZE, encoding="utf-8")
    print("    [path] 写入 sitecustomize.py（注入 <res>/app 到 sys.path）")


# 安装包只发 Windows x64：wheel 标签、随包解释器、环境标记三者必须同一口径。
PLATFORM_TAG = "win_amd64"

# 环境标记的求值口径。pip 的 --platform/--python-version **只**约束 wheel 标签，
# 标记仍按宿主机求值（pip/_internal/req/req_install.py 用 packaging 的
# default_environment），所以这一步必须自己接管 —— 见 flatten_requirements()。
# 这里只列**需要覆盖**的键：packaging 会与 default_environment() 合并。
TARGET_MARKER_ENV_BY_PLATFORM = {
    "win_amd64": {
        "sys_platform": "win32",
        "platform_system": "Windows",
        "os_name": "nt",
        "platform_machine": "AMD64",
    },
}


def target_marker_env() -> dict:
    env = dict(TARGET_MARKER_ENV_BY_PLATFORM[PLATFORM_TAG])
    env.update({
        "python_version": PYTHON_VERSION[:4],
        "python_full_version": PYTHON_VERSION,
        "implementation_name": "cpython",
        "implementation_version": PYTHON_VERSION,
        "platform_python_implementation": "CPython",
        "extra": "",
    })
    return env


def flatten_requirements(text: str) -> list[str]:
    """按随包解释器求值环境标记，产出真正交给 pip 的依赖行。

    宿主机解释器一旦和嵌入式 3.12 不一致，直接把原始清单喂给 pip 就会串味：
    `python_version < "3.14"` 在 3.14 机器上判成 False，产物里装的是 pygame-ce
    而不是 pygame —— 冒烟还照样绿（两者都提供 `pygame` 模块）。
    """
    lines: list[str] = []
    env = target_marker_env()
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("-"):
            lines.append(line)  # --index-url 之类的选项行原样透传
            continue
        try:
            req = Requirement(line)
        except InvalidRequirement as exc:
            raise ValueError(f"第 {lineno} 行无法解析依赖行：{line!r}（{exc}）") from exc
        if req.marker is not None and not req.marker.evaluate(env):
            continue
        req.marker = None
        lines.append(str(req))
    return lines


def resolved_requirements(requirements: Path, wheels_dir: Path) -> Path:
    """把求值后的清单落盘（缓存目录里，便于人工核对装配到底喂了什么）。"""
    out = wheels_dir.parent / "requirements.resolved.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(flatten_requirements(
        requirements.read_text(encoding="utf-8"))) + "\n", encoding="utf-8")
    return out


def pip_common_args() -> list:
    """把 wheel 标签钉在**随包解释器**（嵌入式 CPython 3.12 / win_amd64）上。

    pip 默认按宿主机解释器挑轮子，而产物里的解释器是解压出来的 3.12.10。两者
    一旦不一致（比如在 Python 3.14 的 Windows 机器上装配），cp314 的 numpy/opencv
    会被灌进 3.12 的 site-packages，装完直接 ImportError。CI 恰好用了 3.12 才没暴露。
    环境标记不在这里解决 —— pip 不按 --python-version 求值标记，见 flatten_requirements()。
    """
    return ["--only-binary=:all:",
            "--platform", PLATFORM_TAG,
            "--python-version", PYTHON_VERSION[:4],
            "--implementation", "cp",
            "--abi", PYTHON_ABI]


def _requirements_digest(requirements: Path) -> str:
    """缓存指纹：清单原文 + 按随包解释器求值出的解析结果。

    只看原文不够 —— CI 的 actions/cache 用 restore-keys 前缀匹配，清单没改、
    解析口径（钉死的 3.12/win_amd64）改了时，旧 wheel 集合照样被恢复出来。
    """
    body = requirements.read_bytes()
    resolved = "\n".join(flatten_requirements(body.decode("utf-8"))).encode("utf-8")
    return hashlib.sha256(body + b"\n" + resolved).hexdigest()


def download_wheels(requirements: Path, wheels_dir: Path, offline: bool) -> None:
    """下载 wheel 到缓存目录。

    缓存不能只看「有没有 .whl」：CI 的 actions/cache 用 ``restore-keys`` 前缀
    匹配，清单改了仍会把**旧版本**的 wheel 目录恢复出来，而 ``pip install
    --no-index --find-links`` 在离线目录里找不到新下限（实测：Pillow 下限抬到
    13.0.0 后，缓存里只有 12.3.0，装配直接失败）。因此用清单指纹做标记，
    指纹不一致就丢弃旧 wheel 重新下载。
    """
    marker = wheels_dir / ".requirements.sha256"
    want = _requirements_digest(requirements)
    have = ""
    if marker.is_file():
        try:
            have = marker.read_text(encoding="utf-8").strip()
        except OSError:
            have = ""

    cached = list(wheels_dir.glob("*.whl"))
    if cached:
        if have == want:
            print(f"  [复用] wheel 缓存 {wheels_dir}（{len(cached)} 个）")
            return
        if offline:
            print(f"  [离线] 保留 {len(cached)} 个本地 wheel，由 pip --no-index 核对当前依赖")
            return
        print(f"  [重建] 依赖清单已变更（缓存标记 {have[:12] or '缺失'} ≠ "
              f"{want[:12]}），丢弃 {len(cached)} 个旧 wheel 重新下载")
        for whl in cached:
            try:
                whl.unlink()
            except OSError:
                pass
        try:
            marker.unlink()
        except OSError:
            pass

    if offline:
        sys.exit(f"❌ 离线模式但 wheel 缓存为空：{wheels_dir}")
    wheels_dir.mkdir(parents=True, exist_ok=True)
    resolved = resolved_requirements(requirements, wheels_dir)
    run([sys.executable, "-m", "pip", "download", *pip_common_args(),
         "--no-cache-dir", "-d", wheels_dir, "-r", str(resolved)])
    marker.write_text(want + "\n", encoding="utf-8")


def install_wheels(requirements: Path, wheels_dir: Path, site_packages: Path) -> None:
    site_packages.mkdir(parents=True, exist_ok=True)
    resolved = resolved_requirements(requirements, wheels_dir)
    run([sys.executable, "-m", "pip", "install", "--no-index",
         "--find-links", wheels_dir, "--target", site_packages,
         "--no-cache-dir", "--no-compile", "--upgrade", *pip_common_args(), "-r", str(resolved)])


RELEASE_EXCLUDED_DIRS = frozenset({
    "test", "tests", "testing", "__pycache__", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".hypothesis", ".tox", ".nox", ".git", ".github", ".hg",
    ".svn", ".idea", ".vscode", "htmlcov", "docs", "doc", "examples", "samples",
    "testdata", "test-examples", "_examples",
})
RELEASE_EXCLUDED_FILES = frozenset({
    "conftest.py", "pytest.ini", ".coverage", ".ds_store", "thumbs.db",
})
# 只在随包 Python 运行时里剔除的“开发期/编译期”文件：类型存根、Cython/C 源码、
# 头文件、静态导入库与 console-script 包装 exe 都不是运行时依赖。app/ 源码树
# 的 prompts/templates 仍保留自己的 .md 等资源。
SITE_ONLY_EXCLUDED_SUFFIXES = frozenset({
    ".pyi", ".pyx", ".pxd", ".lib", ".a", ".h", ".c", ".cpp", ".hpp",
    ".md", ".rst", ".exe",
})


def release_path_protected(path: Path) -> bool:
    return any(
        part.lower().endswith((".dist-info", ".egg-info"))
        or part.lower().startswith(("license", "licence", "copying", "notice", "lgpl", "gpl"))
        for part in path.parts
    )


def _has_protected_file(directory: Path) -> bool:
    try:
        return any(child.is_file() and release_path_protected(child.relative_to(directory))
                   for child in directory.rglob("*"))
    except OSError:
        return True


def release_path_excluded(path: Path, relative: Path) -> bool:
    # Required by torch._inductor even for CPU inference.
    if relative.parts[-3:] == ("torch", "_inductor", "test_operators.py"):
        return False
    if release_path_protected(relative):
        return False
    name = path.name.lower()
    site_package_scope = bool(relative.parts) and relative.parts[0] == "python"
    if path.is_dir():
        if site_package_scope and name in RELEASE_EXCLUDED_DIRS and _has_protected_file(path):
            return False
        return name in RELEASE_EXCLUDED_DIRS
    if site_package_scope and any(part.lower() in RELEASE_EXCLUDED_DIRS
                                 for part in relative.parts[:-1]):
        return True
    if name.endswith((".pyc", ".pyo")) and path.with_suffix(".py").is_file():
        return True
    if site_package_scope and path.suffix.lower() in SITE_ONLY_EXCLUDED_SUFFIXES:
        return True
    return (
        name in RELEASE_EXCLUDED_FILES
        or name.startswith(".coverage.")
        # 只按 test_ 前缀剔除测试模块。曾用 stem 以 _test 结尾的规则，
        # 误删了 scipy/stats/_page_trend_test.py 这类库自身的私有模块，
        # 导致随包 sklearn 导入失败（实测：No module named
        # 'scipy.stats._page_trend_test'）。测试目录本身已在
        # RELEASE_EXCLUDED_DIRS 中整体剔除，不需要再按后缀猜。
        or name.endswith((".py", ".pyi", ".pyc", ".pyo"))
        and name.startswith("test_")
        or name.endswith((".orig", ".rej", ".swp", ".swo", "~"))
    )


def release_copy_ignore(directory: str, names: list[str]) -> set[str]:
    parent = Path(directory)
    if any((parent / name).is_symlink() for name in names):
        raise ValueError("Symbolic links are not permitted in application sources")
    try:
        rel_dir = parent.resolve().relative_to(ROOT.resolve())
    except (OSError, ValueError):
        rel_dir = Path(parent.name)
    ignored: set[str] = set()
    for name in names:
        path = parent / name
        rel = rel_dir / name
        # C++ 内核随包分发的是预编译并签名的 pygmalion_core.dll（位于安装根目录），
        # app/ 里只需要 ctypes 桥接 .py；C++ 源码/头文件/CMake/third_party 属于开发期
        # 构建输入，既非运行时依赖，也会触发 release_policy 的 application data 拒绝。
        if rel.parts[:2] == ("core", "cpp_core"):
            if len(rel.parts) >= 3 and rel.parts[2] in {
                "src", "include", "third_party", "tests", "build", "__pycache__",
            }:
                ignored.add(name)
                continue
            if path.is_file() and (name == "CMakeLists.txt" or path.suffix.lower() != ".py"):
                ignored.add(name)
                continue
        if release_path_excluded(path, Path(parent.parent.name, parent.name, name)) or (
            path.is_file() and name.lower().endswith((".pyc", ".pyo"))
        ):
            ignored.add(name)
    return ignored


def prune_release_tree(root_dir: Path, dry: bool = False) -> int:
    removed = 0
    for directory, dirs, files in os.walk(root_dir, followlinks=False):
        parent = Path(directory)
        for name in dirs[:]:
            path = parent / name
            relative = path.relative_to(root_dir)
            if release_path_protected(relative):
                dirs.remove(name)
            elif release_path_excluded(path, relative):
                dirs.remove(name)
                if not dry:
                    if path.is_symlink():
                        path.unlink()
                    else:
                        shutil.rmtree(path)
                removed += 1
        for name in files:
            path = parent / name
            if release_path_excluded(path, path.relative_to(root_dir)):
                if not dry:
                    path.unlink()
                removed += 1
    return removed


def prune_bytecode(root_dir: Path) -> int:
    """删掉装配过程中留在随包运行时里的字节码，返回删除条目数。

    ``.pyc`` 是构建机这次装配跑出来的产物（pip 安装 + 冒烟导入都会生成），
    跟着安装包出去没有意义：目标机首次导入时会按自己的解释器重新生成。
    不清理的话实测会带进 890 个 ``__pycache__`` 目录 / 8779 个 ``.pyc``，
    既让安装包变脏，也让「包里的东西 == 当前源码 + 上游 wheel」这句话不成立。

    范围 = 整个 bundle（``app/`` 源码树 + ``python/Lib/site-packages``）。
    清完不影响运行，冒烟已经用 ``-B`` 避免再次生成。
    """
    if not root_dir.is_dir():
        return 0
    removed = 0
    for path in sorted(root_dir.rglob("__pycache__"), key=lambda p: -len(str(p))):
        if path.is_dir() and not path.is_symlink() and not getattr(path, "is_junction", lambda: False)():
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
    for path in list(root_dir.rglob("*.pyc")) + list(root_dir.rglob("*.pyo")):
        if (path.is_file() and (path.with_suffix(".py").is_file()
                or root_dir.name == "app" or path.relative_to(root_dir).parts[0] == "app")
                and not release_path_protected(path.relative_to(root_dir))):
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    return removed


def copy_app_tree(app_dir: Path) -> None:
    """把内核源码复制进随包的 ``app/``。

    **先删后拷**：``copytree(dirs_exist_ok=True)`` 只合并、不清空，于是源码里
    已删除或改名的模块会永远留在打包目录里随包分发，本机跑过一遍留下的
    ``__pycache__`` 也一样带进去。``app/`` 的内容全部来自 ``APP_DIRS`` /
    ``APP_FILES``，是纯生成物，整体重建才符合「包里只有当前源码」。
    """
    if app_dir.exists():
        shutil.rmtree(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    for name in APP_DIRS:
        src = ROOT / name
        if src.is_symlink() or not src.is_dir():
            sys.exit(f"❌ 源码目录缺失：{src}")
        shutil.copytree(src, app_dir / name, dirs_exist_ok=True, ignore=release_copy_ignore)
    for name in APP_FILES:
        src = ROOT / name
        if src.is_symlink():
            raise ValueError("Linked application file")
        if src.exists():
            dest = app_dir / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
    print(f"    [app ] {', '.join(APP_DIRS)} + {', '.join(APP_FILES)}")


def copy_license_bundle(dest: Path) -> None:
    """把许可证文件复制到安装包资源根（FF-15）。

    ADR-001 Rev.5：对外分发的安装包必须内含与仓库根逐字节一致的 AGPL-3.0
    许可全文；根目录若存在 NOTICE 则一并保留。放在 bundle/ 根 = 安装后的
    $RESOURCE 根，用户能在安装目录里直接看到许可文本。
    """
    sys.path.insert(0, str(ROOT))
    try:
        from core.license_bundle import install_license_bundle

        written = install_license_bundle(dest)
    except Exception as exc:
        sys.exit(f"❌ 许可文件写入失败（FF-15 要求产出物内含许可全文）：{exc}")
    if not written:
        sys.exit("❌ 仓库根找不到 LICENSE —— 无法产出合规的安装包（FF-15）")
    names = {Path(name).name for name in written}
    has_license = any(n.startswith(("LICENSE", "COPYING")) for n in names)
    has_notice = any(n.startswith("NOTICE") for n in names)
    if not has_license or not has_notice:
        sys.exit(
            "❌ 许可文件不完整（LICENSE 与 NOTICE 必须同时存在）—— "
            "FF-15 要求第三方署名随安装包分发"
        )
    print(f"    [许可] {', '.join(written)} → {dest}")


def copy_binary(src: Path, dest: Path, label: str) -> None:
    if not src.exists():
        sys.exit(f"❌ 缺少 {label}：{src}\n   请先构建（见脚本 docstring 的 --go-exe / "
                 f"--face-tracker-exe）。")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    print(f"    [bin ] {label} → {dest.name}  {human(dest.stat().st_size)}")


def copy_cpp_core_dll(src: Path, dest_root: Path, record: dict) -> str:
    """Stage the prebuilt C++17 core DLL at the bundle root (next to the shell).

    Rejects missing files, symlinks and non-PE payloads without deleting the
    caller's source file. Callers must Authenticode-sign the staged copy before
    compiling the installer.
    """
    if src.is_symlink() or not src.is_file():
        raise ValueError(f"C++ core DLL missing or linked: {src}")
    try:
        with src.open("rb") as stream:
            magic = stream.read(2)
    except OSError as exc:
        raise ValueError(f"C++ core DLL unreadable: {src}") from exc
    if magic != b"MZ":
        raise ValueError(f"C++ core DLL is not a Windows PE binary: {src}")
    actual = sha256_file(src)
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / "pygmalion_core.dll"
    shutil.copy2(src, dest)
    if sha256_file(dest) != actual:
        raise ValueError("C++ core DLL copy verification failed")
    record["pygmalion_core.dll"] = actual
    print(f"    [dll ] pygmalion_core.dll {human(dest.stat().st_size)} (sha256 {actual[:12]}…)")
    return actual


def copy_pinned_resource(src: Path, dest: Path, expected: str, record: dict) -> None:
    """Verify an approved local resource without deleting a rejected source."""
    if src.is_symlink() or not src.is_file() or sha256_file(src) != expected:
        raise ValueError(f"Runtime resource missing or digest mismatch: {src.name}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    if sha256_file(dest) != expected:
        raise ValueError(f"Runtime resource copy verification failed: {src.name}")
    record[dest.parent.name + "/" + dest.name] = expected


def copy_pose_resource(models_dir: Path, cache: Path, offline: bool,
                       record: dict, source: Path | None = None) -> None:
    """Include the required dance model in default builds as well as overrides."""
    try:
        from scripts.release_policy import MODEL_HASHES
    except ModuleNotFoundError:
        from release_policy import MODEL_HASHES
    if source is None:
        local = ROOT / "models" / POSE_LANDMARKER_NAME
        source = (local if local.is_file() else
                  download(POSE_LANDMARKER_URL, cache / POSE_LANDMARKER_NAME, offline=offline))
    copy_pinned_resource(source, models_dir / POSE_LANDMARKER_NAME,
                         MODEL_HASHES[POSE_LANDMARKER_NAME], record)


def copy_sam2_resources(models_dir: Path, cache: Path, offline: bool, record: dict) -> None:
    try:
        from scripts.release_policy import SAM2_RESOURCE_HASHES
    except ModuleNotFoundError:
        from release_policy import SAM2_RESOURCE_HASHES
    revision = "b9034919d2d898944252ac8984061e0efa48ed21"
    base = "https://huggingface.co/onnx-community/sam2.1-hiera-tiny-ONNX/resolve/" + revision + "/"
    for name, expected in SAM2_RESOURCE_HASHES.items():
        source = ROOT / "models" / "sam2" / name
        if not source.is_file():
            if name == "provenance.json":
                raise ValueError("Missing checked-in SAM 2.1 provenance record")
            url = ("https://raw.githubusercontent.com/facebookresearch/sam2/main/LICENSE" if name == "LICENSE-SAM2.txt"
                   else base + ("onnx/" if ".onnx" in name else "") + name)
            source = download(url, cache / "sam2" / name, offline=offline)
        copy_pinned_resource(source, models_dir / "sam2" / name, expected, record)
    print("    [sam2] 4 model resources, 3 configs, license and provenance verified")


def copy_anime_head_resources(models_dir: Path, record: dict) -> bool:
    try:
        from scripts.release_policy import ANIME_HEAD_RESOURCE_HASHES
    except ModuleNotFoundError:
        from release_policy import ANIME_HEAD_RESOURCE_HASHES
    source = ROOT / "models"
    if not (source / "anime-head.onnx").is_file():
        print("    [head] Optional head parser absent. Existing segmentation remains available.")
        return False
    for name, expected in ANIME_HEAD_RESOURCE_HASHES.items():
        copy_pinned_resource(source / name, models_dir / name, expected, record)
    print("    [head] Anime head parser, license and export provenance verified")
    return True


def smoke_test(bundle: Path) -> dict:
    """用随包解释器校验导入，并返回实测到的 onnxruntime provider 列表。"""
    py = bundle / "python" / "python.exe"
    if not py.exists():
        print("  [跳过] 未找到 python.exe，无法冒烟")
        return {}
    if platform.system() != "Windows":
        print("  [跳过] 非 Windows 宿主，无法执行 win_amd64 解释器")
        return {}
    full = any((bundle / "models" / name).is_dir() for name in ("sd15-inpaint", "anime-body"))
    required = SMOKE_REQUIRED + (["torch", "torchvision", "diffusers", "transformers",
                                 "accelerate", "safetensors", "OpenGL.GL", "live2d.v3"] if full else [])
    probes = list(dict.fromkeys(required + SMOKE_OPTIONAL))
    code = (
        "import importlib, json\n"
        + ("from core.optional_runtime import activate\n"
           "root = activate('diffusion')\n"
           "assert root is not None and root.name == 'diffusion-packages'\n"
           "from diffusers import StableDiffusionInpaintPipeline, DPMSolverMultistepScheduler\n"
           if full else "")
        + f"mods = {json.dumps(probes)}\n"
        "res = {}\n"
        "for m in mods:\n"
        "    try:\n"
        "        importlib.import_module(m)\n"
        "        res[m] = 'ok'\n"
        "    except Exception as e:\n"
        "        res[m] = 'FAIL: %s' % e\n"
        "try:\n"
        "    import onnxruntime as _ort\n"
        "    res['__ORT_PROVIDERS__'] = _ort.get_available_providers()\n"
        "except Exception as e:\n"
        "    res['__ORT_PROVIDERS__'] = 'FAIL: %s' % e\n"
        "print('__SMOKE__' + json.dumps(res))\n"
    )
    print("  [冒烟] 用随包解释器校验导入 ...")
    # `-B` + PYTHONDONTWRITEBYTECODE：冒烟 import 的正是 app/ 里的源码树
    # （core.version、live2d_builder.pipeline），不加这两个开关，解释器会把
    # __pycache__ 写进**随包的 app/** —— 实测一次装配留下 10 个目录 / 34 个 .pyc。
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    for key in ("LIVE2D_DATA_DIR", "LIVE2D_OPTIONAL_DATA_DIR", "LIVE2D_DIFFUSION_PACKAGES"):
        env.pop(key, None)
    env["HF_HUB_OFFLINE"] = "1"
    import tempfile
    with tempfile.TemporaryDirectory(prefix="studio-smoke-") as isolated:
        env["LIVE2D_DATA_DIR"] = isolated
        proc = subprocess.run([str(py), "-B", "-c", code], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=900, env=env)
    line = ""
    for out in (proc.stdout, proc.stderr):
        for l in (out or "").splitlines():
            if l.startswith("__SMOKE__"):
                line = l[len("__SMOKE__"):]
    if not line:
        sys.exit(f"❌ 冒烟未产出结果（随包解释器无法运行）。\nstdout:\n{proc.stdout}\n"
                 f"stderr:\n{proc.stderr}")
    res = json.loads(line)
    providers = res.pop("__ORT_PROVIDERS__", None)
    failed_required = []
    for m in required:
        if res.get(m) != "ok":
            failed_required.append(f"{m}: {res.get(m)}")
    for m in SMOKE_OPTIONAL:
        if res.get(m) != "ok":
            print(f"    [warn] 可选模块不可用 {m}: {res.get(m)}")
    if failed_required:
        sys.exit("❌ 必装模块导入失败：\n  " + "\n  ".join(failed_required))
    print(f"    [ok  ] 必装 {len(required)} 项全部可导入")

    # GPU 运行时闸门：Windows 基础包必须带 DmlExecutionProvider。
    # onnxruntime 与 onnxruntime-directml 共用 onnxruntime/ 目录，任何把 CPU 版
    # 拉回来的依赖（rembg[cpu] 就是那个）都会**静默**顶掉 DirectML —— pip 不报错、
    # 导入也成功，只有分层的真实耗时回到 CPU。所以这里必须实测并硬失败。
    if isinstance(providers, str) and providers.startswith("FAIL"):
        sys.exit(f"❌ 随包 onnxruntime 无法枚举 provider：{providers}")
    if not isinstance(providers, list):
        sys.exit("❌ 冒烟未取到 onnxruntime provider 列表（不能假定 GPU 运行时到位）")
    print(f"    [ort ] providers = {providers}")
    if "DmlExecutionProvider" not in providers:
        sys.exit(
            "❌ 随包 onnxruntime 缺少 DmlExecutionProvider —— 分层的 GPU 加速不会生效。\n"
            "   最常见原因：某个依赖（rembg[cpu] 等）把 CPU 版 onnxruntime 装了回来，\n"
            "   两个发行名共用 onnxruntime/ 目录，后装的覆盖前装的。\n"
            f"   实测 provider：{providers}"
        )
    return {"ort_providers": providers}


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description="装配原生 Windows 桌面安装包运行时资源目录",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dest", default=str(ROOT / "desktop" / "bundle"),
                    help="产物根目录（默认 desktop/bundle）")
    ap.add_argument("--cache-dir", default=str(ROOT / ".cache" / "desktop-bundle"),
                    help="下载缓存目录")
    ap.add_argument("--requirements", default=str(DEFAULT_REQUIREMENTS),
                    help="桌面依赖清单（默认 requirements.desktop.txt）")
    ap.add_argument("--go-exe", default=str(ROOT / "api" / "live2d-api.exe"),
                    help="Go 后端可执行文件")
    ap.add_argument("--face-tracker-exe",
                    default=str(_default_tracker_exe()),
                    help="原生面捕可执行文件（默认 C++ build/ 优先，Rust release/ 兜底）")
    ap.add_argument("--cpp-core-dll", type=Path, default=None,
                    help="已构建的 C++17 内核 pygmalion_core.dll 路径（默认自动探测 "
                         "core/cpp_core/build/Release/pygmalion_core.dll）")
    ap.add_argument("--skip-python", action="store_true", help="复用已解压的 python/")
    ap.add_argument("--skip-wheels", action="store_true", help="跳过 wheel 下载/安装")
    ap.add_argument("--skip-app", action="store_true", help="跳过源码树复制")
    ap.add_argument("--skip-native", action="store_true", help="跳过 exe/dll/模型复制")
    ap.add_argument("--isnet-anime-onnx", default="",
                    help="本地 isnet-anime.onnx 权重路径（默认优先用 models/rembg/"
                         "isnet-anime.onnx，其次联网下载）")
    ap.add_argument("--sd15-inpaint-dir", type=Path,
                    help="显式加入已下载的固定版本 SD 1.5 补画模型及许可证，仍逐文件校验 SHA256")
    ap.add_argument("--anime-body-dir", type=Path,
                    help="显式加入固定版本 anime-body 精细分层模型及许可证，仍逐文件校验 SHA256")
    ap.add_argument("--pose-landmarker", type=Path,
                    help="显式加入固定版本 MediaPipe pose_landmarker.task")
    ap.add_argument("--skip-download", action="store_true",
                    help="完全离线：只用缓存中已有的下载物")
    ap.add_argument("--no-smoke-test", action="store_true", help="不跑随包解释器冒烟")
    ap.add_argument("--include-optional-models", action="store_true",
                    help="把 LaMa/SCHP/SAM2 可选大模型也装入基础包（默认不装，由应用内按需下载）")
    return ap


def main() -> int:
    args = build_parser().parse_args()

    dest = Path(args.dest)
    cache = Path(args.cache_dir)
    requirements = Path(args.requirements)
    offline = args.skip_download

    if not requirements.exists():
        sys.exit(f"❌ 依赖清单不存在：{requirements}")
    if platform.system() != "Windows":
        print(
            "⚠  当前宿主非 Windows。轮子标签已钉在随包解释器上（--platform/\n"
            "   --python-version/--abi），环境标记由 flatten_requirements() 按同一口径\n"
            "   自行求值（pip 自己不做这件事），所以**解析出来的依赖集合**与 Windows\n"
            "   宿主机一致；但第 5 步冒烟要在随包的 win_amd64 解释器里真跑，非 Windows\n"
            "   宿主只能跳过 —— 而 DmlExecutionProvider 这道 GPU 闸门正是冒烟的一部分。\n"
            "   正式出包仍须在 Windows 上装配并跑完整冒烟。")

    # Pure-native release gate: zero local Web UI or Tauri WebView assets may
    # exist in the repo or assembled bundle; verify the headless Go engine binary.
    for forbidden_dir in (ROOT / "web", ROOT / "api" / "webui", ROOT / "desktop" / "src"):
        if forbidden_dir.exists():
            sys.exit(f"Pure-native gate FAILED: legacy web/tauri directory still present: {forbidden_dir}")
    go_exe_path = Path(args.go_exe)
    if not go_exe_path.is_file():
        sys.exit(f"Pure-native gate FAILED: headless Go engine binary missing: {go_exe_path}")
    go_sha256 = sha256_file(go_exe_path)
    native_engine_record = {
        "embedded_web_ui": False,
        "go_sha256": go_sha256,
    }

    hashes = load_hashes()
    record: dict = {}
    dest.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)

    print("=" * 68)
    print(" Pygmalion Studio — 桌面运行时装配")
    print(f" 产物: {dest}")
    print(f" 缓存: {cache}")
    print("=" * 68)

    # ---- 1) 嵌入式 Python ----
    print("[1/5] 嵌入式 CPython")
    python_dir = dest / "python"
    site_packages = python_dir / "Lib" / "site-packages"
    if args.skip_python and (python_dir / f"{PYTHON_TAG}.zip").exists():
        print("  [跳过] 复用已有 python/")
    else:
        if python_dir.exists():
            shutil.rmtree(python_dir)
        zip_path = download(PYTHON_EMBED_URL, cache / f"python-{PYTHON_VERSION}-embed-amd64.zip",
                            offline=offline)
        verify_hash(zip_path, hashes.get("python-embed", ""), "python-embed", record)
        extract_zip(zip_path, python_dir)
        print(f"    [zip ] 解压 → {python_dir}")
    patch_pth(python_dir)
    write_sitecustomize(site_packages)

    # ---- 2) 依赖轮子（离线装配进 site-packages）----
    print("[2/5] Python 依赖（离线 wheel → site-packages）")
    if args.skip_wheels:
        print("  [跳过] --skip-wheels")
    else:
        wheels_dir = cache / "wheels"
        download_wheels(requirements, wheels_dir, offline)
        install_wheels(requirements, wheels_dir, site_packages)
        if args.sd15_inpaint_dir or args.anime_body_dir:
            full_requirements = ROOT / "requirements.desktop.diffusion.txt"
            full_cache = cache / "diffusion" / "wheels"
            download_wheels(full_requirements, full_cache, offline)
            install_wheels(full_requirements, full_cache, python_dir / "Lib/diffusion-packages")
        print(f"    [site] site-packages = {human(dir_size(site_packages))}")

    # ---- 3) Python 工程源码树 ----
    print("[3/5] Python 源码树 → app/")
    if args.skip_app:
        print("  [跳过] --skip-app")
    else:
        copy_app_tree(dest / "app")

    # ---- 3b) 许可证全文（FF-15：安装包必须内含许可声明）----
    print("[3b/5] 许可证全文 → bundle 根")
    copy_license_bundle(dest)

    # ---- 4) 原生二进制 / DLL / 模型 ----
    print("[4/5] 原生二进制、ONNX Runtime、YuNet 模型")
    staged_cpp_sha = None
    if args.skip_native:
        print("  [跳过] --skip-native")
    else:
        copy_binary(Path(args.go_exe), dest / "live2d-api.exe", "Go 后端")
        copy_binary(Path(args.face_tracker_exe), dest / "face_tracker.exe", "原生面捕")

        cpp_dll = args.cpp_core_dll
        if cpp_dll is None:
            default_cpp = ROOT / "core" / "cpp_core" / "build" / "Release" / "pygmalion_core.dll"
            cpp_dll = default_cpp if default_cpp.is_file() else None
        staged_cpp_sha = None
        if cpp_dll is not None:
            try:
                staged_cpp_sha = copy_cpp_core_dll(Path(cpp_dll), dest, record)
            except ValueError as exc:
                sys.exit(str(exc))
        else:
            print("    [info] 未提供 pygmalion_core.dll，Python/NumPy 回退可用")

        ort_zip = download_any(ONNXRUNTIME_URLS,
                               cache / ONNXRUNTIME_ARTIFACT,
                               offline=offline)
        extract_dir = cache / f"ort-{ONNXRUNTIME_VERSION}"
        dll = extract_dir / ONNXRUNTIME_INNER
        if not dll.is_file():
            # 校验失败会删掉 dll 再退出；此时解压目录还在，必须重解压而不是报缺失。
            if extract_dir.is_dir():
                shutil.rmtree(extract_dir)
            extract_zip(ort_zip, extract_dir)
            dll = extract_dir / ONNXRUNTIME_INNER
        if not dll.is_file():
            sys.exit(f"❌ 在 {extract_dir} 中未找到 {ONNXRUNTIME_INNER}"
                     "（NuGet 包布局变化？）")
        verify_hash(dll, hashes.get("onnxruntime-dll", ""), "onnxruntime-dll",
                    record, evict=ort_zip)
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dll, dest / "onnxruntime.dll")
        print(f"    [dll ] onnxruntime.dll {human((dest / 'onnxruntime.dll').stat().st_size)}")

        models_dir = dest / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        yunet = download(YUNET_URL, cache / YUNET_NAME, offline=offline)
        verify_hash(yunet, hashes.get("yunet-onnx", ""), "yunet-onnx", record)
        shutil.copy2(yunet, models_dir / YUNET_NAME)
        print(f"    [onnx] models/{YUNET_NAME}")

        # C++ 版面捕的 478 点网格（含虹膜）：缺失时原生链路只能回退 YuNet 5 点。
        mesh_src = ROOT / "models" / "face" / "face_landmark_478.onnx"
        if mesh_src.is_file() and mesh_src.stat().st_size > 0:
            from release_policy import OPTIONAL_MODEL_HASHES
            expected = OPTIONAL_MODEL_HASHES.get("face_landmark_478.onnx")
            if expected:
                copy_pinned_resource(mesh_src, models_dir / "face_landmark_478.onnx", expected, record)
                copy_pinned_resource(mesh_src.with_name("LICENSE-face478.txt"), models_dir / "LICENSE-face478.txt",
                                     OPTIONAL_MODEL_HASHES["LICENSE-face478.txt"], record)
            else:
                print("    [info] 478-point ONNX is user-configurable and has no approved release digest")
        else:
            print("    [info] 未提供可选 models/face/face_landmark_478.onnx，"
                  "原生面捕使用 YuNet 5 点模式")

        landmarker = download(FACE_LANDMARKER_URL, cache / FACE_LANDMARKER_NAME,
                              offline=offline)
        verify_hash(landmarker, hashes.get("face-landmarker-task", ""),
                    "face-landmarker-task", record)
        shutil.copy2(landmarker, models_dir / FACE_LANDMARKER_NAME)
        print(f"    [task] models/{FACE_LANDMARKER_NAME}")

        # ISNet 动漫前景权重：分层质量的地基。缺失时 rembg 会尝试联网下载，
        # 离线/内网下必然失败 → 分层静默退化成颜色启发式（脸/眼睛全丢）。
        rembg_dir = models_dir / "rembg"
        rembg_dir.mkdir(parents=True, exist_ok=True)
        local_isnet = Path(args.isnet_anime_onnx) if args.isnet_anime_onnx else \
            ROOT / "models" / "rembg" / ISNET_ANIME_NAME
        if local_isnet.is_file() and local_isnet.stat().st_size > 0:
            isnet = local_isnet
            print(f"    [本地] 使用已有权重 {isnet}")
        else:
            isnet = download_any(ISNET_ANIME_URLS, cache / ISNET_ANIME_NAME,
                                 offline=offline)
        verify_hash(isnet, hashes.get("isnet-anime-onnx", ""),
                    "isnet-anime-onnx", record)
        shutil.copy2(isnet, rembg_dir / ISNET_ANIME_NAME)
        if args.include_optional_models:
            # 仅离线完整包/开发调试使用：基础安装包不带这些可选大模型，
            # 由应用内 /api/models/optional 按需下载到用户数据目录。
            for filename, url, expected in (
                ("schp.onnx", "https://huggingface.co/pirocheto/schp-lip-20/resolve/7c0028fe34dcd8bd534ffa291a9086cdc856e4a9/onnx/schp-lip-20-int8-static.onnx",
                 "871c9e209dc67d6be61c73dcc79cb49e638fcf5bbc35a19b4c7429eba0bfc046"),
                ("lama.onnx", "https://huggingface.co/sapienkit/LaMa-ONNX/resolve/0153b00d76c01058d825296ee162b46ff75ce05d/lama_fp32.onnx",
                 "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6"),
            ):
                path = download_any((url,), cache / filename, offline=offline)
                verify_hash(path, expected, filename, record)
                shutil.copy2(path, models_dir / filename)
            copy_sam2_resources(models_dir, cache, offline, record)
        else:
            print("    [opt ] 跳过可选大模型（LaMa/SCHP/SAM2），由应用内按需下载")
        copy_anime_head_resources(models_dir, record)
        if args.sd15_inpaint_dir:
            from release_policy import SD15_RESOURCE_HASHES
            for relative, expected in SD15_RESOURCE_HASHES.items():
                _, name = relative.split("/", 1)
                copy_pinned_resource(args.sd15_inpaint_dir / name, models_dir / relative, expected, record)
        if args.anime_body_dir:
            from release_policy import ANIME_BODY_RESOURCE_HASHES
            for relative, expected in ANIME_BODY_RESOURCE_HASHES.items():
                name = relative.split("/", 1)[1]
                copy_pinned_resource(args.anime_body_dir / name, models_dir / relative, expected, record)
        copy_pose_resource(models_dir, cache, offline, record, args.pose_landmarker)
        print(f"    [onnx] models/rembg/{ISNET_ANIME_NAME}  "
              f"{human((rembg_dir / ISNET_ANIME_NAME).stat().st_size)}")

    # Only individually approved runtime assets may enter a release. Never
    # recursively copy a development model directory into an installer.

    # ---- 5) 冒烟 + BUILD-INFO ----
    print("[5/5] 冒烟校验与 BUILD-INFO")
    pruned_release = prune_release_tree(dest)
    if pruned_release:
        print(f"  [prune] 清掉 {pruned_release} 项测试与开发残留")
    smoke_info = {} if args.no_smoke_test else smoke_test(dest)
    # 冒烟之后收口一次：随包运行时（site-packages + app/）里不该有本机生成的字节码。
    # 只扫 app/ 会漏掉 pip 安装留下的 __pycache__（实测 890 个目录 / 8779 个 .pyc），
    # 那些纯属构建期残留，进安装包只会让产物变脏变大。
    pruned = prune_bytecode(dest)
    if pruned:
        print(f"  [prune] 清掉随包运行时内 {pruned} 项构建期字节码")

    try:
        if sha256_file(go_exe_path) != go_sha256:
            raise ValueError("装配期间无头 Go 引擎二进制发生变化")
        bundled_go = dest / "live2d-api.exe"
        if not bundled_go.is_file() or sha256_file(bundled_go) != go_sha256:
            raise ValueError("随包 Go 二进制与已校验的无头引擎构建不一致")
        if staged_cpp_sha is not None:
            bundled_cpp = dest / "pygmalion_core.dll"
            if not bundled_cpp.is_file() or sha256_file(bundled_cpp) != staged_cpp_sha:
                raise ValueError("随包 C++ 内核 DLL 在装配期间发生变化")
    except (OSError, ValueError) as exc:
        sys.exit(f"Pure-native engine gate FAILED: {exc}")

    sizes = {
        "python": dir_size(dest / "python"),
        "app": dir_size(dest / "app"),
        "models": dir_size(dest / "models"),
        "total": dir_size(dest),
    }
    info = {
        "product": "Pygmalion Studio",
        "native_headless_engine": native_engine_record,
        "native_shell": native_shell_provenance(dest),
        "python_embed": PYTHON_VERSION,
        "onnxruntime": ONNXRUNTIME_VERSION,
        # 随包 Python 的分层运行时 provider（装配期实测，不是声明值）。
        "ort_providers": smoke_info.get("ort_providers", []),
        "yunet": YUNET_NAME,
        "sha256": record,
        "sizes_bytes": sizes,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **source_provenance(),
    }
    (dest / "BUILD-INFO.json").write_text(
        json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.path.insert(0, str(ROOT))
    from scripts.release_policy import write_inventory
    try:
        release_inventory = write_inventory(dest)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
    print(f"  [audit] {release_inventory['file_count']} resources verified")

    print("-" * 68)
    print(" 体积：")
    for k in ("python", "app", "models", "total"):
        print(f"   {k:8} {human(sizes[k])}")
    print(f" BUILD-INFO.json 已写入 {dest / 'BUILD-INFO.json'}")
    if info.get("git_commit"):
        print(f" 源码：{info['git_commit'][:12]}"
              f"（{info.get('git_describe') or '无 tag'}）"
              f"{' ⚠ 工作树有未提交改动' if info.get('git_dirty') else ''}")
    else:
        print("  ⚠ 取不到 git 信息，BUILD-INFO 里没有源码版本 —— 这份产物日后无法定代次。")
    missing = [k for k in ("python-embed", "yunet-onnx", "onnxruntime-dll",
                           "face-landmarker-task", "isnet-anime-onnx")
               if not hashes.get(k)]
    if missing:
        print("\n 提示：以下下载物尚未在锁定表中固定 SHA256，已实测并记录到 "
              "BUILD-INFO.json。")
        print(f"        复核无误后请回填 {HASHES_FILE.relative_to(ROOT)} 转为强制校验：")
        for k in missing:
            print(f'         "{k}": "{record.get(k, "")}"')
    print("=" * 68)
    print(" ✅ 装配完成。下一步：cargo build --release --locked --manifest-path native/studio/Cargo.toml，"
          "再用 Inno Setup 6 编译 desktop/studio-preview.iss")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
