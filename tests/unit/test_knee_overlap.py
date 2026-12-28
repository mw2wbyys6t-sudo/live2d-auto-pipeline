from PIL import Image

from live2d_builder.mesh.edge_bleed import blend_knee_overlap


def test_fade_only_inside_duplicated_opaque_cap():
    thigh = Image.new("RGBA", (48, 80))
    calf = thigh.copy()
    skin = (246, 219, 210, 255)
    thigh.paste(skin, (12, 0, 36, 42))
    calf.paste(skin, (12, 30, 36, 80))
    thigh.putpixel((24, 30), (245, 218, 209, 255))
    calf.putpixel((25, 32), (136, 65, 39, 255))
    result = blend_knee_overlap(thigh, calf)
    assert result.getbbox() == calf.getbbox()
    assert result.getpixel((24, 30))[3] == 1
    assert result.getpixel((24, 31))[3] == 1
    assert result.getpixel((24, 43)) == skin
    assert result.getpixel((25, 32)) == calf.getpixel((25, 32))
    assert calf.getpixel((24, 31)) == skin


def test_no_duplicate_cap_keeps_calf():
    thigh = Image.new("RGBA", (48, 80))
    calf = thigh.copy()
    calf.paste((200, 160, 140, 255), (12, 30, 36, 80))
    assert blend_knee_overlap(thigh, calf) is calf
