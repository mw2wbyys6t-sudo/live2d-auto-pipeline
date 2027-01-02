import numpy as np
import pytest
from PIL import Image

from core.segment_engine.amodal import AmodalCompleter
from core.segment_engine.composer import LayerComposer


@pytest.mark.parametrize("method", ["telea", "laplace_harmonic", "simple_fill"])
def test_completion_preserves_visible_rgba(method, monkeypatch, tmp_path):
    import core.segment_engine.amodal as module

    arr = np.zeros((32, 32, 4), dtype=np.uint8)
    arr[4:28, 4:16] = (40, 100, 180, 96)
    arr[4:28, 16:24] = (240, 20, 30, 255)
    visible = np.zeros((32, 32), dtype=bool)
    visible[4:28, 4:16] = True
    occluded = np.zeros_like(visible)
    occluded[4:28, 16:24] = True
    completer = AmodalCompleter(device="cpu")
    if method == "simple_fill":
        monkeypatch.setattr(module, "HAS_CV2", False)
    else:
        monkeypatch.setattr(completer, "LARGE_HOLE_PIXELS", 1 if method == "laplace_harmonic" else 10000)
    # This parametrization checks the three classical backends. Auto mode
    # may select LaMa when the packaged weights are installed.
    result = np.asarray(completer.complete(Image.fromarray(arr), visible, occluded,
                                           strategy="classical"))
    path = tmp_path / f"{method}.png"
    Image.fromarray(result).save(path)
    with Image.open(path) as image:
        reread = np.asarray(image.convert("RGBA"))
    assert completer.last_method == method
    np.testing.assert_array_equal(reread[visible], arr[visible])
    assert (reread[occluded, 3] == 255).all()
    assert not reread[~(visible | occluded), 3].any()
    assert reread[occluded, 0].max() < 100


def test_composer_preserves_soft_mask_when_completing(monkeypatch, tmp_path):
    import core.segment_engine.composer as module

    arr = np.zeros((32, 32, 4), dtype=np.uint8)
    arr[4:28, 4:16] = (40, 100, 180, 96)
    arr[4:28, 16:24] = (240, 20, 30, 255)
    arr[4:16, 4:16, 3] = 255
    visible = np.zeros((32, 32), dtype=np.float32)
    visible[4:28, 4:16] = 0.75
    front = np.zeros((32, 32), dtype=bool)
    front[4:28, 16:24] = True
    for name in ("split_limb_parts", "split_eye_parts", "split_hair_parts", "refine_parts"):
        if hasattr(module, name):
            monkeypatch.setattr(module, name, lambda masks, *args, **kwargs: (masks, []))
    monkeypatch.setattr(module, "split_garment_details", lambda masks, *args: (masks, []))
    composer = LayerComposer(device="cpu")
    monkeypatch.setattr(composer, "_stabilize_masks", lambda masks, shape: {k: v > 0 for k, v in masks.items()})
    monkeypatch.setattr(composer, "generate_occlusion_map", lambda masks: {"hair_back": {"occluded_by": ["clothes_top"]}})
    output = composer.compose({"hair_back": visible, "clothes_top": front}, Image.fromarray(arr), str(tmp_path))
    assert output["hair_back"]["completed"]
    expected = composer._extract_layer(arr, visible)
    with Image.open(output["hair_back"]["path"]) as image:
        result = np.asarray(image.convert("RGBA"))
    np.testing.assert_array_equal(result[visible > 0], expected[visible > 0])


@pytest.fixture
def isolated_composer(monkeypatch):
    import core.segment_engine.composer as module

    for name in ("split_limb_parts", "split_eye_parts", "split_hair_parts",
                 "split_garment_details", "refine_part_masks"):
        monkeypatch.setattr(module, name, lambda masks, *args, **kwargs: (masks, []))
    composer = LayerComposer(device="cpu")
    monkeypatch.setattr(composer, "_stabilize_masks", lambda masks, shape: masks)
    monkeypatch.setattr(composer, "generate_occlusion_map", lambda masks: {
        "hair_back": {"occluded_by": ["objects"]}})
    return composer


