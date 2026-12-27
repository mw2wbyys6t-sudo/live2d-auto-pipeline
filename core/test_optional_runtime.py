import sys

from core.optional_runtime import activate, package_directory


def test_optional_root_override_and_group_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("LIVE2D_DATA_DIR", str(tmp_path / "user-data"))
    monkeypatch.setenv("LIVE2D_OPTIONAL_DATA_DIR", str(tmp_path / "optional"))
    monkeypatch.delenv("LIVE2D_DIFFUSION_PACKAGES", raising=False)
    common = tmp_path / "optional/capabilities/common/site-packages"
    diffusion = tmp_path / "optional/capabilities/diffusion/site-packages"
    common.mkdir(parents=True)
    diffusion.mkdir(parents=True)
    previous = sys.path[:]
    try:
        activate("asr")
        assert sys.path[-1] == str(common)
        activate("diffusion")
        assert sys.path[0] == str(diffusion)
        assert package_directory("tts") == common
    finally:
        sys.path[:] = previous


def test_embedded_diffusion_handles_empty_user_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("LIVE2D_DIFFUSION_PACKAGES", raising=False)
    monkeypatch.setenv("LIVE2D_OPTIONAL_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python/python.exe"))
    embedded = tmp_path / "python/Lib/diffusion-packages"
    embedded.mkdir(parents=True)
    user = tmp_path / "capabilities/diffusion/site-packages"
    user.mkdir(parents=True)
    assert package_directory("diffusion") == embedded
    assert package_directory("common") != embedded
    for name in ("torch", "torchvision", "diffusers", "transformers", "accelerate", "safetensors"):
        (user / name).mkdir()
        (user / name / "__init__.py").touch()
    assert package_directory("diffusion") == user
    monkeypatch.setenv("LIVE2D_DIFFUSION_PACKAGES", str(tmp_path / "override"))
    assert package_directory("diffusion") == tmp_path / "override"
