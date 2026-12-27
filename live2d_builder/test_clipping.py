from dataclasses import replace
import struct

import pytest

from live2d_builder.exporter.bindings_export import _mesh_entry
from live2d_builder.exporter import moc3_sections as ms
from live2d_builder.exporter.moc3_lint import lint_document
from live2d_builder.exporter.moc3_model import MeshSpec, RigSpec, UnsupportedRig, compile_static_rig
from live2d_builder.exporter.moc3_pipeline import _attach_eye_clipping
from live2d_builder.exporter.moc3_sections import CountIdx


def mesh(name, masks=()):
    return MeshSpec(name, [(0, 0), (100, 0), (0, 100)], [(0, 1, 2)],
                    [(0, 0), (1, 0), (0, 1)], masks=masks)


def test_mask_references_survive_binary_and_bindings():
    spec = RigSpec([mesh("aperture"), mesh("iris", ("aperture",))])
    compiled = compile_static_rig(spec)
    binary = compiled.to_bytes()
    offsets = struct.unpack_from(f"<{ms.SOT_COUNT}I", binary, ms.HEADER_SIZE)
    counts = struct.unpack_from(f"<{ms.COUNT_INFO_MAX}i", binary, offsets[0])
    sections = {entry.name: (entry, offsets[i + 2])
                for i, entry in enumerate(ms.build_layout(compiled.version))}

    def reread(name):
        entry, offset = sections[name]
        return list(struct.unpack_from(f"<{counts[entry.count_idx]}i", binary, offset))

    assert not lint_document(compiled)
    assert counts[CountIdx.DRAWABLE_MASKS] == 1
    assert reread("art_mesh.mask_begin_indices") == [0, 0]
    assert reread("art_mesh.mask_counts") == [0, 1]
    assert reread("drawable_mask.art_mesh_indices") == [0]
    assert _mesh_entry(spec.meshes[1], 0, 0)["masks"] == ["aperture"]


@pytest.mark.parametrize("masks", [("missing",), ("iris",), ("aperture", "aperture")])
def test_invalid_clipping_is_rejected(masks):
    with pytest.raises(UnsupportedRig):
        RigSpec([mesh("aperture"), mesh("iris", masks)]).validate()


def test_clipping_cycle_is_rejected():
    with pytest.raises(UnsupportedRig, match="循环"):
        RigSpec([mesh("one", ("two",)), mesh("two", ("one",))]).validate()


def test_eye_details_receive_matching_aperture_only():
    source = [mesh(n) for n in ("eyewhite_left", "eye_white_R", "irides_left",
                                "eye_pupil_L", "eye_highlight_R", "eyelash_L",
                                "iris", "hair_front")]
    result = {m.mesh_id: m for m in _attach_eye_clipping(source)}
    assert result["irides_left"].masks == ("eyewhite_left",)
    assert result["eye_pupil_L"].masks == ("eyewhite_left",)
    assert result["eye_highlight_R"].masks == ("eye_white_R",)
    for name in ("eyelash_L", "iris", "hair_front"):
        assert not result[name].masks
    explicit = replace(source[2], masks=("hair_front",))
    assert _attach_eye_clipping([*source[:2], explicit, *source[3:]])[2].masks == ("hair_front",)


def test_no_aperture_keeps_original_eye():
    source = [mesh("irides_left"), mesh("eye_pupil_R")]
    assert _attach_eye_clipping(source) == source