@pytest.mark.parametrize("overlap", [0, 8, 12])
def test_large_front_only_completes_near_boundary(isolated_composer, tmp_path, overlap):
    composer = isolated_composer
    visible = np.zeros((160, 200), dtype=bool)
    visible[50:90, 20:40] = True
    front = np.zeros_like(visible)
    front[45:140, 40 - overlap:130] = True
    front[5:25, 165:190] = True
    arr = np.zeros((*visible.shape, 4), dtype=np.uint8)
    arr[visible] = (40, 100, 180, 255)
    arr[front & ~visible] = (240, 20, 30, 255)
    # A segmentation error on transparent source pixels must not become solid.
    arr[65:75, 42:48] = 0
    output = composer.compose({"hair_back": visible, "objects": front},
                              Image.fromarray(arr), str(tmp_path))
    proof = output["hair_back"]
    assert proof["completed"]
    with Image.open(proof["path"]) as image:
        moved = np.asarray(image.convert("RGBA"))
    allowed = composer._dilate(visible, composer.OCCLUSION_HARD_CUT_MARGIN)
    assert not moved[~allowed, 3].any()
    assert not moved[65:75, 42:48, 3].any()
    assert moved[60, 42, 3] == 255
    assert moved[60, 42, 0] < 100
    np.testing.assert_array_equal(moved[visible], arr[visible])


def test_enclosed_occlusion_keeps_deep_hole(isolated_composer, tmp_path):
    visible = np.zeros((120, 120), dtype=bool)
    visible[10:110, 10:110] = True
    visible[35:85, 35:85] = False
    front = np.zeros_like(visible)
    front[35:85, 35:85] = True
    arr = np.zeros((120, 120, 4), dtype=np.uint8)
    arr[visible] = (40, 100, 180, 255)
    arr[front] = (240, 20, 30, 255)
    output = isolated_composer.compose({"hair_back": visible, "objects": front},
                                       Image.fromarray(arr), str(tmp_path))
    with Image.open(output["hair_back"]["path"]) as image:
        moved = np.asarray(image.convert("RGBA"))
    assert moved[60, 60, 3] == 255
    assert moved[60, 60, 0] < 100
    assert not moved[0, :, 3].any()


@pytest.mark.parametrize("name", [
    "eyebrow_L", "eyebrow_R", "irides_L", "eye_iris_L", "eye_white_L",
    "eye_pupil_R", "eye_highlight_L", "eyelash_upper_R", "eyelash_lower_L",
    "lip_upper", "lip_lower", "teeth", "tongue", "nose_mouth",
])
def test_split_feature_erased_from_face_png(isolated_composer, tmp_path, name):
    arr = np.zeros((64, 64, 4), dtype=np.uint8)
    face = np.zeros((64, 64), dtype=bool)
    face[5:59, 5:59] = True
    feature = np.zeros_like(face)
    feature[28:32, 25:39] = True
    arr[face] = (235, 180, 150, 255)
    arr[feature] = (30, 20, 20, 255)
    composer = isolated_composer
    output = composer.compose({"face": face, name: feature}, Image.fromarray(arr), str(tmp_path))
    with Image.open(output["face"]["path"]) as image:
        moved = np.asarray(image.convert("RGBA"))
    assert (moved[feature, 0] > 180).all()
    np.testing.assert_array_equal(moved[..., 3], arr[..., 3])
    order = list(composer.reorder_layers(output))
    assert order.index("face") < order.index(name)
    assert name in composer.STANDARD_LAYER_ORDER
    assert composer.STANDARD_LAYER_ORDER.index(name) < composer.STANDARD_LAYER_ORDER.index("hair_bangs")


def test_face_completes_local_hidden_area(isolated_composer, tmp_path, monkeypatch):
    visible = np.zeros((64, 64), dtype=bool)
    visible[20:52, 12:52] = True
    front = np.zeros_like(visible)
    front[12:20, 12:52] = True
    arr = np.zeros((64, 64, 4), dtype=np.uint8)
    arr[visible] = (235, 180, 150, 255)
    arr[front] = (80, 50, 100, 255)
    monkeypatch.setattr(isolated_composer, "generate_occlusion_map", lambda masks: {
        "face": {"occluded_by": ["hair_bangs"]}})
    layers = isolated_composer.compose({"face": visible, "hair_bangs": front},
                                      Image.fromarray(arr), str(tmp_path))
    assert layers["face"]["completed"]
    with Image.open(layers["face"]["path"]) as image:
        pixels = np.asarray(image.convert("RGBA"))
    assert pixels[18, 32, 3] > 0
    assert pixels[18, 32, 0] > 180
    np.testing.assert_array_equal(pixels[visible], arr[visible])


