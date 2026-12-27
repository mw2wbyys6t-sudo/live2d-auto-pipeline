from live2d_builder.exporter.vtube_json import build_vtube_json


def test_vts_resolves_idle_by_filename():
    for path in ("motions/idle.motion3.json", r"motions\idle.motion3.json",
                 "idle.motion3.json", ""):
        refs = build_vtube_json("Demo", "Demo.model3.json", path)["FileReferences"]
        assert refs["IdleAnimation"] == ("idle.motion3.json" if path else "")
        assert refs["Model"] == "Demo.model3.json"
