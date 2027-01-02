from pathlib import Path
import json, sys, shutil
sys.path.insert(0, str(Path.cwd()))
from scripts.studio_build_deploy import run_build_deploy
from live2d_builder.exporter.bindings_recompile import bindings_to_rig_spec
from live2d_builder.mesh.dynamic_quality import inspect_rig
root = Path(__file__).resolve().parent
for name in sys.argv[1:]:
    source = root.parent / 'layers034' / ('lined' if name=='mascot' else 'after') / name
    destination = root / f'current-{name}'
    layers = destination / 'layers'
    if not layers.exists():
        shutil.copytree(source, layers)
    report = run_build_deploy(destination, name, layers_dir=layers, atlas_size=2048, stream_events=False)
    print(name, {k:report[k] for k in ('uncovered_pixels_total', 'mesh_count', 'mesh_issues', 'total_vertices','total_triangles','moc3_bytes','cubism_runtime_ready','cubism_blocker', 'dynamic_mesh_audit')}, flush=True)
    exported = bindings_to_rig_spec(json.loads((destination / 'model' / f'{name}.bindings.json').read_bytes()))
    _, audit = inspect_rig(exported, repair=False)
    print('Readback', audit, flush=True)
    assert audit['passed'] and report['cubism_runtime_ready'] and report['uncovered_pixels_total'] == 0