def test_pixel_provenance_matches_final_png(isolated_composer, tmp_path):
    import json

    visible = np.zeros((48, 48), dtype=bool)
    visible[8:40, 4:20] = True
    front = np.zeros_like(visible)
    front[8:40, 20:28] = True
    arr = np.zeros((48, 48, 4), dtype=np.uint8)
    arr[visible] = (40, 100, 180, 255)
    arr[front] = (240, 20, 30, 255)
    arr[0, 0] = (99, 88, 77, 255)
    layers = isolated_composer.compose({"hair_back": visible, "objects": front},
                                      Image.fromarray(arr), str(tmp_path))
    report = json.loads((tmp_path / "layer_provenance.json").read_text())
    assert report["pixel_evidence"]["unclaimed_source_pixels"] == 1
    for name, info in layers.items():
        proof = report["layers"][name]["pixel_evidence"]
        with Image.open(info["path"]) as image:
            pixels = np.asarray(image.convert("RGBA"))
        altered = np.zeros(visible.shape, dtype=bool)
        for y, x0, x1 in proof["altered_runs"]:
            altered[y, x0:x1] = True
        expected = (pixels[..., 3] > 0) & np.any(pixels != arr, axis=2)
        np.testing.assert_array_equal(altered, expected)
        assert proof["copied_pixels"] + proof["altered_pixels"] == int((pixels[..., 3] > 0).sum())
    assert report["layers"]["hair_back"]["pixel_evidence"]["altered_pixels"] > 0


def test_feature_order_has_no_duplicates_or_unregistered_names():
    order = LayerComposer.STANDARD_LAYER_ORDER
    assert len(order) == len(set(order))
    assert set(LayerComposer.FACE_FEATURE_PARTS) <= set(order)
    for back, front in (("neck", "face_base"), ("neck", "face"),
                        ("face", "eyewhite_left"), ("eyewhite_left", "irides_left"),
                        ("irides_L", "eye_pupil_L"), ("eye_pupil_L", "eye_highlight_L"),
                        ("mouth_cavity", "tongue"), ("tongue", "teeth"),
                        ("teeth", "lip_upper"), ("lip_upper", "mouth"),
                        ("eyebrow_L", "hair_bangs")):
        assert order.index(back) < order.index(front)


@pytest.mark.parametrize("face_name", ["face", "face_base"])
def test_completed_neck_stays_behind_jaw_pixels(face_name):
    """The hidden neck extension must remain covered by the visible jaw."""
    neck = np.zeros((48, 48, 4), dtype=np.uint8)
    neck[18:43, 16:32] = (230, 170, 145, 255)
    face = np.zeros_like(neck)
    face[5:29, 8:40] = (250, 208, 188, 255)
    face[27:29, 16:32] = (65, 38, 45, 255)
    composer = LayerComposer(device="cpu")
    layers = {face_name: {"image": face}, "neck": {"image": neck}}
    ordered = composer.reorder_layers(layers)
    pixels = composer._alpha_over([v["image"] for v in ordered.values()], 48, 48)
    np.testing.assert_array_equal(pixels[18:29, 16:32], face[18:29, 16:32])
    np.testing.assert_array_equal(pixels[29:43, 16:32], neck[29:43, 16:32])
    assert list(composer.reorder_layers(layers, [face_name, "neck"])) == [face_name, "neck"]


def test_waist_extension_requires_support_and_stops_at_gaps():
    known = np.zeros((500, 8), bool)
    known[75:80, 1:6] = True
    occ = np.zeros_like(known)
    occ[80:100] = True
    occ[82, 2] = False
    band = np.zeros_like(known)
    band[80:85, 2:7] = True
    rgb = np.full((*known.shape, 3), 235, np.uint8)
    rgb[75:80, 1:6] = np.arange(5)[:, None] + 30
    expected = rgb.copy()
    expected[80:82, 2] = rgb[79, 2]
    expected[80:89, 3:6] = rgb[79, 3:6]
    rgb[79, 4] = expected[79, 4] = 255
    assert AmodalCompleter._extend_waist(rgb, known, occ, band) == 29
    np.testing.assert_array_equal(rgb, expected)


