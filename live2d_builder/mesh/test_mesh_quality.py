"""网格三角剖分质量回归：不跨连通域桥接、覆盖判定逐像素一致。

这些用例只用合成掩码，不依赖模型权重或示例素材，可直接在 CI 里跑。
"""

import numpy as np
import pytest
from PIL import Image

from live2d_builder.mesh.generator import MeshGenerator


def _layer(mask: np.ndarray) -> Image.Image:
    arr = np.zeros(mask.shape + (4,), dtype=np.uint8)
    arr[..., :3] = 200
    arr[..., 3] = mask.astype(np.uint8) * 255
    return Image.fromarray(arr, "RGBA")


def _two_islands() -> np.ndarray:
    mask = np.zeros((200, 300), dtype=bool)
    mask[30:90, 30:90] = True
    mask[120:180, 210:270] = True
    return mask


def _raster_reference(generator: MeshGenerator, mesh: dict, shape) -> np.ndarray:
    """旧实现：逐三角形分配子画布再 OR 回去（用于对拍批量光栅化）。"""
    cover = np.zeros(shape, dtype=np.uint8)
    h, w = shape
    verts = np.asarray(mesh["vertices"], dtype=float)
    for idx in mesh["indices"]:
        tri = verts[list(idx)]
        x0 = max(0, int(np.floor(tri[:, 0].min())))
        y0 = max(0, int(np.floor(tri[:, 1].min())))
        x1 = min(w - 1, int(np.ceil(tri[:, 0].max())))
        y1 = min(h - 1, int(np.ceil(tri[:, 1].max())))
        if x0 > x1 or y0 > y1:
            continue
        cover[y0:y1 + 1, x0:x1 + 1] |= generator._raster_triangle(
            tri, (x0, y0), (y1 - y0 + 1, x1 - x0 + 1))
    return cover


def test_disconnected_islands_are_not_bridged():
    """两块分离的像素不能被跨空隙的大三角形连起来。

    修复前：轮廓点被当成一条折线，空隙里插出 4 个假顶点，Delaunay 再用
    12 条跨界三角形把两块连起来（透明区被盖 10912px、最大长宽比 48.4）。
    """
    mask = _two_islands()
    image = _layer(mask)
    generator = MeshGenerator()
    mesh = generator.generate_combined_mesh(
        image, grid_spacing=24, contour_spacing=12)

    assert generator.uncovered_count(mesh, image) == 0

    covered = generator.coverage_mask(mesh, mask.shape).astype(bool)
    over_covered = int((~mask & covered).sum())
    assert over_covered <= 50, f"透明区被网格覆盖 {over_covered}px"

    quality = generator.validate_mesh_quality(
        np.asarray(mesh["vertices"]), mesh["indices"])
    assert quality["valid"], quality["warnings"]
    assert quality["max_aspect_ratio"] < 20.0


def test_contour_subdivision_keeps_components_apart():
    """跨块补点回归：空隙里不允许出现轮廓顶点。"""
    mask = _two_islands()
    generator = MeshGenerator()
    lines = generator._contour_polylines(
        mask, target_spacing=12, include_tiny=True)
    assert len(lines) == 2, "两个连通域必须是两条独立折线"

    gap_points = []
    for line in lines:
        for point in generator._subdivide_boundary(line, target_spacing=12):
            x, y = point
            if 95 < x < 205 and 95 < y < 115:
                gap_points.append(point)
    assert gap_points == []


def test_coverage_mask_matches_per_triangle_rasterization():
    """批量 fillPoly 必须与逐三角形子画布光栅化逐像素一致。"""
    rng = np.random.default_rng(7)
    vertices = rng.uniform(0, 120, size=(40, 2))
    indices = [(int(a), int(b), int(c))
               for a, b, c in rng.integers(0, 40, size=(60, 3))]
    mesh = {"vertices": vertices, "indices": indices,
            "width": 120, "height": 120}
    generator = MeshGenerator()
    shape = (120, 120)
    assert np.array_equal(
        generator.coverage_mask(mesh, shape),
        _raster_reference(generator, mesh, shape))


@pytest.mark.parametrize("name,mask", [
    ("ellipse", None),
    ("tiny", None),
])
def test_single_component_coverage_is_complete(name, mask):
    if name == "ellipse":
        yy, xx = np.mgrid[0:300, 0:300]
        mask = ((xx - 150) / 90.0) ** 2 + ((yy - 150) / 120.0) ** 2 < 1
    else:
        mask = np.zeros((200, 200), dtype=bool)
        mask[90:101, 90:101] = True
    image = _layer(mask)
    generator = MeshGenerator()
    mesh = generator.generate_combined_mesh(image)
    assert len(mesh["vertices"]) > 0
    assert generator.uncovered_count(mesh, image) == 0


def test_needle_triangles_dropped_without_losing_coverage():
    """1px 细线不能靠针状三角形覆盖，也不能因此漏像素。

    修复前：细线的 cv2 轮廓两侧坐标几乎共线，剖分出的三角形 154px 长、
    0.01px 高（长宽比 2829）；现在针状三角形被剔除，改由逐像素微片覆盖，
    长宽比压到 ``SLIVER_AR`` 以下且覆盖仍是 100%。
    """
    mask = np.zeros((240, 320), dtype=bool)
    mask[40:120, 30:110] = True
    mask[200, 20:300] = True  # 200px 长的 1px 细线
    image = _layer(mask)
    generator = MeshGenerator()
    mesh = generator.generate_combined_mesh(image)

    assert generator.uncovered_count(mesh, image) == 0
    quality = generator.validate_mesh_quality(
        np.asarray(mesh["vertices"]), mesh["indices"])
    assert quality["max_aspect_ratio"] <= generator.SLIVER_AR, quality["warnings"]


