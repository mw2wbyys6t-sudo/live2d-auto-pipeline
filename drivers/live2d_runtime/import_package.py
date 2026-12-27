"""Validate and unpack a user-supplied Cubism runtime ZIP into a new directory."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
import zipfile

from drivers.live2d_runtime.native import validate_package

MAX_ARCHIVE = 128 * 1024 * 1024
MAX_EXPANDED = 512 * 1024 * 1024
MAX_FILE = 64 * 1024 * 1024
MAX_FILES = 2048
ALLOWED_EXTENSIONS = {'.json', '.moc3', '.png', '.jpg', '.jpeg', '.webp', '.wav', '.mp3', '.ogg', '.txt', '.md'}
WINDOWS_RESERVED = re.compile(r'^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)', re.IGNORECASE)


def safe_member(info):
    name = info.filename.replace('\\', '/')
    if not name or name.startswith('/') or len(name) > 240 or any(ord(c) < 32 for c in name):
        raise ValueError('模型包包含无效文件名')
    parts = name.rstrip('/').split('/')
    if any(not p or p in ('.', '..') or p.endswith((' ', '.'))
           or any(c in p for c in '<>:"|?*') or WINDOWS_RESERVED.match(p) for p in parts):
        raise ValueError('模型包包含越界路径或 Windows 保留文件名')
    mode = info.external_attr >> 16
    if stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)):
        raise ValueError('模型包不允许符号链接或特殊文件')
    if info.flag_bits & 1:
        raise ValueError('请先解密模型 ZIP 后再导入')
    path = PurePosixPath(*parts)
    if not info.is_dir() and path.suffix.lower() not in ALLOWED_EXTENSIONS and path.name.lower() not in ('license', 'notice', 'readme'):
        raise ValueError('模型包包含不支持的文件类型')
    return path


def inspect_archive(archive):
    entries = archive.infolist()
    if not entries or len(entries) > MAX_FILES:
        raise ValueError('模型包必须包含 1 至 2048 个文件条目')
    seen, total, result = set(), 0, []
    for info in entries:
        path = safe_member(info)
        key = unicodedata.normalize('NFC', path.as_posix()).casefold()
        if key in seen:
            raise ValueError('模型包包含大小写或 Unicode 形式重复的路径')
        seen.add(key)
        if info.file_size < 0 or info.file_size > MAX_FILE:
            raise ValueError('模型包单文件超过 64 MiB 限制')
        total += info.file_size
        if total > MAX_EXPANDED:
            raise ValueError('模型包解压大小超过 512 MiB 限制')
        result.append((info, path))
    return result


def check_core(moc):
    # Core parses untrusted binary data in a disposable process. A malformed MOC
    # cannot terminate the API or the extraction process.
    child = subprocess.run([sys.executable, '-B', '-m',
                            'drivers.live2d_runtime.moc3_consistency', str(moc)],
                           capture_output=True, timeout=25, check=False,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    lines = child.stdout.decode('utf-8', errors='replace').splitlines()
    for line in reversed(lines[-20:]):
        try:
            result = json.loads(line)
        except (ValueError, TypeError):
            continue
        if isinstance(result, dict) and result.get('ok') is True and child.returncode == 0:
            return
    raise ValueError('当前 Cubism Core 无法验证此 MOC3，请检查文件完整性与内核版本')


def import_package(archive, destination, *, verify_core=True):
    archive, destination = Path(archive).resolve(strict=True), Path(destination).resolve(strict=True)
    if archive.stat().st_size > MAX_ARCHIVE:
        raise ValueError('模型 ZIP 超过 128 MiB 限制')
    final = destination / 'package'
    if final.exists():
        raise ValueError('导入目标已有模型，原文件保持不变')
    staging = Path(tempfile.mkdtemp(prefix='.model-import-', dir=destination))
    try:
        with zipfile.ZipFile(archive) as source:
            entries = inspect_archive(source)
            written = 0
            for info, relative in entries:
                target = staging.joinpath(*relative.parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(info) as reader, target.open('xb') as writer:
                    size = 0
                    while chunk := reader.read(1024 * 1024):
                        size += len(chunk)
                        written += len(chunk)
                        if size > MAX_FILE or written > MAX_EXPANDED:
                            raise ValueError('模型包实际解压大小超过限制')
                        writer.write(chunk)
                    if size != info.file_size:
                        raise ValueError('模型包文件大小与目录记录不一致')
        manifests = sorted(staging.rglob('*.model3.json'))
        if not 1 <= len(manifests) <= 16:
            raise ValueError('模型包必须包含 1 至 16 个 .model3.json 文件')
        models = []
        for manifest in manifests:
            if manifest.stat().st_size > 8 * 1024 * 1024:
                raise ValueError('模型描述 JSON 超过 8 MiB 限制')
            path, data = validate_package(manifest)
            refs = data['FileReferences']
            if len(refs['Textures']) > 32:
                raise ValueError('模型贴图数量超过 32 张限制')
            from PIL import Image
            total_pixels = 0
            for name in refs['Textures']:
                texture = path.parent / name.replace('\\', '/')
                with Image.open(texture) as image:
                    if image.width > 16384 or image.height > 16384 or image.width * image.height > 64 * 1024 * 1024:
                        raise ValueError('模型贴图超过 16384 边长或 64M 像素限制')
                    total_pixels += image.width * image.height
                    image.verify()
                if total_pixels > 256 * 1024 * 1024:
                    raise ValueError('模型贴图总像素量超过 256M 限制')
            if verify_core:
                check_core(path.parent / refs['Moc'].replace('\\', '/'))
            models.append({'name': path.name[:-len('.model3.json')],
                           'manifest': path.relative_to(staging).as_posix(),
                           'core_consistency': bool(verify_core),
                           'texture_count': len(refs['Textures']),
                           'runtime_ready': False, 'qualified': False})
        staging.rename(final)
        with archive.open('rb') as stream:
            source_sha256 = hashlib.file_digest(stream, 'sha256').hexdigest()
        return {'models': models, 'file_count': len(entries), 'expanded_bytes': written,
                'source_sha256': source_sha256,
                'validation_scope': 'package_structure_and_core_consistency' if verify_core else 'package_structure_only'}
    finally:
        if staging.exists():
            shutil.rmtree(staging)
