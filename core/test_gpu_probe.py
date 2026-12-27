import subprocess
from types import SimpleNamespace

from core import gpu_probe as gpu


def test_driver_fallback_when_wmi_denied(monkeypatch):
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        if args[0] == "powershell":
            return SimpleNamespace(returncode=1, stdout="access denied")
        return SimpleNamespace(returncode=0, stdout="NVIDIA GeForce RTX 2060, 610.91, 6144\n")
    monkeypatch.setattr(gpu, "_IS_WINDOWS", True)
    monkeypatch.setattr(subprocess, "run", run)
    rows = gpu._default_adapter_collector()
    assert len(calls) == 2 and len(rows) == 1
    assert rows[0]["vram_bytes"] == 6144 * 1024 * 1024
    assert rows[0]["enumeration_source"] == "nvidia-smi"


def test_no_duplicate_driver_query_when_wmi_has_nvidia(monkeypatch):
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout='{"Name":"NVIDIA RTX","AdapterRAM":null}')
    monkeypatch.setattr(gpu, "_IS_WINDOWS", True)
    monkeypatch.setattr(subprocess, "run", run)
    assert len(gpu._default_adapter_collector()) == 1
    assert len(calls) == 1


def test_missing_enumeration_keeps_hardware_unknown():
    report = gpu.probe_gpu(lambda: [], lambda: {}, cache={})
    row = gpu.diagnostics_row(report)
    assert not row["ok"]
    assert "不能用于判断显卡是否存在" in row["issues"][0]
    assert not gpu.parse_nvidia_adapters("error\nIntel GPU, driver, 4096")
