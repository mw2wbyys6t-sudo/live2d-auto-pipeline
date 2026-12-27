"""Fail-closed checks for the production UI embedded by the desktop Go binary."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent.parent


class AssetParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script" and attrs.get("src"):
            self.assets.append(attrs["src"])
        if tag == "link" and attrs.get("rel") in ("stylesheet", "preload", "modulepreload"):
            if attrs.get("href"):
                self.assets.append(attrs["href"])


def inventory(directory: Path) -> dict:
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file() and p.name != ".gitkeep"}


def validate_export(root: Path) -> dict:
    out = root / "web/out"
    build = root / "web/.next/BUILD_ID"
    detail = root / "web/.next/export-detail.json"
    if not build.is_file() or not build.read_text(encoding="utf-8").strip() or not detail.is_file():
        raise ValueError("缺少生产 BUILD_ID 或静态导出完成记录，请重新运行 NEXT_STATIC_EXPORT=1 npm run build")
    metadata = json.loads(detail.read_text(encoding="utf-8"))
    if metadata.get("success") is not True or Path(metadata.get("outDirectory", "")).resolve() != out.resolve():
        raise ValueError("静态导出未成功或输出目录不匹配")
    inputs = []
    for directory, dirs, names in os.walk(root / "web"):
        dirs[:] = [name for name in dirs if name not in {"node_modules", ".next", "out", ".git"}
                   and not name.startswith(".desktop-backup-")]
        inputs.extend(Path(directory) / name for name in names)
    if any(p.stat().st_mtime_ns > build.stat().st_mtime_ns for p in inputs):
        raise ValueError("静态导出早于前端输入，请重新构建")
    required = {"index.html", "help.html", "voice.html", "pet.html", "characters/[id].html"}
    pages = root / "web/pages"
    for p in pages.rglob("*"):
        if p.suffix not in {".tsx", ".ts", ".jsx", ".js"} or p.name.startswith("_") or "api" in p.relative_to(pages).parts:
            continue
        route = p.relative_to(pages).with_suffix("").as_posix()
        if route.endswith("/index"):
            route = route[:-6]
        required.add(route + ".html")
    files = inventory(out)
    private = [name for name in files
               if name.lower() == 'nova-source.png' or name.lower().startswith('nova/')]
    if private:
        raise ValueError('Private development fixtures found in production export: ' + ', '.join(private))
    manifest = root / "web/.next/build-manifest.json"
    if not manifest.is_file():
        raise ValueError("缺少 Next 生产资源清单 build-manifest.json")

    def check_manifest(value):
        if isinstance(value, dict):
            for item in value.values():
                check_manifest(item)
        elif isinstance(value, list):
            for item in value:
                check_manifest(item)
        elif isinstance(value, str) and value.endswith((".js", ".css")):
            asset = value.removeprefix("/_next/").removeprefix("_next/")
            if "_next/" + asset not in files:
                raise ValueError(f"Next 生产清单资源缺失：{value}")

    check_manifest(json.loads(manifest.read_text(encoding="utf-8")))
    loadable = root / "web/.next/react-loadable-manifest.json"
    if loadable.is_file():
        check_manifest(json.loads(loadable.read_text(encoding="utf-8")))
    for name in sorted(required):
        if name not in files or not (out / name).stat().st_size:
            raise ValueError(f"静态页面缺失或为空：{name}")

    def check_asset(url: str, parent: Path):
        parsed = urlsplit(url)
        if parsed.scheme == "data" or url.startswith("#"):
            return
        if parsed.scheme or parsed.netloc:
            raise ValueError(f"生产资源必须同源：{url}")
        path = unquote(parsed.path)
        if path.startswith('#'):
            return
        if not path:
            return
        path = re.sub(r"^(?:/_next-\d+)+/(?:_next/)?", "/_next/", path)
        target = (out / path.lstrip("/") if path.startswith("/") else parent.parent / path).resolve()
        if not target.is_relative_to(out.resolve()) or not target.is_file() or not target.stat().st_size:
            raise ValueError(f"引用资源缺失：{parent.relative_to(out)} -> {url}")

    for name in files:
        p = out / name
        if p.suffix not in {".html", ".js", ".mjs", ".css"}:
            continue
        text = p.read_text(encoding="utf-8")
        if any(marker in text for marker in ("/_next/webpack-hmr", "/react-refresh.js", '"buildId":"development"')):
            raise ValueError(f"发现开发资源：{name}")
        if p.suffix == ".html":
            parser = AssetParser()
            parser.feed(text)
            for url in parser.assets:
                check_asset(url, p)
            if name in required and not any("_next" in url and ".js" in url for url in parser.assets):
                raise ValueError(f"页面缺少生产 JS：{name}")
        if p.suffix == ".css":
            for match in re.finditer(r"url\(\s*['\"]?([^'\")]+)", text):
                check_asset(match[1].strip(), p)
        for match in re.finditer(r'''["'](/_next(?:-\d+)?/[^"'\s<>]+\.(?:js|css)(?:\?[^"'\s<>]*)?)["']''', text):
            check_asset(match[1], p)
    return {"build_id": build.read_text(encoding="utf-8").strip(), "files": files}


def validate_release_web(root: Path, go_exe: Path) -> dict:
    info = validate_export(root)
    embedded = inventory(root / "api/webui/dist")
    if info["files"] != embedded:
        raise ValueError("Go embed 目录与新鲜静态导出不一致，请在编译 Go 前完整复制")
    newest = max(p.stat().st_mtime_ns for p in (root / "api/webui/dist").rglob("*") if p.is_file())
    if not go_exe.is_file() or go_exe.stat().st_mtime_ns < newest:
        raise ValueError("Go 二进制缺失或早于 embed 静态文件，请重新编译")
    info["go_sha256"] = hashlib.sha256(go_exe.read_bytes()).hexdigest()
    return info


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("prepare", "export", "release"))
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--go-exe", type=Path)
    args = ap.parse_args()
    try:
        if args.action == "prepare":
            # Keep prior generated trees intact. Next must create a fresh export.
            token = uuid4().hex
            for relative in ("web/out", "web/.next", "api/webui/dist"):
                path = args.root / relative
                if path.exists():
                    path.rename(path.with_name(".desktop-backup-" + path.name + "-" + token))
            print("Previous generated trees preserved. Fresh production export required.")
        else:
            info = (validate_release_web(args.root, args.go_exe or args.root / "api/live2d-api.exe")
                    if args.action == "release" else validate_export(args.root))
            print(f"Production web gate OK: build={info['build_id']}, files={len(info['files'])}")
    except (OSError, ValueError) as exc:
        print(f"Production web gate FAILED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
