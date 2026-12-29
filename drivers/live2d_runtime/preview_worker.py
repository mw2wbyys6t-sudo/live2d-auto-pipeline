"""Isolated, persistent Cubism Core preview over a bounded JSON-lines protocol.

Frames come from the installed native SDK. No atlas-compositing fallback is used.
The host owns session lifetime and model path authorization. This worker also
validates every model reference before loading any native code with that model.
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import sys
import time
import zlib

from drivers.live2d_runtime.native import CubismModelSession, validate_package
from drivers.live2d_runtime.probe_display import create_surface

PREFIX = "PYGMALION_CUBISM="
MAX_REQUEST = 96 * 1024
PIXEL_FORMATS = ("png", "rgba_premultiplied_deflate")


def dimensions(width, height):
    if type(width) is not int or type(height) is not int:
        raise ValueError("Invalid preview dimensions")
    if not 128 <= width <= 1024 or not 128 <= height <= 1024 or width * height > 1048576:
        raise ValueError("Preview dimensions must be between 128 and 1024")
    return width, height


def parameters(value):
    if not isinstance(value, dict) or len(value) > 512:
        raise ValueError("Expected at most 512 named parameters")
    output = {}
    for key, item in value.items():
        if (not isinstance(key, str) or not 1 <= len(key) <= 128
                or isinstance(item, bool) or not isinstance(item, (int, float))):
            raise ValueError("Invalid parameter")
        number = float(item)
        if not math.isfinite(number):
            raise ValueError("Parameter values must be finite")
        output[key] = number
    return output


def emit(value):
    print(PREFIX + json.dumps(value, ensure_ascii=False, separators=(",", ":")), flush=True)


class NativePreview:
    def __init__(self, manifest, width, height):
        self.width, self.height = dimensions(width, height)
        self.manifest, _ = validate_package(manifest)
        self.session = CubismModelSession(self.width, self.height)
        self.initialized = self.gl_ready = self.display_ready = False
        self.frames = 0

    def open(self):
        os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
        import pygame
        import live2d.v3 as sdk
        self.pygame, self.sdk = pygame, sdk
        pygame.display.init()
        self.display_ready = True
        pygame.display.gl_set_attribute(pygame.GL_ALPHA_SIZE, 8)
        create_surface(pygame, (self.width, self.height))
        sdk.init()
        self.initialized = True
        sdk.enableLog(False)
        sdk.glInit()
        self.gl_ready = True
        self.session.load_model(str(self.manifest))
        self.session.stop_all_motions()
        self.session.set_auto_blink(False)
        self.session.set_auto_breath(False)
        model = self.session._model
        definitions = []
        for index, name in enumerate(self.session.parameter_ids):
            low, high = self.session.parameter_bounds(name)
            default = float(model.GetParameterDefaultValue(index))
            definitions.append({"id": name, "min": low, "max": high, "default": default})
            self.session.set_parameter(name, default)
        self.known = set(self.session.parameter_ids)
        # The initial evaluation must use the same saved parameter state as
        # subsequent requests, including models with nonzero defaults.
        for _ in range(2):
            self.session.update(0.0)
        return {"backend": "cubism_native", "width": self.width, "height": self.height,
                "mask_buffer_count": self.session.mask_buffer_count,
                "parameters": definitions, "drawable_count": len(model.GetDrawableIds()),
                "canvas": list(model.GetCanvasSizePixel()),
                "max_frame_rate": 30, "mesh_editing": False,
                "pixel_formats": list(PIXEL_FORMATS)}

    def frame(self, values, pixel_format="png", delta_seconds=0.0):
        from OpenGL.GL import glReadPixels, glFinish, GL_RGBA, GL_UNSIGNED_BYTE
        import numpy as np
        from PIL import Image
        started = time.perf_counter()
        if (isinstance(delta_seconds, bool) or not isinstance(delta_seconds, (int, float))
                or not math.isfinite(delta_seconds) or not 0 <= delta_seconds <= 1 / 15):
            raise ValueError("Preview delta must be between zero and 1/15 seconds")
        if pixel_format not in PIXEL_FORMATS:
            raise ValueError("Unsupported preview pixel format")
        requested = parameters(values)
        for name, value in requested.items():
            if name in self.known:
                self.session.set_parameter(name, value)
        # Interactive callers supply mixed physics values and use the default
        # frozen clock. Acceptance tests may explicitly advance the SDK clock.
        self.sdk.clearBuffer()
        self.session.update(float(delta_seconds))
        self.session.draw()
        glFinish()
        pixels = np.frombuffer(glReadPixels(0, 0, self.width, self.height,
                                           GL_RGBA, GL_UNSIGNED_BYTE), dtype=np.uint8)
        pixels = np.flipud(pixels.reshape(self.height, self.width, 4)).copy()
        if pixel_format == "rgba_premultiplied_deflate":
            # Pixi accepts Core's premultiplied RGBA directly. Avoid a redundant
            # straight-alpha conversion and PNG encode/decode on every frame.
            payload = zlib.compress(pixels.tobytes(), 1)
        else:
            alpha = pixels[..., 3:4].astype(np.float32)
            rgb = np.divide(pixels[..., :3].astype(np.float32) * 255.0, alpha,
                            out=np.zeros_like(pixels[..., :3], dtype=np.float32), where=alpha > 0)
            pixels[..., :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
            buffer = io.BytesIO()
            Image.fromarray(pixels).save(buffer, format="PNG", compress_level=1)
            payload = buffer.getvalue()
        self.pygame.display.flip()
        self.pygame.event.pump()
        self.frames += 1
        return {"ok": True, "type": "frame", "index": self.frames,
                "pixel_format": pixel_format,
                "png" if pixel_format == "png" else "data": base64.b64encode(payload).decode("ascii"),
                "render_ms": (time.perf_counter() - started) * 1000}

    def close(self):
        self.session.close()
        if self.gl_ready:
            self.sdk.glRelease()
            self.gl_ready = False
        if self.initialized:
            self.sdk.dispose()
            self.initialized = False
        if self.display_ready:
            self.pygame.display.quit()
            self.display_ready = False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=800)
    args = parser.parse_args()
    preview = NativePreview(args.manifest, args.width, args.height)
    try:
        emit({"ok": True, "type": "ready", "metadata": preview.open()})
        while True:
            line = sys.stdin.buffer.readline(MAX_REQUEST + 1)
            if not line:
                break
            if len(line) > MAX_REQUEST:
                raise ValueError("Preview request is too large")
            try:
                request = json.loads(line)
                if not isinstance(request, dict):
                    raise ValueError("Expected a request object")
                if request.get("action") == "close":
                    break
                if request.get("action") != "frame":
                    raise ValueError("Unknown preview action")
                emit(preview.frame(request.get("parameters", {}), request.get("pixel_format", "png")))
            except (TypeError, ValueError, KeyError) as exc:
                emit({"ok": False, "error": str(exc)})
    except Exception as exc:
        emit({"ok": False, "error": str(exc)})
        return 1
    finally:
        preview.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
