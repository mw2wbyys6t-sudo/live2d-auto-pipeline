"""Verify an assembled desktop bundle against completed AI portrait builds."""
import json
import hashlib
from pathlib import Path
import sys
from PIL import Image
from psd_tools import PSDImage


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def verify(layer_dir, model_dir):
    manifest = read(layer_dir / "layer_manifest.json")
    build = read(model_dir / "build_meta.json")
    files = manifest["layers"]
    psd = PSDImage.open(layer_dir / "character.psd")
    assert psd.size == Image.open(layer_dir / "preview.png").size
    for part in files:
        with Image.open(layer_dir / Path(part["file"]).name) as img:
            assert img.size == psd.size
            img.verify()
    model = next(model_dir.glob("*.model3.json"))
    refs = read(model)["FileReferences"]
    with (model_dir / refs["Moc"]).open("rb") as f:
        assert f.read(4)==b'MOC3'
    for path in refs["Textures"]:
        with Image.open(model_dir / path) as tex:
            tex.verify()
    for entry in refs.get("Expressions",[]):
        read(model_dir / entry["File"])
    for group in refs.get("Motions",{}).values():
        for entry in group:
            assert read(model_dir / entry["File"])["Curves"]
    info = [layer["completion_info"] for layer in files if layer.get("completion_info")]
    return dict(parts=len(files), psd_layers=len(list(psd.descendants())),
                psd_sha256=hashlib.sha256((layer_dir/"character.psd").read_bytes()).hexdigest(),
                parsing=manifest.get("postprocess",{}).get("parsing"),
                learned_layers=sum(item.get("is_learned",False) for item in info),
                learned_area=sum(item["filled_pixels"] for item in info if item.get("is_learned")),
                geometry=manifest["geometry_quality"]["reasons"],
                rig_ready=manifest["rig_ready"], quality_ready=manifest["quality_ready"],
                missing=manifest["missing_required"], runtime=build["runtime_ready"],
                unbound=build["unbound_mesh_layers"], expressions=build["expression_count"],
                parameters=build["parameter_count"], motions=sum(map(len,refs["Motions"].values())),
                **{k:build["moc3"].get(k) for k in ("official_core_consistent","motion_verified","physics_verified")})


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1]),Path(sys.argv[2])),ensure_ascii=False,indent=2))