def test_waist_extension_uses_only_shirt_colour():
    visible = np.zeros((90, 40), bool)
    visible[10:50, 5:35] = True
    band = np.zeros_like(visible)
    band[50:55, 5:35] = True
    arr = np.full((90, 40, 3), 225, np.uint8)
    arr[visible] = (45, 60, 90)
    obj = AmodalCompleter(device="cpu")
    result = np.array(obj.complete(Image.fromarray(arr), visible, band,
                                   strategy="classical", waistband=band))
    assert obj.last_completion_info["correction"]["waist_extension_pixels"] == 60
    assert (result[50:52, 5:35, :3] == (45, 60, 90)).all()
    np.testing.assert_array_equal(result[visible, :3], arr[visible])


def test_back_lock_shading_uses_only_visible_strand_and_preserves_alpha():
    pytest.importorskip("cv2")
    rgba = np.full((100, 80, 4), 255, np.uint8)
    visible = np.zeros((100, 80), bool)
    visible[10:90, 30:42] = True
    rgba[visible] = (90, 124, 180, 200)
    rgba[10:90, 40:42, :3] = (12, 20, 42)
    hidden = np.zeros_like(visible)
    hidden[10:90, 20:30] = True
    results = []
    for colour in (0, 255):
        rgba[hidden, :3] = colour
        model = AmodalCompleter()
        result = np.array(model.complete(Image.fromarray(rgba), visible, hidden,
                                         part="hair_back", strategy="classical"))
        assert model.last_completion_info["correction"]["strand_pixels"] == hidden.sum()
        assert np.array_equal(result[visible], rgba[visible])
        assert np.all(result[hidden, 3] == 255)
        assert result[50, 20, 2] < result[50, 28, 2]
        results.append(result[hidden])
    assert np.array_equal(*results)


def test_flat_and_short_locks_keep_original_fill():
    flat = np.full((60, 60, 3), 120, np.uint8)
    mask = np.zeros(flat.shape[:2], bool)
    mask[:, :10] = True
    for known in (mask, mask.T):
        out = flat.copy()
        assert AmodalCompleter._shade_long_lock(flat, known, ~known, out) == 0
        assert np.array_equal(flat, out)


def test_chin_fill_stays_inside_jaw_and_preserves_feature_holes():
    face = np.zeros((100, 80), bool)
    face[10:70, 10:70] = True
    face[70:74, 30:50] = True
    face[71, 38] = False
    neck = np.zeros_like(face)
    neck[74:90, 30:50] = True
    fill = ~face
    result = LayerComposer._limit_chin_fill(face, fill, neck)
    assert result[71, 38] and result[25, 9]
    assert not result[71, 29] and not result[74:].any()
    assert np.array_equal(LayerComposer._limit_chin_fill(face, fill, ~neck), fill)


def test_long_lock_overlap_tapers_without_removing_enclosed_fill():
    pytest.importorskip("cv2")
    mask = np.zeros((360, 80), bool)
    mask[10:190, 20:52] = True
    mask[190:350, 35:37] = True
    enclosed = np.zeros_like(mask)
    enclosed[60:100, 25:48] = True
    mask[enclosed] = False
    fill = ~mask
    fill[:, :16] = False
    original = fill.copy()
    result = LayerComposer._limit_lock_fill(mask, fill, enclosed)
    assert result[enclosed].all()
    assert result[130, 55] and not result[300, 40]
    assert result[300, 37] and not result[354, 35]
    assert not np.any(result & ~fill)
    np.testing.assert_array_equal(fill, original)
    np.testing.assert_array_equal(
        LayerComposer._limit_lock_fill(mask[:, ::-1], fill[:, ::-1], enclosed[:, ::-1]),
        result[:, ::-1])


def test_lock_overlap_keeps_short_and_sparse_masks():
    mask = np.zeros((60, 60), bool)
    for rect in (np.s_[10:40, 10:40], np.s_[2:58, 10:12]):
        mask.fill(False)
        mask[rect] = True
        np.testing.assert_array_equal(LayerComposer._limit_lock_fill(mask, ~mask, mask), ~mask)


def test_interrupted_lock_rejoins_only_with_support_on_both_ends():
    pytest.importorskip("cv2")
    mask = np.zeros((300, 84), bool)
    mask[20:280, 24:45] = True
    mask[130:169, 24:40] = False
    fill = ~mask
    result = LayerComposer._limit_lock_fill(mask, fill, np.zeros_like(mask))
    assert result[150, 25]
    assert not result[150, 19]
    assert not result[299, 25]


