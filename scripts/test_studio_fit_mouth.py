import json
from pathlib import Path

from PIL import Image
import pytest

from scripts.studio_fit_mouth import fit_project, mouth_keyforms


def make_project(tmp_path: Path):
    layers = []
    meshes = []
    for i, (name, binding, rect) in enumerate([
        ('face', 'HeadBase', (10, 10, 110, 110)),
        ('mouth', 'Mouth', (56, 93, 64, 95)),
        ('mouth_cavity', 'MouthCavity', (52, 95, 69, 108)),
    ]):
        img = Image.new('RGBA', (120, 120))
        img.paste((120, 80, 64, 255), rect)
        img.save(tmp_path / f'{name}.png')
        layers.append(dict(id=str(i), name=name, file=f'{name}.png', visible=i != 2,
                           synthesized=i == 2, provenance='synthesized' if i == 2 else 'original'))
        x, y, r, b = rect
        meshes.append(dict(id=str(i), binding=binding, vertices=[x,y,r,y,x,b],
                           uvs=[x/120,y/120,r/120,y/120,x/120,b/120]))
    (tmp_path / 'layers.json').write_text(json.dumps(dict(layers=layers)))
    path = tmp_path / 'project.json'
    mesh = dict(format='pygmalion-native-mesh', canvas=dict(width=120,height=120), meshes=meshes)
    path.write_text(json.dumps(dict(version=2, project_id="old",layers='layers.json',
                                     settings=dict(native_mesh_document=mesh))))
    return path


def test_mouth_curve_keeps_chin_clear_and_preserves_uv_and_source(tmp_path):
    project = make_project(tmp_path)
    before = {p:p.read_bytes() for p in tmp_path.iterdir()}
    result = fit_project(project)
    doc = json.loads(result.read_text())
    assert doc['project_id'] != 'old'
    mesh = doc['settings']['native_mesh_document']['meshes'][-1]
    source_mesh = json.loads(before[project])['settings']['native_mesh_document']['meshes'][-1]
    assert mesh["uvs"] == source_mesh["uvs"]
    assert mesh["vertices"] == source_mesh["vertices"]
    curve = mesh['keyforms']
    axis, keys = curve['axes'][0]
    assert axis == 'ParamMouthOpenY'
    assert keys == sorted(set(keys)) and keys[0] == 0 and keys[-1] == 1
    heights = []
    for k, (x,y,r,_,_,b) in zip(keys, curve['vertices']):
        stretch = 1 + .92*k
        assert x < r and y < b
        assert 91 + (b-91)*stretch < 110
        heights.append((b-y)*stretch)
    assert all(n > p for p,n in zip(heights, heights[1:]))
    assert all(p.read_bytes() == buf for p,buf in before.items())
    with pytest.raises(FileExistsError):
        fit_project(project)
    with pytest.raises(ValueError):
        fit_project(result)


@pytest.mark.parametrize("change", [
    {"synthesized": False}, {"visible": True}, {"provenance":"painted"},
    {"completion_evidence_scope":"historical"}, {"name":"mouth_artist"},
])
def test_rejects_ambiguous_or_existing_artist_work(tmp_path, change):
    p = make_project(tmp_path)
    meta = tmp_path / 'layers.json'
    doc = json.loads(meta.read_text())
    doc['layers'][-1].update(change)
    meta.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        fit_project(p)
    assert not (tmp_path/'project-mouth-fit.json').exists()


def test_rejects_cross_folder_asset(tmp_path):
    work = tmp_path/'project'
    work.mkdir()
    p = make_project(work)
    (tmp_path/'unrelated.json').write_text('{}')
    data = json.loads(p.read_text())
    data['layers'] = '../unrelated.json'
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='inside the project'):
        fit_project(p)


def test_bad_mesh_is_rejected():
    with pytest.raises(ValueError, match='Invalid mesh'):
        mouth_keyforms([1., 1., 2., 1., 1., float('nan')], (56,93,64,95),
                       (52,95,69,108),(10,10,110,110))
