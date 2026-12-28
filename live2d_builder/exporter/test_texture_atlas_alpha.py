import pytest
from PIL import Image
from live2d_builder.exporter.texture_atlas import TextureAtlas


@pytest.mark.parametrize("margin", [0, 2])
def test_translucent_texels_are_copied_once(margin):
    tile = Image.new("RGBA", (12, 8), (200, 150, 95, 128))
    result = TextureAtlas(max_size=64, padding=margin).pack({"arm": tile})
    x, y = map(int, result["uvs"]["arm"]["top_left"])
    page = result["atlases"][0]
    assert page.crop((x, y, x+12, y+8)).tobytes() == tile.tobytes()


@pytest.mark.parametrize("algorithm", ["skyline", "shelf"])
def test_repacking_preserves_mip_phase_and_exact_texels(algorithm):
    tile = Image.new("RGBA", (19, 11), (155, 80, 65, 127))
    tile.putpixel((18, 10), (12, 45, 81, 255))
    for width in (15, 16, 17):
        layers = {"face": Image.new("RGBA", (width, 23), "white"), "arm": tile}
        result = TextureAtlas(max_size=64, padding=2, algorithm=algorithm).pack(layers)
        uv = result["uvs"]["arm"]
        x, y = map(int, uv["top_left"])
        assert (x % 4, y % 4) == (2, 2)
        assert uv["bottom_right"] == (x + 19, y + 11)
        page = result["atlases"][uv["page"]]
        assert page.crop((x, y, x+19, y+11)).tobytes() == tile.tobytes()
