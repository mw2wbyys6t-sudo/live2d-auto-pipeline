"""Unit and integration tests for scripts/studio_build_deploy.py."""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

from scripts.studio_build_deploy import (
    audit_motion3_counts,
    run_build_deploy,
    run_layer_qa,
    run_model_diff,
    run_preflight,
)


def _draw_synthetic_layers(layers_dir: Path) -> Path:
    """Create a clean 6-layer synthetic character + source composite for fast E2E compile tests."""
    layers_dir.mkdir(parents=True, exist_ok=True)
    w, h = 512, 768

    def save_layer(name: str, draw_fn) -> Image.Image:
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        draw_fn(d)
        im.save(layers_dir / f"{name}.png")
        return im

    imgs = [
        ("hair_back", lambda d: d.ellipse([156, 70, 356, 360], fill=(80, 140, 175, 255))),
        ("neck", lambda d: d.rectangle([232, 265, 280, 345], fill=(248, 224, 210, 255))),
        ("body", lambda d: d.polygon([(195, 330), (317, 330), (345, 650), (167, 650)], fill=(54, 62, 110, 255))),
        ("face", lambda d: d.ellipse([186, 110, 326, 280], fill=(255, 232, 218, 255))),
        ("eye_left", lambda d: d.ellipse([212, 182, 238, 208], fill=(110, 75, 185, 255))),
        ("eye_right", lambda d: d.ellipse([274, 182, 300, 208], fill=(110, 75, 185, 255))),
        ("mouth", lambda d: d.ellipse([244, 240, 268, 250], fill=(215, 110, 125, 255))),
        ("hair_front", lambda d: d.polygon([(176, 155), (205, 88), (307, 88), (336, 155), (292, 175), (256, 150), (220, 175)], fill=(120, 195, 205, 255))),
    ]

    comp = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    manifest_layers = []
    for name, fn in imgs:
        layer = save_layer(name, fn)
        comp = Image.alpha_composite(comp, layer)
        manifest_layers.append({"name": name, "file": f"{name}.png", "visible": True, "opacity": 255})

    (layers_dir / "layers.json").write_text(
        json.dumps({"model": "test_synth", "canvas": [w, h], "layers": manifest_layers}, indent=2),
        encoding="utf-8",
    )
    src_path = layers_dir.parent / "source.png"
    comp.save(src_path)
    return src_path


def test_preflight_symmetric_vs_clipped(tmp_path: Path) -> None:
    src = _draw_synthetic_layers(tmp_path / "layers")
    res = run_preflight(src)
    assert res["width"] == 512 and res["height"] == 768
    assert res["has_transparent_bg"] is True
    assert res["front_symmetry_score"] >= 95.0
    assert res["head_clipped"] is False
    assert res["overall_pass"] is True

    # Low-res clipped portrait must fail resolution_ok and warn head_clipped
    bad = tmp_path / "bad.png"
    im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([0, 0, 200, 255], fill=(200, 150, 150, 255))
    im.save(bad)
    bad_res = run_preflight(bad)
    assert bad_res["resolution_ok"] is False
    assert bad_res["head_clipped"] is True
    assert bad_res["overall_pass"] is False


def test_layer_qa_coverage_psnr_and_peel_test(tmp_path: Path) -> None:
    layers_dir = tmp_path / "layers"
    src = _draw_synthetic_layers(layers_dir)
    qa = run_layer_qa(layers_dir, source_image=src, peel_shift_px=10)
    assert qa["layer_count"] == 8
    assert qa["hidden_part_count"] >= 2
    assert qa["coverage_ratio"] >= 0.99
    assert qa["recompose_psnr_db"] is not None and qa["recompose_psnr_db"] >= 45.0
    assert qa["peel_test_passed"] is True
    assert qa["contract_passed"] is True


