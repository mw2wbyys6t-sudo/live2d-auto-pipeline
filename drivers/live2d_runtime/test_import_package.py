import io
import json
from pathlib import Path
import stat
import zipfile

from PIL import Image
import pytest

from drivers.live2d_runtime.import_package import import_package, inspect_archive, safe_member


def make_package(tmp_path, extra=(), refs=None):
    image = io.BytesIO()
    Image.new('RGBA', (8,8), (100,80,140,255)).save(image, 'PNG')
    archive = tmp_path / 'model.zip'
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('Model/model.model3.json', json.dumps({'Version':3, 'FileReferences':refs or {'Moc':'model.moc3','Textures':['texture.png']}}))
        z.writestr('Model/model.moc3', b'MOC3'+b'\0'*60)
        z.writestr('Model/texture.png', image.getvalue())
        for name, content in extra:
            z.writestr(name,content)
    return archive


def test_import_preserves_source_and_rejects_overwrite(tmp_path):
    source = make_package(tmp_path)
    before = source.read_bytes()
    target = tmp_path/'import'; target.mkdir()
    result = import_package(source,target,verify_core=False)
    assert result['models'][0]['manifest']=='Model/model.model3.json'
    assert result['models'][0]['qualified'] is False
    assert result['models'][0]['runtime_ready'] is False
    assert (target/'package'/'Model'/'texture.png').is_file()
    assert result['expanded_bytes']>64 and len(result['source_sha256'])==64
    with pytest.raises(ValueError,match='已有模型'):
        import_package(source,target,verify_core=False)
    assert source.read_bytes()==before


@pytest.mark.parametrize('name', ['../escape.png','/root.png','C:/root.png','a/../../escape.png',
    'a/./x.json','a//x.json','a\\..\\x.json','CON.json','a/LPT1.png','a/file.','a/space . ',
    'a/b:stream.json','a/script.exe','a/control\x01.png'])
def test_unsafe_archive_paths_rejected(name):
    with pytest.raises(ValueError): safe_member(zipfile.ZipInfo(name))


def test_link_encryption_and_special_files_rejected():
    for mode in (stat.S_IFLNK, stat.S_IFIFO, stat.S_IFCHR):
        info=zipfile.ZipInfo('texture.png'); info.external_attr=(mode|0o600)<<16
        with pytest.raises(ValueError): safe_member(info)
    info=zipfile.ZipInfo('texture.png'); info.flag_bits=1
    with pytest.raises(ValueError): safe_member(info)


def test_duplicate_and_escaping_asset_cleanup(tmp_path):
    target=tmp_path/'import'; target.mkdir()
    for extra,refs in [([('Model/TEXTURE.PNG',b'duplicate')],None),
                       ([],{'Moc':'../../outside.moc3','Textures':['texture.png']})]:
        source=make_package(tmp_path,extra=extra,refs=refs)
        with pytest.raises((ValueError,FileNotFoundError)):
            import_package(source,target,verify_core=False)
        assert list(target.iterdir())==[]


def test_archive_entry_limits_without_extraction(tmp_path, monkeypatch):
    import drivers.live2d_runtime.import_package as module
    archive=make_package(tmp_path)
    with zipfile.ZipFile(archive) as z:
        monkeypatch.setattr(module,'MAX_EXPANDED',1)
        with pytest.raises(ValueError,match='512 MiB'):
            inspect_archive(z)
