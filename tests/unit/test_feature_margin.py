from PIL import Image

from live2d_builder.mesh.edge_bleed import bleed_rgba, soften_feature_margin


def test_feature_margin_preserves_ink_colour_and_uv_support():
    source = Image.new("RGBA", (20, 20))
    source.paste((50, 40, 30, 200), (4, 8, 16, 10))
    expanded = bleed_rgba(source, 1)
    result = soften_feature_margin(source, expanded)
    assert result.getbbox() == expanded.getbbox()
    assert result.getpixel((5, 8)) == source.getpixel((5, 8))
    assert result.getpixel((5, 7)) == (50, 40, 30, 25)
    assert result.getpixel((5, 6))[3] == 0
    assert expanded.getpixel((5, 7))[3] == 200


def test_large_feature_keeps_normal_bleed():
    source = Image.new("RGBA", (20, 20))
    source.paste((50, 40, 30, 255), (4, 6, 16, 13))
    expanded = bleed_rgba(source, 1)
    assert soften_feature_margin(source, expanded) is expanded