def test_audit_motion3_counts_valid_and_invalid(tmp_path: Path) -> None:
    good = {
        "Version": 3,
        "Meta": {
            "Duration": 2.0,
            "Fps": 30.0,
            "Loop": True,
            "AreBeziersRestricted": True,
            "CurveCount": 1,
            "TotalSegmentCount": 2,
            "TotalPointCount": 5,  # 1 start + 1 LINEAR (1 pt) + 1 BEZIER (3 pts) = 5
        },
        "Curves": [
            {
                "Target": "Parameter",
                "Id": "ParamAngleX",
                "Segments": [0.0, 0.0, 0, 1.0, 10.0, 1, 1.33, 10.0, 1.66, 0.0, 2.0, 0.0],
            }
        ],
    }
    (tmp_path / "good.motion3.json").write_text(json.dumps(good), encoding="utf-8")
    res = audit_motion3_counts(tmp_path)
    assert res["motion_file_count"] == 1
    assert res["all_valid"] is True

    bad = json.loads(json.dumps(good))
    bad["Meta"]["TotalPointCount"] = 3  # wrong count must be flagged
    (tmp_path / "bad.motion3.json").write_text(json.dumps(bad), encoding="utf-8")
    res2 = audit_motion3_counts(tmp_path)
    assert res2["all_valid"] is False


def test_e2e_build_deploy_and_model_diff(tmp_path: Path) -> None:
    layers_dir = tmp_path / "layers"
    _draw_synthetic_layers(layers_dir)
    out_dir = tmp_path / "out_a"

    report = run_build_deploy(
        output_dir=out_dir,
        character_name="SynthTest",
        layers_dir=layers_dir,
        atlas_size=1024,
        peel_shift_px=17,
        stream_events=False,
    )
    assert report["layer_qa"]["peel_test_shift_px"] == 17
    assert report["mesh_issues"] == []
    assert report["layer_count"] == 8
    assert report["mesh_count"] == 8
    assert report["total_vertices"] > 0
    assert report["total_triangles"] > 0
    assert report["uncovered_pixels_total"] == 0
    assert report["degenerate_triangles"] == 0
    assert report["parameter_count"] > 0
    assert report["expression_count"] > 0
    assert report["moc3_written"] is True
    assert report["moc3_bytes"] > 0
    assert report["validation_valid"] is True
    assert report["native_25d_ready"] is True
    assert report["motion3_audit"]["all_valid"] is True
    assert report["uv_mask_probe"]["passed"] is True
    assert Path(report["model3_json"]).is_file()
    assert Path(report["report_path"]).is_file()

    # Viewer-style self-diff must report identical
    model_dir = Path(report["model_dir"])
    diff_same = run_model_diff(model_dir, model_dir)
    assert diff_same["identical"] is True
    assert diff_same["parameter_diffs"] == []


def test_manifest_controls_inventory_and_visibility(tmp_path):
    import pytest
    from scripts.studio_build_deploy import _load_layers_ordered
    folder = tmp_path / "layers"
    _draw_synthetic_layers(folder)
    manifest = folder / "layers.json"
    data = json.loads(manifest.read_text(encoding="utf8"))
    data["layers"][0]["visible"] = False
    first = data["layers"][0]
    first["file"] = "000_numbered.png"
    manifest.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="丢失"):
        _load_layers_ordered(folder)
    Image.new("RGBA", (32, 32)).save(folder / first["file"])
    layers, order, visible, _ = _load_layers_ordered(folder)
    assert len(layers) == len(order) == 8 and not visible[first["name"]]
    assert "000_numbered" not in order


def test_clipped_portrait_survives_rebuild_but_cannot_claim_full_body(tmp_path):
    from scripts.studio_build_deploy import _apply_foreground_review

    audit = {"full_body": True, "available": True, "faults": []}
    assert _apply_foreground_review(tmp_path, audit) is None
    assert audit["full_body"]
    meta = {"method": "isnet", "review_required": True, "clipped_edges": ["bottom"]}
    (tmp_path / "layers.json").write_text(json.dumps({"foreground": meta}), encoding="utf-8")
    assert _apply_foreground_review(tmp_path, audit) == meta
    assert audit["all_required_chains_present"]
    assert not audit["full_body"] and not audit["faults"]