def test_lock_texture_tracks_slanted_stripes_without_sampling_occluder():
    from core.segment_engine.amodal import _transfer_lock_texture

    y, x = np.indices((150, 100))
    offset = x - np.rint(.4 * y)
    lock = (offset >= 12) & (offset < 32)
    gap = lock & (y >= 60) & (y < 90)
    known = lock & ~gap
    pixels = np.full((*lock.shape, 3), (255, 0, 0), np.uint8)
    pixels[known] = (60, 110, 180)
    pixels[known & (offset == 20)] = (10, 20, 30)
    pixels[known & ((y == 59) | (y == 90))] = (255, 230, 190)
    tone = np.zeros((gap.sum(), 3), np.float32)
    _transfer_lock_texture(pixels, known, gap, tone, np.full(lock.shape, 4.))
    assert np.max(tone[offset[gap] == 20, 2]) < 40
    assert np.min(tone[offset[gap] == 22, 2]) > 150
    assert tone[:, 0].max() <= 60


@pytest.mark.parametrize("colored", [True, False])
def test_lock_transfer_limits_neutral_streaks_only_on_colored_hair(colored):
    from core.segment_engine.amodal import _transfer_lock_texture

    known = np.ones((120, 30), bool)
    known[50:70] = False
    source = np.full((120, 30, 3), (70, 95, 145) if colored else (110, 110, 110), np.uint8)
    source[:, 12] = 160
    tone = np.zeros((20 * 30, 3), np.float32)
    _transfer_lock_texture(source, known, ~known, tone, np.full(known.shape, 5.))
    stripe = tone.reshape(20, 30, 3)[:, 12]
    if colored:
        assert np.all(stripe[:, 2] > stripe[:, 0] + 40)
    else:
        assert np.all(np.ptp(stripe, axis=1) == 0)


def test_long_lock_does_not_project_single_pixel_bridge_between_tips():
    pytest.importorskip("cv2")
    visible = np.zeros((320, 90), bool)
    visible[5:310, 25:44] = True
    visible[90:106, 62] = True
    visible[170:185, 62] = True
    fill = ~visible
    result = LayerComposer._limit_lock_fill(visible, fill, np.zeros_like(visible))
    assert not result[122:154, 62].any()
    assert result[106, 62] and result[169, 62]


def test_long_lock_dark_contour_fades_at_bright_attachment():
    pytest.importorskip("cv2")
    source = np.zeros((180, 70, 3), np.uint8)
    visible = np.zeros(source.shape[:2], bool)
    visible[10:170, 28:48] = True
    source[visible] = (90, 130, 185)
    source[10:170, 44:48] = (10, 20, 35)
    occ = np.zeros_like(visible)
    occ[40:140, 24:28] = True
    prediction = np.zeros_like(source)
    AmodalCompleter._shade_long_lock(source, visible, occ, prediction)
    assert prediction[90, 27, 2] > 155
    assert prediction[90, 24, 2] < 70
    assert not prediction[~occ].any()


def test_lock_attachment_does_not_repeat_neutral_edge_pixel():
    pytest.importorskip("cv2")
    visible = np.zeros((180, 70), bool)
    visible[10:170, 28:48] = True
    source = np.zeros((*visible.shape, 3), np.uint8)
    source[visible] = (65, 110, 175)
    source[10:170, 44:48] = (10, 20, 35)
    source[90, 28] = (220, 220, 220)
    occ = np.zeros_like(visible)
    occ[40:140, 24:28] = True
    prediction = np.full_like(source, (65, 110, 175))
    AmodalCompleter._shade_long_lock(source, visible, occ, prediction)
    red, _, blue = prediction[90, 27].astype(int)
    assert blue - red > 40


def test_upper_neck_fill_preserves_jaw_overlap_and_collar():
    neck = np.zeros((100, 80), bool)
    neck[64:84, 23:45] = True
    face = np.zeros_like(neck)
    face[5:68, 8:62] = True
    fill = ~neck
    result = LayerComposer._limit_neck_fill(neck, fill, face)
    assert result[58, 23:45].all()
    assert not result[:74, :23].any() and not result[:74, 45:].any()
    assert np.array_equal(result[74:], fill[74:])
    assert np.array_equal(fill, ~neck)
    assert np.array_equal(LayerComposer._limit_neck_fill(neck, fill, ~face), fill)
    assert np.array_equal(LayerComposer._limit_neck_fill(neck & False, fill, face), fill)


