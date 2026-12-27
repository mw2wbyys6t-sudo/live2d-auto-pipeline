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
