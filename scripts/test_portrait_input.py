import pytest
from PIL import Image,ImageCms
from scripts.studio_segment_52 import normalize_portrait, run_segment_52


@pytest.mark.parametrize("extension", ["webp","jpg","png"])
def test_normalized_reference_orientation(tmp_path, extension):
    portrait = Image.new("RGB", (90, 43), (90, 150, 75))
    portrait.paste((230, 0, 0), (0, 0, 18, 12))
    exif = Image.Exif()
    exif[274] = 6
    path = tmp_path / ("中文角色." + extension)
    portrait.save(path, exif=exif)
    info = {}
    result = normalize_portrait(path, evidence=info)
    assert result.size == (43,90) and result.mode == "RGBA"
    assert result.getpixel((40,4))[0] > 185
    assert info["orientation"] == 6


def test_alpha_is_never_color_transformed(tmp_path):
    portrait = Image.new("RGBA", (96, 54), (90, 150, 75, 107))
    portrait.paste((0, 100, 0, 26), (18, 4, 30, 13))
    path = tmp_path / "alpha.png"
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    portrait.save(path, icc_profile=icc)
    info = {}
    result = normalize_portrait(path, evidence=info)
    assert result.getchannel("A").tobytes() == portrait.getchannel("A").tobytes()
    assert info["profile"] == "sRGB"


def test_empty_image_has_no_fictitious_character(tmp_path):
    path = tmp_path / "transparent.png"
    Image.new("RGBA",(256, 384)).save(path)
    with pytest.raises(ValueError,match="透明"):
        run_segment_52(path, tmp_path / "result")
    assert not (tmp_path / "result/layers.json").exists()

