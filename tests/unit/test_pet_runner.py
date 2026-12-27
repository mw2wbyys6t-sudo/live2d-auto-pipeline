"""Regression checks for loading exported pet layers before display creation."""
import pytest
from PIL import Image


def test_exported_pet_uses_layers_before_display_mode(tmp_path, monkeypatch):
    pygame = pytest.importorskip("pygame")
    from drivers.desktop_pet.runner import PetRunner

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    pygame.display.quit()
    layers = tmp_path / "layers"
    layers.mkdir()
    Image.new("RGBA", (32, 48), "red").save(tmp_path / "Character.texture_00.png")
    Image.new("RGBA", (32, 48)).save(layers / "empty.png")
    character = Image.new("RGBA", (32, 48))
    character.putpixel((12, 15), (0, 255, 0, 255))
    character.save(layers / "face.png")
    runner = PetRunner(tmp_path)
    assert [name for name, _ in runner._load_layers_from(layers, pygame)] == ["face"]
    assert not runner._load_layers(pygame)
    frames = []

    def capture():
        frames.append(pygame.display.get_surface().get_at((12, 15))[:3])

    monkeypatch.setattr(pygame.display, "flip", capture)
    monkeypatch.setattr(pygame.event, "get", lambda: [pygame.event.Event(pygame.QUIT)])
    assert runner.run()
    assert frames == [(0, 255, 0)]
    (layers / "face.png").unlink()
    assert not runner.run()