def test_isolated_gap_blob_is_fanned_not_patched_per_pixel():
    """孤立小块用凸包扇形补，而不是 1 像素 1 个三角形。"""
    mask = np.zeros((200, 320), dtype=bool)
    mask[20:100, 20:110] = True
    mask[120:136, 220:236] = True  # 16×16 的孤立块（256px）
    image = _layer(mask)
    generator = MeshGenerator()
    mesh = generator.generate_combined_mesh(image)

    assert generator.uncovered_count(mesh, image) == 0
    verts = np.asarray(mesh["vertices"], dtype=float)
    tris = np.asarray(mesh["indices"], dtype=int)
    inside = np.all((verts[tris][:, :, 0] >= 218) & (verts[tris][:, :, 0] <= 238)
                    & (verts[tris][:, :, 1] >= 118) & (verts[tris][:, :, 1] <= 138),
                    axis=1)
    blob_tris = int(inside.sum())
    assert 0 < blob_tris <= 16, f"孤立块用了 {blob_tris} 个三角形（逐像素补片会是 256 个）"


def test_small_hand_preserves_contour_and_wrist_at_canvas_scale(tmp_path):
    from live2d_builder.pipeline import Live2DBuilder

    mask = np.zeros((320, 240), dtype=bool)
    mask[180:192, 71:84] = True
    mask[174:182, 74:81] = True
    mask[184:188, 84:90] = True
    mask[192:198, 71:76] = True
    image = _layer(mask)
    builder = Live2DBuilder(str(tmp_path))
    builder._layer_opacity = {}
    mesh = builder._generate_meshes({"hand_R": image})["hand_R"]
    assert mesh["quality"]["uncovered_pixels"] == 0
    assert mesh["quality"]["degenerate"] == 0
    assert len(mesh["vertices"]) > 6
    coverage = builder.mesh_gen.coverage_mask(mesh, mask.shape)
    assert not coverage[175, 89]


def test_concave_notch_has_no_giant_air_bridge_and_full_coverage():
    """U 形/猫耳状深凹口不能拉出跨越透明空隙的巨型桥接三角形，且可见像素 100% 覆盖。"""
    mask = np.zeros((220, 220), dtype=bool)
    mask[100:180, 30:190] = True   # 头部底座
    mask[20:110, 30:70] = True     # 左猫耳
    mask[20:110, 150:190] = True   # 右猫耳（中间 [20..99, 71..149] 为深凹空隙）
    image = _layer(mask)
    generator = MeshGenerator(internal_spacing=20, contour_spacing=12)
    mesh = generator.generate_combined_mesh(image, layer_name="hair_back")

    assert generator.uncovered_count(mesh, image) == 0
    covered = generator.coverage_mask(mesh, mask.shape).astype(bool)
    # 凹口核心透明区 [25:85, 82:138] 不应被巨型空气桥接三角形盖住
    notch_leaked = int(covered[25:85, 82:138].sum())
    assert notch_leaked == 0, f"深凹空隙被桥接三角形误盖 {notch_leaked}px"
    quality = generator.validate_mesh_quality(
        np.asarray(mesh["vertices"]), mesh["indices"])
    assert quality["max_aspect_ratio"] <= generator.SLIVER_AR, quality["warnings"]


def test_face_and_curved_tiny_feature_auto_placement():
    """脸部应围绕五官锚点自动布设特征点，弯弧小特征（嘴/眉）网格应贴合曲率且零遗漏。"""
    yy, xx = np.mgrid[0:240, 0:200]
    face_mask = ((xx - 100) / 55.0) ** 2 + ((yy - 110) / 70.0) ** 2 < 1.0
    face_img = _layer(face_mask)
    gen = MeshGenerator(internal_spacing=20, contour_spacing=12)
    joints = {"Eye_L": (78.0, 96.0), "Eye_R": (122.0, 96.0), "Mouth": (100.0, 146.0)}
    face_mesh = gen.generate_combined_mesh(face_img, layer_name="face", joints=joints)
    assert gen.uncovered_count(face_mesh, face_img) == 0
    assert face_mesh["sampling"]["landmarks"] >= 10, face_mesh["sampling"]

    # 弯月形细微笑线（120px）：走自适应曲线 Delaunay，0 遗漏
    smile = np.zeros((100, 100), dtype=bool)
    for x in range(30, 70):
        yc = int(round(52 + 8.0 * ((x - 50) / 20.0) ** 2))
        smile[yc - 1:yc + 2, x] = True
    smile_img = _layer(smile)
    smile_mesh = gen.generate_combined_mesh(smile_img, layer_name="mouth")
    assert gen.uncovered_count(smile_mesh, smile_img) == 0
    assert len(smile_mesh["vertices"]) >= 12

    # 极细微笑线（42px <= 80px）：走 5x3 贴合弧形兜底面片（15 顶点，两端高于/低于中段体现弯曲）
    tiny_smile = np.zeros((100, 100), dtype=bool)
    for x in range(40, 61):
        yc = int(round(50 + 5.0 * ((x - 50) / 10.0) ** 2))
        tiny_smile[yc:yc + 2, x] = True
    tiny_img = _layer(tiny_smile)
    tiny_mesh = gen.generate_combined_mesh(tiny_img, layer_name="mouth")
    assert gen.uncovered_count(tiny_mesh, tiny_img) == 0
    assert len(tiny_mesh["vertices"]) >= 15