def test_collar_jaw_overlap_only_extends_supported_columns_under_face():
    neck = np.zeros((140, 100), bool)
    neck[100:120, 40:60] = True
    face = np.zeros_like(neck)
    face[:101, 12:88] = True
    collar = np.zeros_like(neck)
    collar[100:, 5:35] = True
    collar[100:, 65:95] = True
    hair = np.zeros_like(neck)
    hair[90:, :13] = True
    fill = np.zeros_like(neck)
    fill[101, 35:48] = True
    result = LayerComposer._jaw_collar_overlap(hair, fill, neck, face, collar)
    assert result[92, 13:35].all()
    assert not result[:91].any() and not result[:, :13].any()
    assert not result[92, 35:].any() and not (result & hair).any()
    assert result[fill].all() and fill.sum() == 13
    assert np.array_equal(LayerComposer._jaw_collar_overlap(hair, fill, neck, ~face, collar), fill)


def test_jaw_overlap_tucks_supported_hair_under_neck_on_either_side():
    neck = np.zeros((140, 100), bool)
    face, collar, hair, fill = (neck.copy() for _ in range(4))
    neck[100:120, 40:60] = True
    face[:100, 10:90] = True
    collar[100:, 20:40] = True
    hair[90:, :20] = True
    for step in (1, -1):
        result = LayerComposer._jaw_collar_overlap(
            *(m[:, ::step] for m in (hair, fill, neck, face, collar)))[:, ::step]
        assert result[96:105, 40:43].all()
        assert not result[:, 43:].any()
        assert not (result & hair).any()
    collar[:, 39] = False
    result = LayerComposer._jaw_collar_overlap(hair, fill, neck, face, collar)
    assert not result[:, 40:].any()


def test_jaw_fringe_follows_ink_only_when_alternating_over_flat_skin():
    neck = np.zeros((20, 16), bool)
    neck[8:, 2:14] = True
    face = np.zeros_like(neck)
    face[:8] = True
    rgba = np.full((*neck.shape, 4), 180, np.uint8)
    rgba[..., 3] = 255
    rgba[7, :, :3] = 30
    rgba[8, :, :3] = 200
    rgba[9, :, :3] = 175
    masks = dict(face=face, neck=neck)
    LayerComposer._attach_jaw_fringe(masks, rgba)
    assert np.array_equal(masks["neck"], neck)
    rgba[8, ::2, :3] = 155
    rgba[9, ::2, :3] = 185
    rgba[10, 2, :3] = 120
    rgba[8, 13, 3] = 100
    LayerComposer._attach_jaw_fringe(masks, rgba)
    assert masks["face"][8, 3:13].all()
    assert masks["neck"][8, [2, 13]].all()
    assert not (masks["face"] & masks["neck"]).any()
    assert np.array_equal(masks["face"] | masks["neck"], face | neck)


def test_lid_skin_preserves_gradients_and_rejects_ink_and_iris():
    skin = np.array([246, 210, 195], np.uint8)
    patch = np.full((20, 24, 4), 255, np.uint8)
    patch[..., :3] = skin
    assert np.all(LayerComposer._lid_skin(patch, skin) == skin)
    patch[:6, :, :3] = skin - 12
    patch[11:14, 2:6] = (5, 5, 5, 255)
    patch[11:14, 8:12] = (173, 203, 230, 255)
    patch[11:14, 15:20] = (255, 225, 210, 0)
    result = LayerComposer._lid_skin(patch, skin)
    assert np.all(result[0] < result[5]) and np.all(result[5] < result[10])
    assert np.all(result[12:] == skin)


def test_flat_eye_crop_recovers_only_connected_upper_lash():
    face = np.ones((40, 52), bool)
    face[10:26, 12:40] = False
    eye = ~face
    masks = {"face": face, "eyewhite_left": eye}
    rgba = np.full((40, 52, 4), 255, np.uint8)
    rgba[7:11, 17:34, :3] = 32
    rgba[8:11, 12:14, :3] = 32
    rgba[8:11, 34:40, :3] = (10, 50, 150)
    rgba[8, 22, 3] = 50
    LayerComposer._attach_upper_lash(masks, rgba, "eyewhite_left")
    moved = masks["eyewhite_left"] & face
    assert moved[9, 17:34].all() and moved[8, 23:34].all()
    assert not moved[:8].any() and not moved[8, 22]
    assert not moved[:, :17].any() and not moved[:, 34:].any()
    assert np.array_equal(masks["face"], ~masks["eyewhite_left"])
    assert eye.sum() == 16 * 28
