#!/usr/bin/env python3
"""用无头 Chrome 逐帧渲染 ``?video=1`` 并编码成 10 秒竖屏 MP4（可选透明 WebM）。

为什么不用 playwright
--------------------
本机没有 playwright，但 Chrome 自带 CDP。播放器的录制模式（``?video=1``）把
"第 i 帧画什么"做成纯函数：``window.__video.renderFrame(i)`` 只依赖帧号，不读
``performance.now()``、不用随机数，也不启动 rAF。于是可以：

1. 起一个独立的无头 Chrome（自己的 profile，不与桌面实例抢 9222）；
2. 禁用缓存加载 ``http://127.0.0.1:<port>/?video=1``；
3. 逐帧调 ``renderFrame(i)``，再用 ``canvas.toDataURL('image/png')`` 取回
   1080×1920 的原始像素写盘（不经过窗口截图，不受窗口大小/缩放影响）；
4. ffmpeg 编码 H.264 / yuv420p / faststart，并生成联系表；加 ``--webm`` 时
   再跑一遍透明帧编 VP9（yuva420p）。

产物
----
* MP4：``output/video/<name>.mp4``
* 联系表：``output/video/<name>_contact_sheet.png``（12 帧）
* 透明 WebM：``output/video/<name>_alpha.webm``（可选）
* 逐帧读数与校验：``--report`` 指定的 JSON

用法::

    /tmp/venv-l2d/bin/python tools/render_video.py \
        --player-dir output/visual_test_gen_20261215/player \
        --out output/video/pygmalion_ai_v2_10s_1080x1920.mp4 --webm
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import websocket

ROOT = Path(__file__).resolve().parent.parent

CHROME = next((p for p in ("/opt/google/chrome/chrome",
                           "/usr/lib/chromium/chromium",
                           shutil.which("google-chrome") or "",
                           shutil.which("chromium") or "")
               if p and Path(p).exists()), "")
FFMPEG = shutil.which("ffmpeg") or "/usr/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/usr/bin/ffprobe"


# --------------------------------------------------------------- CDP 客户端


class CDP:
    """最小 CDP 封装：只做本脚本需要的事（导航/求值/收集控制台错误）。"""

    def __init__(self, ws_url: str, timeout: float = 180.0) -> None:
        self.ws = websocket.create_connection(ws_url, timeout=timeout)
        self.seq = 0
        self.console_errors: list[str] = []
        self.log_errors: list[str] = []

    def send(self, method: str, **params) -> dict:
        self.seq += 1
        self.ws.send(json.dumps({"id": self.seq, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.seq:
                if "error" in msg:
                    raise RuntimeError(f"{method} 失败: {msg['error']}")
                return msg.get("result", {})
            self._collect(msg)

    def _collect(self, msg: dict) -> None:
        method, params = msg.get("method"), msg.get("params") or {}
        if method == "Runtime.consoleAPICalled" and params.get("type") == "error":
            args = [str(a.get("value") or a.get("description") or "") for a in params.get("args") or []]
            self.console_errors.append(" ".join(args)[:300])
        elif method == "Log.entryAdded":
            entry = params.get("entry") or {}
            if entry.get("level") == "error":
                self.log_errors.append(str(entry.get("text"))[:300])

    def js(self, expression: str):
        result = self.send("Runtime.evaluate", expression=expression, returnByValue=True,
                           awaitPromise=True)
        if "exceptionDetails" in result:
            raise RuntimeError(json.dumps(result["exceptionDetails"], ensure_ascii=False)[:600])
        return result["result"].get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def http_json(url: str, method: str = "GET"):
    request = urllib.request.Request(url, method=method)
    with urllib.request.urlopen(request, timeout=10) as resp:
        return json.load(resp)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_http(url: str, timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"等待 {url} 超时")


def start_server(directory: Path, port: int) -> subprocess.Popen:
    proc = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                            cwd=str(directory), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_http(f"http://127.0.0.1:{port}/index.html")
    return proc


def start_chrome(port: int, profile: Path, width: int, height: int) -> subprocess.Popen:
    if not CHROME:
        raise SystemExit("找不到 google-chrome/chromium")
    profile.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={port}",
        f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
        "--no-sandbox", "--disable-dev-shm-usage", "--hide-scrollbars",
        "--force-device-scale-factor=1", f"--window-size={width},{height}",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_http(f"http://127.0.0.1:{port}/json/version")
    return proc


def open_video_page(port: int, url: str) -> tuple[CDP, str]:
    """新开标签页 → 关缓存 → 导航 → 等 ``window.__video`` 就绪。"""
    # /json/new 只接受 PUT（GET 返回 405），url 要做百分号编码
    tab = http_json(f"http://127.0.0.1:{port}/json/new?" + urllib.parse.quote(url, safe=":/?=&"),
                    method="PUT")
    cdp = CDP(tab["webSocketDebuggerUrl"])
    for method in ("Runtime.enable", "Log.enable", "Page.enable", "Network.enable"):
        cdp.send(method)
    cdp.send("Network.setCacheDisabled", cacheDisabled=True)
    cdp.send("Page.navigate", url=url)
    deadline = time.time() + 60
    while time.time() < deadline:
        if cdp.js("!!window.__video"):
            return cdp, tab["id"]
        time.sleep(0.25)
    raise RuntimeError("window.__video 未就绪：" + str(cdp.js("document.title")))


# --------------------------------------------------------------- 渲染 / 编码


def render_frames(cdp: CDP, frames_dir: Path, total: int, transparent: bool,
                  progress_every: int = 30) -> list[dict]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    readouts: list[dict] = []
    started = time.time()
    expr_prefix = "window.__video.renderFrame(%d%s)"
    for index in range(total):
        tail = ", true" if transparent else ""
        readouts.append(cdp.js(expr_prefix % (index, tail)))
        data = cdp.js("document.getElementById('stage').toDataURL('image/png')")
        if not data or "," not in data:
            raise RuntimeError(f"第 {index} 帧取图失败")
        (frames_dir / f"{index:04d}.png").write_bytes(base64.b64decode(data.split(",", 1)[1]))
        if progress_every and (index + 1) % progress_every == 0:
            rate = (index + 1) / max(1e-6, time.time() - started)
            print(f"  帧 {index + 1}/{total} · {rate:.1f} fps · "
                  f"已用 {time.time() - started:.0f}s", flush=True)
    return readouts


def encode_mp4(frames_dir: Path, out: Path, fps: int) -> list[str]:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
           "-framerate", str(fps), "-start_number", "0", "-i", str(frames_dir / "%04d.png"),
           "-c:v", "libx264", "-preset", "slow", "-crf", "16",
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-r", str(fps),
           "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    return cmd


def encode_webm(frames_dir: Path, out: Path, fps: int) -> list[str]:
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
           "-framerate", str(fps), "-start_number", "0", "-i", str(frames_dir / "%04d.png"),
           "-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30",
           "-auto-alt-ref", "0", "-row-mt", "1", str(out)]
    subprocess.run(cmd, check=True)
    return cmd


def ffprobe(path: Path) -> dict:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0", "-count_frames",
         "-show_entries", "stream=codec_name,width,height,pix_fmt,r_frame_rate,nb_read_frames,"
                          "duration,profile,level:format=duration,size,bit_rate",
         "-of", "json", str(path)],
        check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def contact_sheet(mp4: Path, out: Path, frames_total: int, columns: int = 4,
                  rows: int = 3, cell: tuple[int, int] = (270, 480)) -> list[str]:
    step = frames_total // (columns * rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", str(mp4),
           "-vf", f"select='not(mod(n\\,{step}))',scale={cell[0]}:{cell[1]},"
                  f"tile={columns}x{rows}",
           "-frames:v", "1", str(out)]
    subprocess.run(cmd, check=True)
    return cmd


def frame_hashes(frames_dir: Path, total: int) -> dict:
    digests = []
    for index in range(total):
        digest = hashlib.md5((frames_dir / f"{index:04d}.png").read_bytes()).hexdigest()
        digests.append(digest)
    unique = len(set(digests))
    repeats = [i for i in range(1, total) if digests[i] == digests[i - 1]]
    return {"frames": total, "unique": unique, "consecutive_repeats": repeats[:20],
            "first": digests[:3], "last": digests[-3:]}


def main() -> int:
    parser = argparse.ArgumentParser(description="渲染 ?video=1 的 10 秒竖屏视频")
    parser.add_argument("--player-dir", default="output/visual_test_gen_20261215/player")
    parser.add_argument("--out", default="output/video/pygmalion_ai_v2_10s_1080x1920.mp4")
    parser.add_argument("--frames-dir", default="/tmp/video_frames")
    parser.add_argument("--alpha-dir", default="/tmp/video_frames_alpha")
    parser.add_argument("--report", default="docs/audit/evidence/20261216-video/render_report.json")
    parser.add_argument("--webm", action="store_true", help="额外导出透明 VP9 WebM")
    args = parser.parse_args()

    player_dir = (ROOT / args.player_dir).resolve() if not Path(args.player_dir).is_absolute() \
        else Path(args.player_dir)
    out_mp4 = (ROOT / args.out).resolve()
    report_path = (ROOT / args.report).resolve()
    frames_dir = Path(args.frames_dir)
    alpha_dir = Path(args.alpha_dir)

    report: dict = {"player_dir": str(player_dir), "out": str(out_mp4), "steps": []}

    server = start_server(player_dir, free_port())
    server_port = int(server.args[3])
    chrome_port = free_port()
    chrome = start_chrome(chrome_port, Path("/tmp/chrome-video-profile"), 1080, 1920)
    cdp = None
    try:
        url = f"http://127.0.0.1:{server_port}/?video=1"
        print(f"[1/6] 加载 {url}")
        cdp, _ = open_video_page(chrome_port, url)
        spec = cdp.js("window.__video.spec")
        report["spec"] = spec
        print("      规格", json.dumps(spec, ensure_ascii=False))
        if (spec["width"], spec["height"], spec["fps"], spec["frames"]) != (1080, 1920, 30, 300):
            raise SystemExit("页面规格与要求不符")
        report["canvas"] = cdp.js("[document.getElementById('stage').width,"
                                  "document.getElementById('stage').height]")

        print("[2/6] 逐帧渲染 300 帧（不透明背景）")
        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        readouts = render_frames(cdp, frames_dir, spec["frames"], transparent=False)
        report["readouts"] = readouts
        report["console_errors"] = cdp.console_errors
        report["log_errors"] = cdp.log_errors
        print(f"      控制台 error: {len(cdp.console_errors)} 条 / log error: {len(cdp.log_errors)} 条")

        print("[3/6] 帧完整性")
        hashes = frame_hashes(frames_dir, spec["frames"])
        report["frames"] = hashes
        print(f"      帧 {hashes['frames']} 张、唯一 {hashes['unique']}、"
              f"相邻重复 {len(hashes['consecutive_repeats'])}")

        print("[4/6] 编码 H.264 MP4")
        report["ffmpeg_mp4"] = encode_mp4(frames_dir, out_mp4, spec["fps"])
        report["ffprobe_mp4"] = ffprobe(out_mp4)
        stream = report["ffprobe_mp4"]["streams"][0]
        print(f"      {stream['codec_name']} {stream['width']}×{stream['height']} "
              f"{stream['pix_fmt']} {stream['nb_read_frames']} 帧 "
              f"{float(stream.get('duration') or 0):.3f}s "
              f"{float(report['ffprobe_mp4']['format']['size']) / 1e6:.2f}MB")

        print("[5/6] 联系表")
        sheet = out_mp4.with_name(out_mp4.stem + "_contact_sheet.png")
        report["contact_sheet"] = str(sheet)
        report["ffmpeg_sheet"] = contact_sheet(out_mp4, sheet, spec["frames"])
        print(f"      {sheet}")

        if args.webm:
            print("[6/6] 透明 WebM（第二遍：透明背景帧 + VP9 alpha）")
            if alpha_dir.exists():
                shutil.rmtree(alpha_dir)
            render_frames(cdp, alpha_dir, spec["frames"], transparent=True)
            webm = out_mp4.with_name(out_mp4.stem + "_alpha.webm")
            report["ffmpeg_webm"] = encode_webm(alpha_dir, webm, spec["fps"])
            report["ffprobe_webm"] = ffprobe(webm)
            report["webm"] = str(webm)
            wstream = report["ffprobe_webm"]["streams"][0]
            print(f"      {wstream['codec_name']} {wstream['pix_fmt']} "
                  f"{wstream['nb_read_frames']} 帧")
        else:
            print("[6/6] 跳过 WebM（--webm 未开启）")

        report["ok"] = not cdp.console_errors and not cdp.log_errors and hashes["unique"] == spec["frames"]
    finally:
        if cdp is not None:
            cdp.close()
        chrome.terminate()
        try:
            chrome.wait(timeout=10)
        except subprocess.TimeoutExpired:
            chrome.kill()
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()

    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告 {report_path}")
    print("结果", "OK" if report.get("ok") else "FAIL")
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
