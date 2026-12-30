import json
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from scripts.studio_cloth_lining import build, _gutter, reconnect_locks


def source(base: Path):
    directory = base / "原始图层"
    directory.mkdir()
    items = []
    for name, rect in [("clothes_top", (16,12,72,74)), ("waistband",(13,62,74,77)),
                       ("clothes_bottom",(10,75,78,96))]:
        tex = np.zeros((108, 90, 4), np.uint8)
        x0, y0, x1, y1 = rect
        tex[y0:y1, x0:x1] = [48, 87, 162, 255]
        Image.fromarray(tex).save(directory/f"{name}.png")
        items.append(dict(file=f"{name}.png", name=name, visible=True, opacity=255))
    path = directory / "layers.json"
    path.write_text(json.dumps(dict(layers=items, canvas=[90,108], generated_part_count=0)))
    return path


def composite(manifest: Path):
    out = Image.new("RGBA", (90,108))
    for item in json.loads(manifest.read_text(encoding="utf-8"))["layers"]:
        with Image.open(manifest.parent/item["file"]) as im:
            out.alpha_composite(im.convert("RGBA"))
    return np.array(out)


def test_lining_roundtrip_keeps_reference_and_neutral_composite(tmp_path):
    path = source(tmp_path)
    before = {p:p.read_bytes() for p in path.parent.iterdir()}
    new = build(path)
    m = json.loads(new.read_text(encoding="utf-8"))
    assert m["generated_part_count"] == 0
    assert m["completion_lining"]["rest_composite_verified"]
    assert m["completion_lining"]["pixels"] > 100
    assert m["layers"][0]["name"] == "clothes_top_lining"
    assert m["layers"][0]["review_required"] and m["review_required"]
    assert len(m["layers"]) == 4
    assert np.array_equal(composite(path), composite(new))
    with pytest.raises(FileExistsError):
        build(path)
    with pytest.raises(ValueError,match="已经包含"):
        build(new)
    assert {p:p.read_bytes() for p in path.parent.iterdir()} == before


@pytest.mark.parametrize("file", ["../escape.png", r"..\escape.png", "NUL:foo.png", "waistband.png"])
def test_lining_refuses_bad_filename_atomically(tmp_path, file):
    path = source(tmp_path)
    contents = json.loads(path.read_text())
    contents["layers"][0]["file"] = file
    path.write_text(json.dumps(contents))
    with pytest.raises(ValueError):
        build(path, tmp_path / "failed")
    assert not (tmp_path/"failed").exists()
    assert not any(tmp_path.glob(".lining-*"))


def test_missing_belt_and_saved_project_never_publish(tmp_path):
    path = source(tmp_path)
    m = json.loads(path.read_text())
    m["layers"][1]["visible"] = False
    path.write_text(json.dumps(m))
    with pytest.raises(ValueError,match="waistband"):
        build(path)
    m["layers"][0]["id"] = "edited"
    path.write_text(json.dumps(m))
    with pytest.raises(ValueError,match="旧工程"):
        build(path)
    assert list(tmp_path.iterdir()) == [path.parent]


def test_gutter_changes_only_immediately_adjacent_rgb():
    a = np.zeros((9, 9, 4), np.uint8)
    a[4, 4] = [25, 34, 51, 220]
    assert _gutter(a) == 8
    assert np.all(a[3:6,3:6,:3]==[25,34,51])
    assert np.count_nonzero(a[:,:,3]) == 1 and a[4,4,3] == 220
    assert np.count_nonzero(a[:,:,0]) == 9


def test_hair_join_needs_occlusion_nearby_and_similar_colour():
    texture = np.zeros((110,100,4),np.uint8)
    texture[3:95,2:18] = [22,55,143,255]
    texture[66:90,26:38] = [26,51,152,255]
    cover = np.zeros((110,100),bool)
    assert reconnect_locks(texture,cover)==0
    cover[:,18:26] = True
    incompatible = texture.copy()
    incompatible[66:90,26:38,0] = 221
    assert reconnect_locks(incompatible,cover)==0
    before = texture.copy()
    assert reconnect_locks(texture,cover)>0
    assert np.array_equal(texture[~cover],before[~cover])
    # The new curved strand must connect every intervening column.
    assert (texture[:,18:26,3]==255).any(axis=0).all()
    import cv2
    assert cv2.connectedComponents((texture[:,:,3]>0).astype(np.uint8))[0] == 2
