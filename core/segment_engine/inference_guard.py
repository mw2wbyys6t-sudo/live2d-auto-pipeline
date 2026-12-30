"""One heavy image task per Windows desktop session, including separate API workers."""
from __future__ import annotations

import ctypes
import os
import sys
from contextlib import contextmanager, ExitStack
from threading import local

_GIB = 1 << 30
_MUTEX = r"Local\PygmalionStudio.ImageInference.v1"
_state = local()


class InferenceUnavailable(RuntimeError):
    """The caller can retry without changing the source image."""


def available_commit() -> int | None:
    """Check the Windows commit budget, including the page file, not just free RAM."""
    if os.name != "nt":
        return None
    # MEMORYSTATUSEX has two DWORD fields followed by seven DWORDLONGs.
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
            (name, ctypes.c_uint64) for name in ("total", "available", "commit_total",
                                               "commit_available", "virtual", "free_virtual", "extended")]

    status = Status()
    status.length = ctypes.sizeof(status)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return status.commit_available


def require_commit(minimum: int = _GIB) -> None:
    free = available_commit()
    if free is not None and free < minimum:
        raise InferenceUnavailable(
            f"系统可用提交内存不足（剩余 {free / _GIB:.2f} GiB，此步骤至少需要 "
            f"{minimum / _GIB:.2f} GiB）。请等待其他渲染或推理结束后重试，原图层已保留。")


@contextmanager
def _windows_slot(wait_seconds: float):
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    for fn in (kernel.ReleaseMutex, kernel.CloseHandle):
        fn.argtypes = (wintypes.HANDLE,)
        fn.restype = wintypes.BOOL
    handle = create(None, False, _MUTEX)
    if not handle:
        raise InferenceUnavailable(f"无法创建图像任务锁，Windows 错误 {ctypes.get_last_error()}")
    try:
        result = wait(handle, int(wait_seconds * 1000))
        if result == 0x102:  # WAIT_TIMEOUT
            raise InferenceUnavailable("本机其他分层或补画任务仍在运行，请待其完成后重试。")
        # A terminated worker abandons its mutex. No model state or buffers are
        # shared across processes, so the next request can start independently.
        if result not in (0, 0x80):  # WAIT_OBJECT_0, WAIT_ABANDONED
            raise InferenceUnavailable(f"无法获取图像任务锁，Windows 错误 {ctypes.get_last_error()}")
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def cpu_threads(default: int) -> int:
    # ONNX Runtime uses zero to select its own default thread count.
    return min(default or 2, 2) if getattr(_state, "active", False) else default


def _limit_threads(stack: ExitStack) -> None:
    # OpenMP and MKL may initialize with a lazy torch import after this point.
    for key in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OPENCV_FOR_THREADS_NUM"):
        old = os.environ.get(key)
        if old in ("1", "2"):
            continue
        if old is None:
            stack.callback(os.environ.pop, key, None)
        else:
            stack.callback(os.environ.__setitem__, key, old)
        os.environ[key] = "2"
    cv2 = sys.modules.get("cv2")
    if cv2 is not None and cv2.getNumThreads() > 2:
        stack.callback(cv2.setNumThreads, cv2.getNumThreads())
        cv2.setNumThreads(2)
    # NumPy may already have loaded BLAS. Use the bundled controller if
    # available. Minimal source installs can run without it.
    try:
        from threadpoolctl import threadpool_limits
    except ImportError:
        return
    limit = min(int(os.environ[key]) for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"))
    stack.enter_context(threadpool_limits(limits=limit, user_api="blas"))


@contextmanager
def inference_slot(wait_seconds: float = 2):
    """Nested layering and inpainting on the same thread share a single lease."""
    if os.name != "nt" or getattr(_state, "active", False):
        yield
        return
    with _windows_slot(wait_seconds), ExitStack() as cleanup:
        require_commit()
        _state.active = True
        try:
            _limit_threads(cleanup)
            yield
        finally:
            _state.active = False
